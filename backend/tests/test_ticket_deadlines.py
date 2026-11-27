"""Ticket deadlines (routers/tickets.py extend_deadline + priority changes, migration 0016): the
standard deadline is unchanged; the team working a ticket can extend it with a reason the
employee sees; a priority change restarts it from that moment; the Overdue list and Reports follow
the same deadline. Uses the seeded demo accounts; every ticket created here is deleted afterwards."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.agents import ticketing
from app.db import check_db_connection, get_engine
from app.main import app

pytestmark = pytest.mark.skipif(not check_db_connection()[0], reason="requires a seeded database")

client = TestClient(app)
PASSWORD = "Demo@1234"
EMMA, IVAN, HANNAH, ALEX = "emma.employee@acme.test", "ivan.it@acme.test", "hannah.hr@acme.test", "alex.admin@acme.test"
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


def _due(detail: dict) -> datetime:
    return datetime.fromisoformat(detail["ticket"]["due_at"])


@pytest.fixture
def ticket():
    created: list[str] = []

    def _make(route: str = "IT", priority: str = "medium", age_hours: float = 0) -> str:
        t = ticketing.create_ticket(_user_id(EMMA), None, route, "Test ticket: printer jam", {"original_question": "x"},
                                    priority=priority)
        created.append(t["ticket_id"])
        if age_hours:
            with get_engine().begin() as conn:
                conn.execute(text("UPDATE tickets SET created_at = now() - make_interval(secs => :s) WHERE id = :id"),
                             {"s": age_hours * 3600, "id": t["ticket_id"]})
        return t["ticket_id"]

    yield _make
    with get_engine().begin() as conn:
        for tid in created:
            conn.execute(text("DELETE FROM notifications WHERE link LIKE :l"), {"l": f"%{tid}%"})
            conn.execute(text("DELETE FROM tickets WHERE id = :id"), {"id": tid})


def _detail(tid: str, who: str = IVAN) -> dict:
    res = client.get(f"/api/tickets/{tid}", headers=_h(who))
    assert res.status_code == 200, res.text
    return res.json()


def _extend(tid: str, who: str, hours: int = 48, reason: str = "Waiting for a replacement part"):
    return client.post(f"/api/tickets/{tid}/extend", headers=_h(who), json={"hours": hours, "reason": reason})


# ---------- the standard deadline is unchanged ----------

def test_new_ticket_keeps_the_standard_deadline(ticket):
    tid = ticket(priority="high")
    d = _detail(tid)
    created = datetime.fromisoformat(d["ticket"]["created_at"])
    assert _due(d) - created == timedelta(hours=ticketing.SLA_HOURS["high"])
    with get_engine().connect() as conn:
        assert conn.execute(text("SELECT due_at FROM tickets WHERE id = :id"), {"id": tid}).scalar() is None


# ---------- extending ----------

def test_team_extends_and_the_employee_is_told_why(ticket):
    tid = ticket()
    before = _due(_detail(tid))
    res = _extend(tid, IVAN, hours=48)
    assert res.status_code == 200, res.text
    assert _due(res.json()) - before == timedelta(hours=48)
    employee_view = _detail(tid, EMMA)
    line = next(e for e in employee_view["events"] if e["type"] == "deadline_extended")
    assert line["visibility"] == "public"
    assert line["note"] == "Deadline extended by 2 days. Reason: Waiting for a replacement part"
    with get_engine().connect() as conn:
        bell = conn.execute(text("SELECT title, body FROM notifications WHERE link LIKE :l AND user_id = :u"),
                            {"l": f"%{tid}%", "u": _user_id(EMMA)}).mappings().all()
    assert any("more time" in b["title"] and "Waiting for a replacement part" in b["body"] for b in bell)


def test_extensions_add_up(ticket):
    tid = ticket()
    before = _due(_detail(tid))
    _extend(tid, IVAN, hours=4)
    after = _due(_extend(tid, ALEX, hours=24).json())
    assert after - before == timedelta(hours=28)


def test_an_extended_ticket_is_no_longer_overdue(ticket):
    tid = ticket(priority="urgent", age_hours=6)  # urgent = 4 h, raised 6 h ago
    assert _detail(tid)["ticket"]["overdue"] is True
    overdue_ids = {t["id"] for t in client.get("/api/tickets?scope=overdue", headers=_h(IVAN)).json()}
    assert tid in overdue_ids
    d = _extend(tid, IVAN, hours=8).json()
    assert d["ticket"]["overdue"] is False
    overdue_ids = {t["id"] for t in client.get("/api/tickets?scope=overdue", headers=_h(IVAN)).json()}
    assert tid not in overdue_ids


def test_a_deadline_still_in_the_past_is_refused(ticket):
    tid = ticket(priority="urgent", age_hours=30)  # 26 hours overdue
    res = _extend(tid, IVAN, hours=24)
    assert res.status_code == 400 and "past" in res.json()["detail"]
    with get_engine().connect() as conn:
        assert conn.execute(text("SELECT due_at FROM tickets WHERE id = :id"), {"id": tid}).scalar() is None


@pytest.mark.parametrize("hours", [0, -5, 2161])
def test_hours_must_be_between_1_and_2160(ticket, hours):
    tid = ticket()
    assert _extend(tid, IVAN, hours=hours).status_code == 400


def test_a_reason_is_required(ticket):
    tid = ticket()
    assert _extend(tid, IVAN, reason="   ").status_code == 400


def test_only_the_team_working_it_can_extend(ticket):
    tid = ticket("IT")
    assert _extend(tid, EMMA).status_code == 403    # the employee who raised it
    assert _extend(tid, HANNAH).status_code == 404  # HR can't see IT tickets
    assert _extend(tid, ALEX).status_code == 200    # admin can work any ticket


def test_a_finished_ticket_cant_be_extended(ticket):
    tid = ticket()
    client.patch(f"/api/tickets/{tid}", headers=_h(IVAN), json={"status": "resolved", "resolution": "Cleared the jam."})
    assert _extend(tid, IVAN).status_code == 409


# ---------- priority change restarts the deadline ----------

def test_priority_change_restarts_the_deadline_from_now(ticket):
    tid = ticket(priority="low", age_hours=50)
    start = datetime.now(timezone.utc)
    res = client.patch(f"/api/tickets/{tid}", headers=_h(IVAN), json={"priority": "urgent"})
    assert res.status_code == 200
    d = res.json()
    due = _due(d)
    assert start + timedelta(hours=4) - timedelta(minutes=1) <= due <= datetime.now(timezone.utc) + timedelta(hours=4)
    assert d["ticket"]["overdue"] is False
    note = next(e for e in d["events"] if e["type"] == "priority_change")
    assert "restarts: 4 hours from now" in note["note"] and note["visibility"] == "internal"


def test_priority_change_replaces_an_earlier_extension(ticket):
    tid = ticket(priority="medium")
    _extend(tid, IVAN, hours=24 * 30)
    d = client.patch(f"/api/tickets/{tid}", headers=_h(IVAN), json={"priority": "high"}).json()
    assert _due(d) <= datetime.now(timezone.utc) + timedelta(hours=8)


def test_same_priority_leaves_the_deadline_alone(ticket):
    tid = ticket(priority="medium")
    due = _due(_extend(tid, IVAN, hours=24).json())
    d = client.patch(f"/api/tickets/{tid}", headers=_h(IVAN), json={"priority": "medium"}).json()
    assert _due(d) == due


# ---------- reports follow the same deadline ----------

def test_reports_overdue_count_follows_the_extension(ticket):
    def overdue_now() -> int:
        res = client.get("/api/reports/summary?days=30&team=it", headers=_h(ALEX))
        assert res.status_code == 200, res.text
        return res.json()["tickets_overdue"]

    tid = ticket(priority="urgent", age_hours=6)
    with_overdue = overdue_now()
    _extend(tid, IVAN, hours=8)
    assert overdue_now() == with_overdue - 1
