"""People / user administration (app/routers/users.py): admin only; new people get a 7-day first
password and the standard leave balances; emails are unique; an admin can't lock themselves out;
deactivating signs the person out at once and returns their open tickets and HR cases to the
queue. Requires a migrated + seeded database. Everyone and everything these tests create is
deleted afterwards."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import check_db_connection, get_engine
from app.main import app

client = TestClient(app)
PASSWORD = "Demo@1234"
EMMA, IVAN, HANNAH, ALEX = (
    "emma.employee@acme.test", "ivan.it@acme.test", "hannah.hr@acme.test", "alex.admin@acme.test",
)
DOMAIN = "people.test"


def _db_available() -> bool:
    ok, _ = check_db_connection()
    return ok


pytestmark = pytest.mark.skipif(not _db_available(), reason="requires a seeded database")


@pytest.fixture(autouse=True, scope="module")
def _remove_test_people():
    yield
    with get_engine().begin() as conn:
        ids = conn.execute(text("SELECT id FROM users WHERE email LIKE :d"), {"d": f"%@{DOMAIN}"}).scalars().all()
        if not ids:
            return
        params = {"ids": [str(i) for i in ids]}
        conn.execute(text("DELETE FROM tickets WHERE number LIKE 'ZZ-%'"))
        conn.execute(text("DELETE FROM hr_cases WHERE number LIKE 'ZZ-%'"))
        conn.execute(text("DELETE FROM notifications WHERE body LIKE '%ZZ-%'"))
        conn.execute(text("DELETE FROM audit_log WHERE target_id = ANY(:ids)"), params)
        conn.execute(text("DELETE FROM login_attempts WHERE email LIKE :d"), {"d": f"%@{DOMAIN}"})
        conn.execute(text("DELETE FROM leave_balances WHERE user_id = ANY(CAST(:ids AS uuid[]))"), params)
        conn.execute(text("DELETE FROM users WHERE id = ANY(CAST(:ids AS uuid[]))"), params)


_tokens: dict[str, dict] = {}


def _h(email: str) -> dict:
    if email not in _tokens:
        res = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
        assert res.status_code == 200, res.text
        _tokens[email] = {"Authorization": f"Bearer {res.json()['access_token']}"}
    return _tokens[email]


def _add(name: str, role: str = "employee", **extra) -> dict:
    res = client.post("/api/admin/users", headers=_h(ALEX), json={
        "name": f"ZZ {name}", "email": f"zz.{name.lower()}@{DOMAIN}", "role": role,
        "department": "Testing", "title": "Tester", **extra,
    })
    assert res.status_code == 201, res.text
    return res.json()


def _ticket(assignee_id: str, number: str, category: str = "IT", status: str = "in_progress") -> None:
    with get_engine().begin() as conn:
        emma = conn.execute(text("SELECT id FROM users WHERE email = :e"), {"e": EMMA}).scalar_one()
        conn.execute(
            text("""INSERT INTO tickets (number, user_id, category, priority, status, summary, assignee_id)
                    VALUES (:n, :u, :c, 'medium', :s, 'Test ticket', :a)"""),
            {"n": number, "u": emma, "c": category, "s": status, "a": assignee_id},
        )


def test_only_admins_can_manage_people():
    for who in (EMMA, IVAN, HANNAH):
        assert client.get("/api/admin/users", headers=_h(who)).status_code == 403
        res = client.post("/api/admin/users", headers=_h(who), json={
            "name": "ZZ Nope", "email": f"zz.nope@{DOMAIN}", "role": "employee", "department": "Testing"})
        assert res.status_code == 403


def test_adding_a_person_gives_a_7_day_first_password_and_leave_balances():
    created = _add("Newstarter", personal_email="new.starter@gmail.com")
    person = created["person"]
    assert person["first_sign_in_pending"] is True
    assert person["email"] == f"zz.newstarter@{DOMAIN}"
    expires = datetime.fromisoformat(created["expires_at"])
    assert timedelta(days=6, hours=23) < expires - datetime.now(timezone.utc) <= timedelta(days=7)

    with get_engine().connect() as conn:
        balances = dict(conn.execute(text("SELECT leave_type, total_days FROM leave_balances WHERE user_id = :u"),
                                     {"u": person["id"]}).all())
        audit = conn.execute(text("SELECT count(*) FROM audit_log WHERE action = 'user_created' AND target_id = :u"),
                             {"u": person["id"]}).scalar_one()
    assert balances == {"annual": 24, "sick": 12, "casual": 7, "parental": 112}
    assert audit == 1

    # The first password works, and only to choose their own (the existing change-password flow).
    login = client.post("/api/auth/login", json={"email": person["email"], "password": created["temporary_password"]})
    assert login.status_code == 200
    assert login.json()["user"]["must_change_password"] is True


def test_emails_must_be_unique_and_valid():
    _add("Unique")
    res = client.post("/api/admin/users", headers=_h(ALEX), json={
        "name": "ZZ Copy", "email": f"ZZ.UNIQUE@{DOMAIN.upper()}", "role": "employee", "department": "Testing"})
    assert res.status_code == 409
    res = client.post("/api/admin/users", headers=_h(ALEX), json={
        "name": "ZZ Bad", "email": "not-an-email", "role": "employee", "department": "Testing"})
    assert res.status_code == 422
    res = client.post("/api/admin/users", headers=_h(ALEX), json={
        "name": "ZZ Same", "email": f"zz.same@{DOMAIN}", "personal_email": f"zz.same@{DOMAIN}",
        "role": "employee", "department": "Testing"})
    assert res.status_code == 422
    res = client.post("/api/admin/users", headers=_h(ALEX), json={
        "name": "ZZ Role", "email": f"zz.role@{DOMAIN}", "role": "manager", "department": "Testing"})
    assert res.status_code == 422


def test_editing_a_person():
    person = _add("Editme")["person"]
    res = client.patch(f"/api/admin/users/{person['id']}", headers=_h(ALEX), json={
        "name": "ZZ Edited Name", "title": "Lead Tester", "department": "Quality",
        "email": f"zz.edited@{DOMAIN}", "personal_email": "edited@gmail.com"})
    assert res.status_code == 200, res.text
    edited = res.json()["person"]
    assert (edited["name"], edited["title"], edited["department"], edited["email"], edited["personal_email"]) == (
        "ZZ Edited Name", "Lead Tester", "Quality", f"zz.edited@{DOMAIN}", "edited@gmail.com")
    cleared = client.patch(f"/api/admin/users/{person['id']}", headers=_h(ALEX), json={"personal_email": None})
    assert cleared.json()["person"]["personal_email"] is None
    # Taking someone else's email is refused.
    assert client.patch(f"/api/admin/users/{person['id']}", headers=_h(ALEX), json={"email": EMMA}).status_code == 409


def test_an_admin_cannot_lock_themselves_out():
    with get_engine().connect() as conn:
        alex_id = str(conn.execute(text("SELECT id FROM users WHERE email = :e"), {"e": ALEX}).scalar_one())
    assert client.patch(f"/api/admin/users/{alex_id}", headers=_h(ALEX), json={"role": "employee"}).status_code == 409
    assert client.post(f"/api/admin/users/{alex_id}/deactivate", headers=_h(ALEX)).status_code == 409
    # Their own name can still be edited.
    same = client.patch(f"/api/admin/users/{alex_id}", headers=_h(ALEX), json={"name": "Alex Admin"})
    assert same.status_code == 200


def test_deactivating_signs_out_at_once_and_returns_their_work_to_the_queue():
    created = _add("Leaver", role="it_support")
    person = created["person"]
    _ticket(person["id"], "ZZ-1001")
    # Set a real password so we can hold a normal session for them.
    with get_engine().begin() as conn:
        conn.execute(text("UPDATE users SET password_hash = (SELECT password_hash FROM users WHERE email = :e), "
                          "must_change_password = false WHERE id = :id"), {"e": EMMA, "id": person["id"]})
    session = client.post("/api/auth/login", json={"email": person["email"], "password": PASSWORD}).json()
    their_headers = {"Authorization": f"Bearer {session['access_token']}"}
    assert client.get("/api/auth/me", headers=their_headers).status_code == 200

    res = client.post(f"/api/admin/users/{person['id']}/deactivate", headers=_h(ALEX))
    assert res.status_code == 200, res.text
    assert res.json()["person"]["is_active"] is False
    assert res.json()["released"]["tickets"] == ["ZZ-1001"]

    assert client.get("/api/auth/me", headers=their_headers).status_code == 401  # signed out at once
    login = client.post("/api/auth/login", json={"email": person["email"], "password": PASSWORD})
    assert (login.status_code, login.json()["detail"]) == (401, "This account is deactivated")

    with get_engine().connect() as conn:
        ticket = conn.execute(text("SELECT id, assignee_id, status FROM tickets WHERE number = 'ZZ-1001'")).one()
        note = conn.execute(text("SELECT note, visibility FROM ticket_events WHERE ticket_id = :t"),
                            {"t": ticket.id}).one()
        told = conn.execute(text("""SELECT count(*) FROM notifications n JOIN users u ON u.id = n.user_id
                                    WHERE u.email = :e AND n.body LIKE '%ZZ-1001%'"""), {"e": IVAN}).scalar_one()
    assert (ticket.assignee_id, ticket.status) == (None, "open")
    assert "was deactivated" in note.note and note.visibility == "internal"
    assert told == 1  # the IT team is told the ticket is back in their queue

    back = client.post(f"/api/admin/users/{person['id']}/reactivate", headers=_h(ALEX))
    assert back.json()["person"]["is_active"] is True
    assert client.post("/api/auth/login", json={"email": person["email"], "password": PASSWORD}).status_code == 200


def test_role_changes_release_only_the_work_the_new_role_cannot_do():
    it_person = _add("Promoted", role="it_support")["person"]
    _ticket(it_person["id"], "ZZ-2001")
    to_admin = client.patch(f"/api/admin/users/{it_person['id']}", headers=_h(ALEX), json={"role": "admin"})
    assert to_admin.json()["released"]["tickets"] == []  # admins can work any ticket

    hr_person = _add("Mover", role="hr")["person"]
    _ticket(hr_person["id"], "ZZ-2002", category="HR")
    with get_engine().begin() as conn:
        emma = conn.execute(text("SELECT id FROM users WHERE email = :e"), {"e": EMMA}).scalar_one()
        conn.execute(text("""INSERT INTO hr_cases (number, reporter_id, category, subject, description, assigned_hr_id, status)
                             VALUES ('ZZ-3001', :r, 'other', 'Test case', 'A test case for role changes.', :hr, 'in_review')"""),
                     {"r": emma, "hr": hr_person["id"]})
    to_employee = client.patch(f"/api/admin/users/{hr_person['id']}", headers=_h(ALEX), json={"role": "employee"})
    released = to_employee.json()["released"]
    assert (released["tickets"], released["hr_cases"]) == (["ZZ-2002"], ["ZZ-3001"])


def test_finding_people():
    _add("Findable")
    found = client.get("/api/admin/users?q=zz.findable", headers=_h(ALEX)).json()
    assert [p["name"] for p in found["people"]] == ["ZZ Findable"]
    assert "Testing" in found["departments"]
    admins = client.get("/api/admin/users?role=admin&state=active", headers=_h(ALEX)).json()["people"]
    assert admins and all(p["role"] == "admin" and p["is_active"] for p in admins)
