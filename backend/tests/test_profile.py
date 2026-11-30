"""My profile (routers/profile.py) and changing your own password from it (routers/auth.py).

Every role gets only their own details, read-only. Runs as throwaway people made here (a manager,
someone who reports to them, someone with no manager) and removed afterwards with their sign-in
and password-change audit entries.
"""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import check_db_connection, get_engine
from app.main import app
from app.security import hash_password, verify_password

pytestmark = pytest.mark.skipif(not check_db_connection()[0], reason="requires a seeded database")

client = TestClient(app)
PASSWORD = "Demo@1234"
NEW_PASSWORD = "Brand-new-Pass9"
TAG = "zz.profiletest."


def _login(email: str, password: str = PASSWORD) -> dict:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest.fixture
def people():
    with get_engine().connect() as conn:
        started = conn.execute(text("SELECT now()")).scalar_one()
    run = uuid.uuid4().hex[:8]
    made: dict[str, dict] = {}

    def make(key: str, role: str, manager: str | None = None) -> None:
        email = f"{TAG}{key}.{run}@test.invalid"
        with get_engine().begin() as conn:
            uid = str(conn.execute(
                text("""INSERT INTO users (name, email, password_hash, role, department, title, manager_id)
                        VALUES (:n, :e, :p, :r, 'Testing', 'Tester', :m) RETURNING id"""),
                {"n": f"ZZ {key.title()}", "e": email, "p": hash_password(PASSWORD), "r": role,
                 "m": made[manager]["id"] if manager else None},
            ).scalar_one())
        made[key] = {"id": uid, "email": email}

    make("boss", "manager")
    make("worker", "employee", manager="boss")
    make("solo", "it_support")
    yield made

    with get_engine().begin() as conn:
        ids = [str(i) for i in conn.execute(text("SELECT id FROM users WHERE email LIKE :e"), {"e": f"{TAG}%"}).scalars()]
        conn.execute(text("DELETE FROM audit_log WHERE ts >= :t AND actor_id = ANY(CAST(:u AS uuid[]))"),
                     {"t": started, "u": ids})
        conn.execute(text("DELETE FROM login_attempts WHERE email LIKE :e"), {"e": f"{TAG}%"})
        conn.execute(text("UPDATE users SET manager_id = NULL WHERE id = ANY(CAST(:u AS uuid[]))"), {"u": ids})
        conn.execute(text("DELETE FROM users WHERE id = ANY(CAST(:u AS uuid[]))"), {"u": ids})


def test_profile_shows_my_own_details(people):
    res = client.get("/api/profile", headers=_login(people["worker"]["email"]))
    assert res.status_code == 200, res.text
    p = res.json()
    assert (p["name"], p["email"], p["role"], p["department"], p["title"]) == (
        "ZZ Worker", people["worker"]["email"], "employee", "Testing", "Tester")
    assert p["manager_name"] == "ZZ Boss" and p["manager_approves"] is True
    assert p["team_size"] is None and p["joined_at"]
    assert "password_hash" not in res.text


def test_previous_sign_in_is_the_one_before_this(people):
    email = people["solo"]["email"]
    first = client.get("/api/profile", headers=_login(email)).json()
    assert first["previous_sign_in"] is None  # only the current sign-in so far
    second = client.get("/api/profile", headers=_login(email)).json()
    assert second["previous_sign_in"] is not None


def test_a_manager_sees_their_team_size(people):
    p = client.get("/api/profile", headers=_login(people["boss"]["email"])).json()
    assert p["role"] == "manager" and p["team_size"] == 1 and p["manager_name"] is None


def test_a_former_manager_no_longer_approves(people):
    with get_engine().begin() as conn:
        conn.execute(text("UPDATE users SET role = 'employee' WHERE id = :id"), {"id": people["boss"]["id"]})
    p = client.get("/api/profile", headers=_login(people["worker"]["email"])).json()
    assert p["manager_name"] == "ZZ Boss" and p["manager_approves"] is False


def test_profile_needs_sign_in():
    assert client.get("/api/profile").status_code == 401


def test_changing_my_password_from_my_profile(people):
    email = people["solo"]["email"]
    headers = _login(email)
    wrong = client.post("/api/auth/change-password", headers=headers,
                        json={"current_password": "Not-it-123", "new_password": NEW_PASSWORD})
    assert wrong.status_code == 400 and wrong.json()["detail"] == "Your current password isn't right."
    same = client.post("/api/auth/change-password", headers=headers,
                       json={"current_password": PASSWORD, "new_password": PASSWORD})
    assert same.status_code == 400 and "different from your current one" in same.json()["detail"]
    weak = client.post("/api/auth/change-password", headers=headers,
                       json={"current_password": PASSWORD, "new_password": "short"})
    assert weak.status_code == 400

    ok = client.post("/api/auth/change-password", headers=headers,
                     json={"current_password": PASSWORD, "new_password": NEW_PASSWORD})
    assert ok.status_code == 200, ok.text
    with get_engine().connect() as conn:
        stored = conn.execute(text("SELECT password_hash FROM users WHERE id = :id"), {"id": people["solo"]["id"]}).scalar_one()
        audited = conn.execute(text("""SELECT count(*) FROM audit_log WHERE actor_id = :id AND action = 'change_password'"""),
                               {"id": people["solo"]["id"]}).scalar_one()
    assert verify_password(NEW_PASSWORD, stored) and audited == 1
    _login(email, NEW_PASSWORD)
    assert client.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 401
