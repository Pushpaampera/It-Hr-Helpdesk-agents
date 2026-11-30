"""Track my requests (routers/track.py, the My requests page): tickets, access requests and leave
in one list, each with status steps and a timeline, for the signed-in person only.

Runs as throwaway people (an employee with a manager, and someone else) made here and removed
afterwards with everything they caused. Their access requests go to the throwaway manager, so no
demo account is notified.
"""
from datetime import date, timedelta
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import check_db_connection, get_engine
from app.main import app
from app.mock_apis import approvals as approvals_api
from app.mock_apis import it_system
from app.security import hash_password

pytestmark = pytest.mark.skipif(not check_db_connection()[0], reason="requires a seeded database")

client = TestClient(app)
PASSWORD = "Demo@1234"
TAG = "zz.tracktest."


@pytest.fixture
def world():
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
                {"n": f"ZZ {key.title()} {run}", "e": email, "p": hash_password(PASSWORD), "r": role,
                 "m": made[manager]["id"] if manager else None},
            ).scalar_one())
        made[key] = {"id": uid, "email": email, "name": f"ZZ {key.title()} {run}"}

    make("boss", "manager")
    make("me", "employee", manager="boss")
    make("other", "employee", manager="boss")
    yield {"people": made, "run": run}

    with get_engine().begin() as conn:
        ids = [str(i) for i in conn.execute(text("SELECT id FROM users WHERE email LIKE :e"), {"e": f"{TAG}%"}).scalars()]
        approvals = [str(a) for a in conn.execute(
            text("SELECT id FROM approvals WHERE requester_id = ANY(CAST(:u AS uuid[]))"), {"u": ids}).scalars()]
        tickets = [str(t) for t in conn.execute(
            text("SELECT id FROM tickets WHERE user_id = ANY(CAST(:u AS uuid[]))"), {"u": ids}).scalars()]
        conn.execute(text("DELETE FROM notifications WHERE user_id = ANY(CAST(:u AS uuid[]))"), {"u": ids})
        conn.execute(text("""DELETE FROM audit_log WHERE ts >= :t AND (actor_id = ANY(CAST(:u AS uuid[]))
                             OR target_id = ANY(:targets))"""), {"t": started, "u": ids, "targets": approvals + tickets})
        conn.execute(text("DELETE FROM access_requests WHERE approval_id = ANY(CAST(:a AS uuid[]))"), {"a": approvals})
        conn.execute(text("UPDATE approvals SET resubmitted_from = NULL WHERE id = ANY(CAST(:a AS uuid[]))"), {"a": approvals})
        conn.execute(text("DELETE FROM approvals WHERE id = ANY(CAST(:a AS uuid[]))"), {"a": approvals})
        conn.execute(text("DELETE FROM ticket_events WHERE ticket_id = ANY(CAST(:t AS uuid[]))"), {"t": tickets})
        conn.execute(text("DELETE FROM tickets WHERE id = ANY(CAST(:t AS uuid[]))"), {"t": tickets})
        conn.execute(text("DELETE FROM leave_requests WHERE user_id = ANY(CAST(:u AS uuid[]))"), {"u": ids})
        conn.execute(text("DELETE FROM login_attempts WHERE email LIKE :e"), {"e": f"{TAG}%"})
        conn.execute(text("UPDATE users SET manager_id = NULL WHERE id = ANY(CAST(:u AS uuid[]))"), {"u": ids})
        conn.execute(text("DELETE FROM users WHERE id = ANY(CAST(:u AS uuid[]))"), {"u": ids})


def _login(email: str) -> dict:
    res = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _ticket(user_id: str, run: str, status: str = "in_progress", waiting_on: str | None = None) -> str:
    with get_engine().begin() as conn:
        tid = str(conn.execute(
            text("""INSERT INTO tickets (number, user_id, category, priority, status, summary, waiting_on)
                    VALUES (:n, :u, 'IT', 'medium', :s, 'User asked: "My laptop fan is loud". Best attempt: ...', :w)
                    RETURNING id"""),
            {"n": f"ZZ-{run}-{uuid.uuid4().hex[:4]}", "u": user_id, "s": status, "w": waiting_on},
        ).scalar_one())
        for actor, kind, note, vis in (("tess", "created", "Ticket created automatically", "public"),
                                       ("Ivan IT", "assigned", "Ivan IT took this ticket.", "public"),
                                       ("Ivan IT", "internal_note", "SECRET staff-only note", "internal"),
                                       ("Ivan IT", "question", "Is it plugged in?", "public")):
            conn.execute(text("""INSERT INTO ticket_events (ticket_id, actor, type, note, visibility)
                                 VALUES (:t, :a, :k, :n, :v)"""), {"t": tid, "a": actor, "k": kind, "n": note, "v": vis})
    return tid


