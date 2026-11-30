"""The manager role (migration 0023, routers/manager.py, operator's plan 2026-11-28).

A manager approves system-access requests from the people who report to them (users.manager_id);
with no active manager an admin decides. On their Overview a manager sees their own team, who of
them is away (approved leave only: type and dates, never the reason) and the requests waiting for
them, and nothing else: no HR lists, reports, company dashboards or other teams' requests.

Everything runs as throwaway people made here (role manager / employee) and removed afterwards,
with every request, leave, notification and audit entry they caused. Alex (admin) is only used to
call the People page; his sign-in entries from this run are removed too.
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
from app.mock_apis.directory import pick_access_approver
from app.security import hash_password

pytestmark = pytest.mark.skipif(not check_db_connection()[0], reason="requires a seeded database")

client = TestClient(app)
PASSWORD = "Demo@1234"
ALEX = "alex.admin@acme.test"
TAG = "zz.mgrtest."


def _login(email: str) -> dict:
    res = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _role(user_id: str) -> str:
    with get_engine().connect() as conn:
        return conn.execute(text("SELECT role FROM users WHERE id = :id"), {"id": user_id}).scalar_one()


def _approver(approval_id: str) -> str:
    return str(approvals_api.get(approval_id)["approver_id"])


@pytest.fixture
def world():
    """Two managers with one report each, plus someone with no manager. All throwaway."""
    with get_engine().connect() as conn:
        started = conn.execute(text("SELECT now()")).scalar_one()
    run = uuid.uuid4().hex[:8]
    system = f"MgrTestSystem-{run}"
    made: dict[str, dict] = {}

    def make(key: str, role: str, manager: str | None = None) -> dict:
        email = f"{TAG}{key}.{run}@test.invalid"
        name = f"ZZ {key.title()} {run}"
        with get_engine().begin() as conn:
            uid = str(conn.execute(
                text("""INSERT INTO users (name, email, password_hash, role, department, title, manager_id)
                        VALUES (:n, :e, :p, :r, 'Testing', 'Tester', :m) RETURNING id"""),
                {"n": name, "e": email, "p": hash_password(PASSWORD), "r": role,
                 "m": made[manager]["id"] if manager else None},
            ).scalar_one())
        made[key] = {"id": uid, "email": email, "name": name}
        return made[key]

    make("mona", "manager")
    make("max", "manager")
    make("ella", "employee", manager="mona")
    make("eric", "employee", manager="max")
    make("nina", "employee")  # no manager
    yield {"people": made, "system": system}

    with get_engine().begin() as conn:
        # Every throwaway person (also any left by an interrupted earlier run).
        ids = [str(i) for i in conn.execute(text("SELECT id FROM users WHERE email LIKE :e"), {"e": f"{TAG}%"}).scalars()]
        approvals = [str(a) for a in conn.execute(
            text("SELECT id FROM approvals WHERE payload->>'system' = :s OR requester_id = ANY(CAST(:u AS uuid[]))"),
            {"s": system, "u": ids}).scalars()]
        conn.execute(text("DELETE FROM notifications WHERE user_id = ANY(CAST(:u AS uuid[])) OR body LIKE :b"),
                     {"u": ids, "b": f"%{system}%"})
        conn.execute(text("""DELETE FROM audit_log WHERE ts >= :t AND (actor_id = ANY(CAST(:u AS uuid[]))
                             OR target_id = ANY(:targets))"""), {"t": started, "u": ids, "targets": ids + approvals})
        conn.execute(text("DELETE FROM access_requests WHERE approval_id = ANY(CAST(:a AS uuid[]))"), {"a": approvals})
        conn.execute(text("UPDATE approvals SET resubmitted_from = NULL WHERE id = ANY(CAST(:a AS uuid[]))"), {"a": approvals})
        conn.execute(text("DELETE FROM approvals WHERE id = ANY(CAST(:a AS uuid[]))"), {"a": approvals})
        conn.execute(text("DELETE FROM leave_requests WHERE user_id = ANY(CAST(:u AS uuid[]))"), {"u": ids})
        conn.execute(text("DELETE FROM leave_balances WHERE user_id = ANY(CAST(:u AS uuid[]))"), {"u": ids})
        conn.execute(text("DELETE FROM login_attempts WHERE email LIKE :e"), {"e": f"{TAG}%"})
        conn.execute(text("UPDATE users SET manager_id = NULL WHERE id = ANY(CAST(:u AS uuid[]))"), {"u": ids})
        conn.execute(text("DELETE FROM users WHERE id = ANY(CAST(:u AS uuid[]))"), {"u": ids})
        conn.execute(text("""DELETE FROM audit_log WHERE ts >= :t AND action = 'signed_in'
                             AND actor_id = (SELECT id FROM users WHERE email = :a)"""), {"t": started, "a": ALEX})


def _ask(world, who: str, level: str = "read") -> dict:
    made = it_system.request_access(world["people"][who]["id"], world["system"], level, "For the monthly team report")
    assert made["success"], made
    return made


# ---------- who approves ----------

def test_a_request_goes_to_the_requesters_manager(world):
    made = _ask(world, "ella")
    assert made["approver_id"] == world["people"]["mona"]["id"] and made["approver_role"] == "manager"


def test_with_no_manager_an_admin_decides(world):
    made = _ask(world, "nina")
    assert made["approver_role"] == "admin" and _role(made["approver_id"]) == "admin"
    # A manager's own request goes to an admin too (they don't report to anyone here).
    assert _ask(world, "mona")["approver_role"] == "admin"


def test_an_inactive_or_former_manager_never_approves(world):
    p = world["people"]
    with get_engine().begin() as conn:
        conn.execute(text("UPDATE users SET is_active = false WHERE id = :id"), {"id": p["mona"]["id"]})
    assert pick_access_approver(p["ella"]["id"])["role"] == "admin"
    with get_engine().begin() as conn:
        conn.execute(text("UPDATE users SET is_active = true, role = 'employee' WHERE id = :id"), {"id": p["mona"]["id"]})
    assert pick_access_approver(p["ella"]["id"])["role"] == "admin"


# ---------- the manager's Overview ----------

def test_overview_shows_only_my_team_and_never_leave_reasons(world):
    p = world["people"]
    today = date.today()
    with get_engine().begin() as conn:
        for who, start, end, status in (("ella", today, today + timedelta(days=2), "approved"),
                                        ("ella", today + timedelta(days=10), today + timedelta(days=11), "pending"),
                                        ("eric", today, today, "approved")):
            conn.execute(text("""INSERT INTO leave_requests (user_id, leave_type, start_date, end_date, days, reason, status)
                                 VALUES (:u, 'annual', :s, :e, :d, 'A private family matter', :st)"""),
                         {"u": p[who]["id"], "s": start, "e": end, "d": (end - start).days + 1, "st": status})
    mine = _ask(world, "ella")["approval_id"]
    _ask(world, "eric")  # Max's team: not Mona's business

    res = client.get("/api/manager/overview", headers=_login(p["mona"]["email"]))
    assert res.status_code == 200, res.text
    data = res.json()
    assert [m["name"] for m in data["team"]] == [p["ella"]["name"]]
    assert data["team"][0]["away_until"] == (today + timedelta(days=2)).isoformat()
    assert [(a["name"], a["start_date"]) for a in data["away"]] == [(p["ella"]["name"], today.isoformat())]  # approved only
    assert [w["id"] for w in data["waiting"]] == [mine]
    assert data["waiting"][0]["system"] == world["system"] and data["waiting"][0]["justification"]
    assert "private family matter" not in res.text and "reason" not in res.text  # leave reasons stay with HR


def test_overview_lists_my_recent_decisions(world):
    p = world["people"]
    aid = _ask(world, "ella")["approval_id"]
    approvals_api.decide(aid, "approved", "Fine for the report.", p["mona"]["id"])
    data = client.get("/api/manager/overview", headers=_login(p["mona"]["email"])).json()
    assert data["waiting"] == []
    assert data["recent_decisions"][0]["id"] == aid and data["recent_decisions"][0]["status"] == "approved"


def test_overview_is_for_managers_only(world):
    assert client.get("/api/manager/overview", headers=_login(world["people"]["ella"]["email"])).status_code == 403
    assert client.get("/api/manager/overview").status_code == 401


# ---------- what a manager may not see or do ----------

@pytest.mark.parametrize("path", [
    "/api/hr/leave-requests?status=pending", "/api/hr/overview", "/api/reports/summary?days=30",
    "/api/analytics/kpis", "/api/admin/users", "/api/admin/audit-log?limit=5",
])
def test_a_manager_gets_no_hr_reports_or_admin_data(world, path):
    assert client.get(path, headers=_login(world["people"]["mona"]["email"])).status_code == 403


def test_a_manager_sees_and_decides_only_their_teams_requests(world):
    p = world["people"]
    mine = _ask(world, "ella")["approval_id"]
    other = _ask(world, "eric")["approval_id"]
    mona = _login(p["mona"]["email"])
    listed = {a["id"] for a in client.get("/api/approvals?status=pending", headers=mona).json()}
    assert mine in listed and other not in listed
    assert all(a["approver_id"] == p["mona"]["id"] for a in client.get("/api/approvals", headers=mona).json())

    res = client.post(f"/api/approvals/{other}/decide", headers=mona, json={"decision": "approved"})
    assert res.status_code == 403
    res = client.post(f"/api/approvals/{mine}/decide", headers=mona, json={"decision": "rejected", "comment": "Read the shared copy."})
    assert res.status_code == 200, res.text
    assert approvals_api.get(mine)["status"] == "rejected" and approvals_api.get(other)["status"] == "pending"


def test_a_resubmitted_request_goes_back_to_the_manager(world):
    p = world["people"]
    aid = _ask(world, "ella", level="admin")["approval_id"]
    approvals_api.decide(aid, "rejected", "Read access is enough.", p["mona"]["id"])
    res = client.post(f"/api/approvals/{aid}/resubmit", headers=_login(p["ella"]["email"]),
                      json={"justification": "Read access to export the team's Q3 numbers.", "access_level": "read"})
    assert res.status_code == 200, res.text
    new = next(r for r in res.json() if r["resubmitted_from"] == aid)
    assert new["approver_name"] == p["mona"]["name"]


# ---------- People page: role Manager and "Reports to" ----------

def test_people_page_sets_reports_to_and_checks_it(world):
    p = world["people"]
    alex = _login(ALEX)
    listing = client.get("/api/admin/users?state=all", headers=alex).json()
    assert {p["mona"]["id"], p["max"]["id"]} <= {m["id"] for m in listing["managers"]}
    nina = next(x for x in listing["people"] if x["id"] == p["nina"]["id"])
    assert nina["manager_id"] is None and nina["manager_name"] is None

    res = client.patch(f"/api/admin/users/{p['nina']['id']}", headers=alex, json={"manager_id": p["mona"]["id"]})
    assert res.status_code == 200, res.text
    assert res.json()["person"]["manager_name"] == p["mona"]["name"]
    with get_engine().connect() as conn:
        audit = conn.execute(text("""SELECT detail FROM audit_log WHERE action = 'user_updated' AND target_id = :id
                                     ORDER BY ts DESC LIMIT 1"""), {"id": p["nina"]["id"]}).scalar_one()
    assert audit["changes"]["manager_id"] == [None, p["mona"]["name"]]

    for bad in (p["ella"]["id"], p["nina"]["id"], "not-a-uuid"):  # not a manager / themselves / nonsense
        assert client.patch(f"/api/admin/users/{p['nina']['id']}", headers=alex, json={"manager_id": bad}).status_code == 422
    # Mona now reports to Max, so Max can't report to Mona (no loops).
    client.patch(f"/api/admin/users/{p['mona']['id']}", headers=alex, json={"manager_id": p["max"]["id"]})
    assert client.patch(f"/api/admin/users/{p['max']['id']}", headers=alex, json={"manager_id": p["mona"]["id"]}).status_code == 422

    res = client.patch(f"/api/admin/users/{p['nina']['id']}", headers=alex, json={"manager_id": None})
    assert res.status_code == 200 and res.json()["person"]["manager_id"] is None


def test_new_person_can_be_a_manager_with_a_manager(world):
    alex = _login(ALEX)
    email = f"{TAG}new.{uuid.uuid4().hex[:6]}@test.invalid"
    res = client.post("/api/admin/users", headers=alex, json={
        "name": "ZZ New Manager", "email": email, "role": "manager", "department": "Testing", "title": "Lead",
        "manager_id": world["people"]["max"]["id"]})
    assert res.status_code == 201, res.text
    person = res.json()["person"]  # removed with the rest (its email starts with TAG)
    assert person["role"] == "manager" and person["manager_name"] == world["people"]["max"]["name"]


# ---------- waiting requests move when the reporting line changes ----------

def test_demoting_a_manager_sends_their_waiting_requests_to_an_admin(world):
    p = world["people"]
    aid = _ask(world, "ella")["approval_id"]
    res = client.patch(f"/api/admin/users/{p['mona']['id']}", headers=_login(ALEX), json={"role": "employee"})
    assert res.status_code == 200, res.text
    assert len(res.json()["requests_moved"]) == 1
    assert _role(_approver(aid)) == "admin"
    with get_engine().connect() as conn:
        told = conn.execute(text("SELECT count(*) FROM notifications WHERE user_id = :u AND kind = 'approval_pending' AND link = '/app/approvals' AND created_at > now() - interval '1 minute' AND body LIKE '%It now comes to you%'"),
                            {"u": _approver(aid)}).scalar_one()
    assert told >= 1


def test_a_new_manager_takes_over_waiting_requests(world):
    p = world["people"]
    aid = _ask(world, "ella")["approval_id"]
    res = client.patch(f"/api/admin/users/{p['ella']['id']}", headers=_login(ALEX), json={"manager_id": p["max"]["id"]})
    assert res.status_code == 200, res.text
    assert _approver(aid) == p["max"]["id"]
    assert [m["to"] for m in res.json()["requests_moved"]] == [p["max"]["name"]]


def test_deactivating_a_manager_moves_their_waiting_requests(world):
    p = world["people"]
    aid = _ask(world, "eric")["approval_id"]
    res = client.post(f"/api/admin/users/{p['max']['id']}/deactivate", headers=_login(ALEX))
    assert res.status_code == 200, res.text
    assert _role(_approver(aid)) == "admin"
