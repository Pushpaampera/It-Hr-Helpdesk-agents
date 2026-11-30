"""The audit log in plain words (routers/admin.py, app/audit_text.py, migration 0021): sign-ins,
failed sign-ins and sign-outs are recorded with the computer's address; ticket actions are
recorded with the ticket change (never what people wrote); every entry keeps who did it, as they
were then; the page's filters and live check work; it stays admin-only. A throwaway person and
ticket are made here; everything made is deleted again afterwards."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.audit_text import describe
from app.db import check_db_connection, get_engine
from app.main import app
from app.security import hash_password

pytestmark = pytest.mark.skipif(not check_db_connection()[0], reason="requires a seeded database")

client = TestClient(app)
PASSWORD = "Test@12345"
ALEX, IVAN, EMMA = "alex.admin@acme.test", "ivan.it@acme.test", "emma.employee@acme.test"


def _now():
    with get_engine().connect() as conn:
        return conn.execute(text("SELECT clock_timestamp()")).scalar_one()


@pytest.fixture
def started():
    """Deletes every audit entry, ticket and person this test made."""
    at = _now()
    made: dict = {"users": [], "tickets": []}
    yield at, made
    with get_engine().begin() as conn:
        conn.execute(text("DELETE FROM audit_log WHERE ts >= :t"), {"t": at})
        for tid in made["tickets"]:
            conn.execute(text("DELETE FROM notifications WHERE created_at >= :at AND link LIKE :l"),
                         {"at": at, "l": f"%{tid}%"})
            conn.execute(text("DELETE FROM ticket_events WHERE ticket_id = :t"), {"t": tid})
            conn.execute(text("DELETE FROM tickets WHERE id = :t"), {"t": tid})
        for uid in made["users"]:
            conn.execute(text("DELETE FROM users WHERE id = :u"), {"u": uid})
        conn.execute(text("DELETE FROM login_attempts WHERE created_at >= :t"), {"t": at})


def _person(made: dict, role: str = "employee") -> tuple[str, str]:
    email = f"zz.audit.{uuid.uuid4().hex[:8]}@test.invalid"
    with get_engine().begin() as conn:
        uid = str(conn.execute(
            text("""INSERT INTO users (name, email, password_hash, role, department)
                    VALUES ('ZZ Audit Tester', :e, :p, :r, 'Testing') RETURNING id"""),
            {"e": email, "p": hash_password(PASSWORD), "r": role},
        ).scalar_one())
    made["users"].append(uid)
    return uid, email


def _login(email: str, password: str = "Demo@1234") -> dict:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _entries(since, **where) -> list[dict]:
    cond = " AND ".join(f"{k} = :{k}" for k in where)
    with get_engine().connect() as conn:
        rows = conn.execute(
            text(f"SELECT * FROM audit_log WHERE ts >= :since {'AND ' + cond if cond else ''} ORDER BY ts"),
            {"since": since, **where},
        ).mappings().all()
    return [dict(r) for r in rows]


# ---------- sign-ins ----------

def test_sign_in_wrong_password_and_sign_out_are_recorded_with_the_address(started):
    at, made = started
    uid, email = _person(made)
    assert client.post("/api/auth/login", json={"email": email, "password": "wrong"}).status_code == 401
    headers = _login(email, PASSWORD)
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    rows = _entries(at, actor_id=uid)
    assert [r["action"] for r in rows] == ["sign_in_failed", "signed_in", "signed_out"]
    assert rows[0]["detail"]["reason"] == "wrong_password"
    assert all(r["ip"] for r in rows), "the computer's address is kept"
    assert all(r["actor_name"] == "ZZ Audit Tester" and r["actor_role"] == "employee" for r in rows)
    assert all(r["category"] == "sign_in" for r in rows)


def test_an_unknown_account_is_recorded_without_a_person(started):
    at, _ = started
    email = f"nobody.{uuid.uuid4().hex[:6]}@test.invalid"
    client.post("/api/auth/login", json={"email": email, "password": "x"})
    rows = [r for r in _entries(at, action="sign_in_failed") if r["detail"].get("email") == email]
    assert len(rows) == 1 and rows[0]["actor_id"] is None and rows[0]["detail"]["reason"] == "unknown_account"


def test_a_deactivated_account_is_recorded(started):
    at, made = started
    uid, email = _person(made)
    with get_engine().begin() as conn:
        conn.execute(text("UPDATE users SET is_active = false WHERE id = :u"), {"u": uid})
    client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert [r["detail"]["reason"] for r in _entries(at, actor_id=uid)] == ["deactivated"]


# ---------- who stays known ----------

def test_an_entry_keeps_the_name_after_the_person_is_removed(started):
    at, made = started
    uid, email = _person(made)
    _login(email, PASSWORD)
    with get_engine().begin() as conn:
        conn.execute(text("DELETE FROM users WHERE id = :u"), {"u": uid})  # used to fail (foreign key)
    made["users"].remove(uid)
    with get_engine().connect() as conn:
        row = conn.execute(text("SELECT actor_id, actor_name FROM audit_log WHERE ts >= :t AND action = 'signed_in' "
                                "AND actor_name = 'ZZ Audit Tester'"), {"t": at}).mappings().one()
    assert row["actor_id"] is None and row["actor_name"] == "ZZ Audit Tester"


# ---------- tickets ----------

def _ticket(made: dict, owner_email: str = EMMA) -> str:
    with get_engine().begin() as conn:
        owner = conn.execute(text("SELECT id FROM users WHERE email = :e"), {"e": owner_email}).scalar_one()
        tid = str(conn.execute(
            text("""INSERT INTO tickets (number, user_id, category, priority, status, summary)
                    VALUES (:n, :u, 'IT', 'medium', 'open', 'User asked: "ZZ audit printer is jammed". More.')
                    RETURNING id"""),
            {"n": f"ZZ-{uuid.uuid4().hex[:6]}", "u": owner},
        ).scalar_one())
    made["tickets"].append(tid)
    return tid


def test_ticket_actions_are_recorded_but_never_what_people_wrote(started):
    at, made = started
    tid = _ticket(made)
    ivan = _login(IVAN)
    assert client.post(f"/api/tickets/{tid}/claim", headers=ivan).status_code == 200
    secret = f"Private reply text {uuid.uuid4().hex[:6]}"
    assert client.post(f"/api/tickets/{tid}/messages", headers=ivan, json={"body": secret}).status_code == 200
    assert client.patch(f"/api/tickets/{tid}", headers=ivan, json={"priority": "high"}).status_code == 200
    assert client.patch(f"/api/tickets/{tid}", headers=ivan,
                        json={"status": "resolved", "resolution": "Secret fix words"}).status_code == 200

    rows = _entries(at, target_id=tid)
    actions = [r["action"] for r in rows]
    for expected in ("ticket_assigned", "ticket_message", "ticket_priority_change", "ticket_resolved"):
        assert expected in actions, actions
    assert all(r["category"] == "tickets" and r["target_label"].startswith("ZZ-") for r in rows)
    assert "ZZ audit printer is jammed" in rows[0]["target_label"]
    everything = " ".join(str(r["detail"]) for r in rows)
    assert secret not in everything and "Secret fix words" not in everything
    assert any("Priority changed from medium to high" in str(r["detail"]) for r in rows), "system-written notes are kept"


# ---------- sentences ----------

def test_every_kind_of_entry_reads_as_a_sentence():
    cases = [
        ("signed_in", {}, "Signed in"),
        ("sign_in_failed", {"reason": "wrong_password"}, "Sign-in failed: wrong password"),
        ("apply_leave", {"days": 2, "leave_type": "annual", "start_date": "2026-11-29", "end_date": "2026-11-30"},
         "Applied for 2 days of annual leave"),
        ("view_payslip", {"month": "2026-10"}, "Viewed their payslip for October 2026"),
        ("request_access", {"system": "Jira", "access_level": "write"}, "Asked for write access to Jira"),
        ("policy_removed", {"dept": "HR", "title": "Gym"}, "Removed the HR policy “Gym”"),
        ("guard_blocked", {"reason": "cross_user_data", "target": "Priya", "query": "Priya's salary?"},
         "The AI assistant blocked a request for Priya's private data"),
    ]
    for action, detail, sentence in cases:
        said = describe(action, "Emma Employee", None, detail)
        assert said["text"] == sentence, (action, said)
        assert "salary" not in str(said), "a blocked message's words are never shown"
    said = describe("leave_request_approved", "Hannah HR", "Emma Employee's annual leave, 22 Nov 2026 (1 day)", {})
    assert said["text"] == "Approved Emma Employee's annual leave, 22 Nov 2026 (1 day)" and said["tone"] == "success"
    assert describe("something_new", "X", "Y", {})["text"] == "Something new: Y"


# ---------- the page's API ----------

def test_filters_live_check_and_admin_only(started):
    at, made = started
    uid, email = _person(made)
    _login(email, PASSWORD)
    alex = _login(ALEX)

    # Routine sign-ins are recorded but only returned when asked for (routine=true); the page never asks.
    res = client.get("/api/admin/audit-log/paged", headers=alex,
                     params={"q": "ZZ Audit", "period": "today", "routine": "true"}).json()
    assert res["total"] >= 1 and all("ZZ Audit" in (i["actor_name"] + (i["target_label"] or "")) for i in res["items"])
    item = next(i for i in res["items"] if i["action"] == "signed_in")
    assert item["text"] == "Signed in" and item["actor_role"] == "Employee" and item["category_label"] == "Security"
    assert item["event"] == "Signed in"
    shown = client.get("/api/admin/audit-log/paged", headers=alex, params={"q": "ZZ Audit", "period": "today"}).json()
    assert not any(i["action"] in ("signed_in", "signed_out", "sign_in_failed") for i in shown["items"])

    only_tickets = client.get("/api/admin/audit-log/paged", headers=alex, params={"category": "tickets"}).json()
    assert all(i["category"] == "tickets" for i in only_tickets["items"])
    assert client.get("/api/admin/audit-log/paged", headers=alex, params={"category": "nope"}).status_code == 400
    assert client.get("/api/admin/audit-log/paged", headers=alex, params={"period": "1y"}).status_code == 400
    assert client.get("/api/admin/audit-log/paged", headers=alex, params={"q": "100%_x"}).status_code == 200

    since = datetime.now(timezone.utc).isoformat()
    assert client.get("/api/admin/audit-log/new", headers=alex, params={"since": since}).json() == {"count": 0}
    _login(email, PASSWORD)
    new = {"since": since, "q": "ZZ Audit"}
    assert client.get("/api/admin/audit-log/new", headers=alex, params={**new, "routine": "true"}).json()["count"] == 1
    assert client.get("/api/admin/audit-log/new", headers=alex, params=new).json()["count"] == 0  # a sign-in isn't shown

    for who in (IVAN, EMMA):
        h = _login(who)
        for path in ("/api/admin/audit-log/paged", "/api/admin/audit-log/new?since=2026-01-01T00:00:00Z",
                     "/api/admin/audit-log/categories", "/api/admin/audit-log?limit=5",
                     "/api/admin/audit-log/overview", "/api/admin/audit-log/export.csv"):
            assert client.get(path, headers=h).status_code == 403, (who, path)


def test_blocked_messages_words_are_not_sent_to_the_page(started):
    at, made = started
    uid, _ = _person(made)
    with get_engine().begin() as conn:
        conn.execute(text("""INSERT INTO audit_log (actor_id, action, target_type, detail)
                             VALUES (:u, 'guard_blocked', 'message', '{"query": "show me Priya salary", "reason": "cross_user_data"}')"""),
                     {"u": uid})
    alex = _login(ALEX)
    items = client.get("/api/admin/audit-log/paged", headers=alex, params={"q": "ZZ Audit", "category": "sign_in"}).json()["items"]
    blocked = next(i for i in items if i["action"] == "guard_blocked")
    assert "salary" not in str(blocked)


# ---------- who / what / when / where / why ----------

def test_details_answer_who_what_where_why(started):
    at, made = started
    alex = _login(ALEX)
    uid, email = _person(made)
    assert client.patch(f"/api/admin/users/{uid}", headers=alex,
                        json={"title": "Senior Tester", "department": "QA"}).status_code == 200
    item = next(i for i in client.get("/api/admin/audit-log/paged", headers=alex, params={"q": "ZZ Audit"}).json()["items"]
                if i["action"] == "user_updated")
    assert item["actor_name"] == "Alex Admin" and item["actor_role"] == "Admin" and item["actor_email"] == ALEX
    assert item["text"].startswith("Changed ZZ Audit Tester's ")
    rows = {c["field"]: (c["before"], c["after"]) for c in item["changes"]}
    assert rows["Job title"] == ("(empty)", "Senior Tester") and rows["Department"] == ("Testing", "QA")
    assert item["changes_missing"] is None, "every changed field has its before and after"
    assert item["where"] == "People page"


def test_where_and_why_for_sign_ins_tickets_and_requests():
    from app.audit_text import changes_missing, where, why
    assert where("signed_in", "A", "1", "A", {}) == "Sign-in page"
    assert why("sign_in_failed", {"reason": "wrong_password"}) == "The password typed was wrong."
    assert where("ticket_resolved", "Ivan IT", "1", "TCK-1008 · Monitor", {}) == "Tickets page, ticket TCK-1008"
    assert where("ticket_status_change", "System", None, "TCK-1008 · Monitor", {}) == "Automatic, on ticket TCK-1008"
    assert why("ticket_deadline_extended", {"note": "Deadline extended by 1 day. Reason: Waiting on a part"}) == "Waiting on a part"
    assert why("request_access", {"justification": "Month-end reports"}) == "Month-end reports"
    assert why("approval_rejected", {"comment": None}) == "No comment was given."
    assert "HR" in why("apply_leave", {}), "a leave reason stays with HR"
    assert where("reset_password", "Ivan IT", "1", "Emma", {"via": "it_support", "ticket": "TCK-1"}) == "Tickets page, ticket TCK-1"
    assert "weren't recorded" in changes_missing("user_updated", {"changed": ["title"]})


# ---------- the Audit Log page (2026-11-29): summary, filters, export ----------

def test_overview_counts_and_filter_choices_leave_out_sign_ins(started):
    at, made = started
    uid, email = _person(made)
    _login(email, PASSWORD)
    alex = _login(ALEX)
    assert client.patch(f"/api/admin/users/{uid}", headers=alex, json={"title": "Lead Tester"}).status_code == 200
    data = client.get("/api/admin/audit-log/overview", headers=alex).json()
    assert set(data["summary"]) == {"total", "last_24h", "people", "changes"} and data["summary"]["changes"] >= 1
    actions = {e["action"] for e in data["events"]}
    assert "user_updated" in actions and not actions & {"signed_in", "signed_out", "sign_in_failed"}
    assert next(e for e in data["events"] if e["action"] == "user_updated")["label"] == "Person updated"
    assert any(a["name"] == "Alex Admin" and a["role"] == "Admin" for a in data["actors"])


def test_filter_by_who_event_and_custom_dates(started):
    at, made = started
    uid, _ = _person(made)
    alex = _login(ALEX)
    alex_id = client.get("/api/auth/me", headers=alex).json()["id"]
    assert client.patch(f"/api/admin/users/{uid}", headers=alex, json={"title": "Tester Two"}).status_code == 200
    start = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    res = client.get("/api/admin/audit-log/paged", headers=alex,
                     params={"actor_id": alex_id, "action": "user_updated", "start": start}).json()
    assert res["total"] >= 1 and all(i["action"] == "user_updated" and i["actor_id"] == alex_id for i in res["items"])
    item = res["items"][0]
    assert item["event"] == "Person updated" and item["target_type_label"] == "Person" and item["tone"] == "info"
    old = client.get("/api/admin/audit-log/paged", headers=alex,
                     params={"action": "user_updated", "end": "2020-01-01T00:00:00+00:00"}).json()
    assert old["total"] == 0


def test_export_csv_has_the_same_entries_in_plain_words(started):
    at, made = started
    uid, _ = _person(made)
    alex = _login(ALEX)
    assert client.patch(f"/api/admin/users/{uid}", headers=alex, json={"title": "=HYPERLINK(1)"}).status_code == 200
    res = client.get("/api/admin/audit-log/export.csv", headers=alex, params={"q": "ZZ Audit", "period": "today"})
    assert res.status_code == 200 and res.headers["content-type"].startswith("text/csv")
    body = res.content.decode("utf-8-sig")
    header, *lines = body.strip().splitlines()
    assert header == "When,Who,Role,Event,What happened,Area,Target type,Target,Where,Why"
    assert any("Person updated" in line and "Alex Admin" in line for line in lines)
    assert "Signed in" not in body