def _items(email: str) -> dict:
    res = client.get("/api/track", headers=_login(email))
    assert res.status_code == 200, res.text
    return res.json()


def test_tickets_access_and_leave_together_with_steps(world):
    p, run = world["people"], world["run"]
    tid = _ticket(p["me"]["id"], run, status="waiting", waiting_on="employee")
    access = it_system.request_access(p["me"]["id"], f"TrackSystem-{run}", "read", "For the team report")["approval_id"]
    today = date.today()
    with get_engine().begin() as conn:
        conn.execute(text("""INSERT INTO leave_requests (user_id, leave_type, start_date, end_date, days, reason, status)
                             VALUES (:u, 'annual', :s, :e, 2, 'Family trip', 'pending')"""),
                     {"u": p["me"]["id"], "s": today + timedelta(days=10), "e": today + timedelta(days=11)})

    data = _items(p["me"]["email"])
    kinds = {i["kind"]: i for i in data["items"]}
    assert set(kinds) == {"ticket", "access", "leave"} and data["counts"] == {"open": 3, "finished": 0}

    ticket = kinds["ticket"]
    assert ticket["id"] == tid and ticket["title"] == "My laptop fan is loud" and ticket["link"] == f"/app/tickets?ticket={tid}"
    assert ticket["status_label"] == "Waiting for your answer"
    assert [s["state"] for s in ticket["steps"]] == ["done", "done", "current", "todo"]
    lines = [t["text"] for t in ticket["timeline"]]
    assert lines[0] == "Ticket raised by the Ticket Agent (AI)"
    assert "Ivan IT asked you a question: Is it plugged in?" in lines
    assert not any("SECRET" in line for line in lines)  # internal notes never reach the employee

    req = kinds["access"]
    assert req["id"] == access and req["status_label"] == f"With {p['boss']['name']}"
    assert [s["state"] for s in req["steps"]] == ["done", "current", "todo"]
    assert req["steps"][-1]["label"] == "Granted"  # the goal, not yet reached
    assert req["access"]["id"] == access and req["access"]["status"] == "pending"

    leave = kinds["leave"]
    assert leave["status_label"] == "With HR" and leave["ref"] == "2 days"
    assert [s["label"] for s in leave["steps"]] == ["Asked", "With HR", "Approved"]
    assert "Family trip" not in str(leave)  # the reason isn't repeated back


def test_decisions_show_who_decided_and_why(world):
    p, run = world["people"], world["run"]
    aid = it_system.request_access(p["me"]["id"], f"TrackSystem-{run}", "admin", "Need it")["approval_id"]
    approvals_api.decide(aid, "rejected", "Read access is enough.", p["boss"]["id"])
    item = next(i for i in _items(p["me"]["email"])["items"] if i["id"] == aid)
    assert item["state"] == "declined" and item["status_label"] == "Not granted"
    assert item["steps"][-1] == {"label": "Not granted", "state": "failed"}
    assert item["timeline"][-1]["text"] == f"Not approved by {p['boss']['name']}: Read access is enough."
    assert item["access"]["can_resubmit"] is True


def test_finished_tickets_count_as_finished(world):
    p, run = world["people"], world["run"]
    _ticket(p["me"]["id"], run, status="resolved")
    data = _items(p["me"]["email"])
    assert data["counts"] == {"open": 0, "finished": 1}
    assert data["items"][0]["status_label"] == "Solved" and all(s["state"] == "done" for s in data["items"][0]["steps"])


def test_only_my_own_requests(world):
    p, run = world["people"], world["run"]
    _ticket(p["other"]["id"], run)
    it_system.request_access(p["other"]["id"], f"TrackSystem-{run}", "read", "Theirs")
    assert _items(p["me"]["email"])["items"] == []
    assert client.get("/api/track").status_code == 401
