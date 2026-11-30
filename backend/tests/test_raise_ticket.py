"""Raising a ticket directly, without the AI assistant (POST /api/tickets, the "Raise a ticket"
form): the checks, routing and assignment, files, the audit entry, staff raising a ticket for an
employee, and the person search for that. Uses the seeded demo accounts; every ticket created here
is deleted again afterwards."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import check_db_connection, get_engine
from app.main import app

pytestmark = pytest.mark.skipif(not check_db_connection()[0], reason="requires a seeded database")

client = TestClient(app)
PASSWORD = "Demo@1234"
EMMA, IVAN, HANNAH, ALEX = "emma.employee@acme.test", "ivan.it@acme.test", "hannah.hr@acme.test", "alex.admin@acme.test"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
SUBJECT = "Form test"
_tokens: dict[str, dict] = {}


def _h(email: str) -> dict:
    if email not in _tokens:
        res = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
        assert res.status_code == 200, res.text
        _tokens[email] = {"Authorization": f"Bearer {res.json()['access_token']}"}
    return _tokens[email]


def _user_id(email: str) -> str:
    with get_engine().connect() as conn:
        return str(conn.execute(text("SELECT id FROM users WHERE email = :e"), {"e": email}).scalar_one())


def _form_tickets() -> int:
    with get_engine().connect() as conn:
        return conn.execute(text("SELECT count(*) FROM tickets WHERE summary LIKE :s"),
                            {"s": f'Raised directly: "{SUBJECT}%'}).scalar_one()


@pytest.fixture(autouse=True)
def _clean_up():
    yield
    with get_engine().begin() as conn:
        ids = conn.execute(text("SELECT id FROM tickets WHERE summary LIKE :s"),
                           {"s": f'Raised directly: "{SUBJECT}%'}).scalars().all()
        for tid in ids:
            conn.execute(text("DELETE FROM notifications WHERE link LIKE :l"), {"l": f"%{tid}%"})
            conn.execute(text("DELETE FROM tickets WHERE id = :id"), {"id": str(tid)})


def _raise(who: str, files: list[tuple[str, bytes]] | None = None, **fields):
    data = {"team": "IT", "topic": "Laptop or hardware", "subject": f"{SUBJECT}: laptop won't charge",
            "description": "The charging light stays off since this morning.", "priority": "medium", **fields}
    return client.post("/api/tickets", headers=_h(who), data=data,
                       files=[("files", (n, d, "application/octet-stream")) for n, d in (files or [])] or None)


# ---------- an employee raises a ticket ----------

def test_employee_raises_an_it_ticket_without_the_ai():
    res = _raise(EMMA)
    assert res.status_code == 201, res.text
    detail = res.json()
    t = detail["ticket"]
    assert (t["category"], t["priority"], t["status"]) == ("IT", "medium", "open")
    assert t["user_id"] == _user_id(EMMA) and t["run_id"] is None
    assert t["summary"].startswith(f'Raised directly: "{SUBJECT}: laptop won\'t charge".')
    assert t["due_at"]  # the normal deadline for its priority, so follow-up reminders apply
    # Handed to IT support straight away, like a ticket the AI raises.
    assert t["assignee_id"]
    with get_engine().connect() as conn:
        role = conn.execute(text("SELECT role FROM users WHERE id = :id"), {"id": t["assignee_id"]}).scalar_one()
    assert role == "it_support"
    created, assigned = detail["events"][0], detail["events"][1]
    assert created["type"] == "created" and created["actor"] == "Emma Employee"
    assert created["note"] == "The charging light stays off since this morning."
    assert assigned["type"] == "assigned" and assigned["actor"] == "HelpDesk"
    assert detail["permissions"]["is_requester"]


def test_the_team_is_notified_and_the_audit_log_says_how_it_was_raised():
    t = _raise(EMMA).json()["ticket"]
    with get_engine().connect() as conn:
        bell = conn.execute(text("SELECT user_id, title, body FROM notifications WHERE link LIKE :l"),
                            {"l": f"%{t['id']}%"}).mappings().all()
        audit = conn.execute(
            text("SELECT actor_id, actor_name, detail, target_label FROM audit_log WHERE action = 'ticket_created' AND target_id = :id"),
            {"id": t["id"]},
        ).mappings().one()
    assert [str(b["user_id"]) for b in bell] == [str(t["assignee_id"])]
    assert "raised it directly (no AI)" in bell[0]["body"]
    assert str(audit["actor_id"]) == _user_id(EMMA)
    assert audit["detail"]["note"] == "Raised with the form, without the AI assistant."
    assert audit["detail"]["topic"] == "Laptop or hardware"
    assert "charging light" not in str(audit["detail"])  # never the person's own words
    assert audit["target_label"].endswith("laptop won't charge")


def test_hr_ticket_goes_to_hr():
    res = _raise(EMMA, team="HR", topic="Pay or payslips", subject=f"{SUBJECT}: payslip missing")
    assert res.status_code == 201, res.text
    t = res.json()["ticket"]
    assert t["category"] == "HR"
    with get_engine().connect() as conn:
        role = conn.execute(text("SELECT role FROM users WHERE id = :id"), {"id": t["assignee_id"]}).scalar_one()
    assert role == "hr"


def test_files_are_attached_to_the_first_line():
    res = _raise(EMMA, files=[("charger.png", PNG)])
    assert res.status_code == 201, res.text
    created = res.json()["events"][0]
    assert [a["filename"] for a in created["attachments"]] == ["charger.png"]


def test_a_refused_file_saves_nothing():
    before = _form_tickets()
    res = _raise(EMMA, files=[("charger.png", PNG), ("setup.exe", b"MZ" + b"\x00" * 32)])
    assert res.status_code == 400
    assert _form_tickets() == before


# ---------- checks ----------

@pytest.mark.parametrize("fields, message", [
    ({"team": "Finance"}, "IT or HR"),
    ({"topic": "Leave"}, "from the list"),  # an HR topic on an IT ticket
    ({"subject": "  a "}, "short subject"),
    ({"subject": "x" * 121}, "under 120"),
    ({"description": "   "}, "what's happening"),
    ({"priority": "urgent"}, "low, medium or high"),  # employees can't mark it urgent
])
def test_form_checks(fields, message):
    res = _raise(EMMA, **fields)
    assert res.status_code == 400 and message in res.json()["detail"]
    assert _form_tickets() == 0


def test_quotes_in_the_subject_cant_break_the_title():
    t = _raise(EMMA, subject=f'{SUBJECT}: "Outlook" keeps   crashing').json()["ticket"]
    assert t["summary"].startswith(f'Raised directly: "{SUBJECT}: \'Outlook\' keeps crashing".')


def test_staff_can_mark_a_ticket_urgent():
    res = _raise(IVAN, priority="urgent")
    assert res.status_code == 201 and res.json()["ticket"]["priority"] == "urgent"


def test_it_support_raising_their_own_it_ticket_get_a_colleague_or_nobody():
    t = _raise(IVAN).json()["ticket"]
    assert t["assignee_id"] != _user_id(IVAN)


# ---------- staff raise a ticket for someone ----------

def test_it_support_raise_a_ticket_for_an_employee_who_phoned():
    res = _raise(IVAN, for_user_id=_user_id(EMMA))
    assert res.status_code == 201, res.text
    t = res.json()["ticket"]
    assert t["user_id"] == _user_id(EMMA)
    assert res.json()["events"][0]["actor"] == "Ivan IT"
    with get_engine().connect() as conn:
        told = conn.execute(text("SELECT title FROM notifications WHERE user_id = :u AND link LIKE :l"),
                            {"u": _user_id(EMMA), "l": f"%{t['id']}%"}).scalars().all()
        audit = conn.execute(text("SELECT actor_id, detail FROM audit_log WHERE action = 'ticket_created' AND target_id = :id"),
                             {"id": t["id"]}).mappings().one()
    assert told == [f"Ivan IT raised ticket {t['number']} for you"]
    assert str(audit["actor_id"]) == _user_id(IVAN) and "for Emma Employee" in audit["detail"]["note"]
    # Emma sees it in her own list.
    mine = client.get("/api/tickets", headers=_h(EMMA)).json()
    assert t["id"] in [x["id"] for x in mine]


@pytest.mark.parametrize("who, team, topic", [
    (EMMA, "IT", "Laptop or hardware"),  # employees only raise their own
    (HANNAH, "IT", "Laptop or hardware"),  # HR can't raise IT tickets for others
    (IVAN, "HR", "Leave"),  # IT support can't raise HR tickets for others
])
def test_raising_for_someone_else_is_limited_to_that_team(who, team, topic):
    res = _raise(who, team=team, topic=topic, for_user_id=_user_id(ALEX))
    assert res.status_code == 403
    assert _form_tickets() == 0


def test_admin_can_raise_either_for_someone():
    res = _raise(ALEX, team="HR", topic="Leave", for_user_id=_user_id(EMMA))
    assert res.status_code == 201 and res.json()["ticket"]["user_id"] == _user_id(EMMA)


def test_unknown_person_is_refused():
    res = _raise(IVAN, for_user_id="not-a-uuid")
    assert res.status_code == 400
    res = _raise(IVAN, for_user_id="00000000-0000-0000-0000-000000000000")
    assert res.status_code == 400


def test_person_search_is_for_staff_only():
    found = client.get("/api/tickets/requesters?q=emm", headers=_h(IVAN))
    assert found.status_code == 200
    assert any(p["name"] == "Emma Employee" for p in found.json())
    assert "email" not in found.json()[0]
    assert client.get("/api/tickets/requesters?q=emm", headers=_h(EMMA)).status_code == 403
