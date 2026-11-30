"""Resubmitting a rejected access request and the approver's "Waiting for me" list
(routers/approvals.py, migration 0019). Emma reports to Maya Manager, so her requests (and a
resubmitted one) go to Maya; an admin can still decide them. Uses the seeded demo accounts; every request made here
(and its notifications and audit rows) is deleted again, so the demo requests stay as they are."""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import check_db_connection, get_engine
from app.main import app
from app.mock_apis import approvals as approvals_api
from app.mock_apis import it_system

pytestmark = pytest.mark.skipif(not check_db_connection()[0], reason="requires a seeded database")

client = TestClient(app)
PASSWORD = "Demo@1234"
EMMA, PRIYA, ALEX, IVAN = "emma.employee@acme.test", "priya.sharma@acme.test", "alex.admin@acme.test", "ivan.it@acme.test"
MAYA = "maya.manager@acme.test"
_tokens: dict[str, dict] = {}


def _h(email: str) -> dict:
    if email not in _tokens:
        res = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
        assert res.status_code == 200, res.text
        _tokens[email] = {"Authorization": f"Bearer {res.json()['access_token']}"}
    return _tokens[email]


def _id(email: str) -> str:
    with get_engine().connect() as conn:
        return str(conn.execute(text("SELECT id FROM users WHERE email = :e"), {"e": email}).scalar_one())


@pytest.fixture
def system():
    """A made-up system name, so everything a test creates can be found and deleted."""
    name = f"TestSystem-{uuid.uuid4().hex[:8]}"
    yield name
    with get_engine().begin() as conn:
        ids = [str(i) for i in conn.execute(text("SELECT id FROM approvals WHERE payload->>'system' = :s"), {"s": name}).scalars()]
        conn.execute(text("DELETE FROM notifications WHERE body LIKE :b"), {"b": f"%{name}%"})
        conn.execute(text("DELETE FROM audit_log WHERE target_id = ANY(:ids)"), {"ids": ids})
        conn.execute(text("DELETE FROM access_requests WHERE system = :s"), {"s": name})
        conn.execute(text("UPDATE approvals SET resubmitted_from = NULL WHERE payload->>'system' = :s"), {"s": name})
        conn.execute(text("DELETE FROM approvals WHERE payload->>'system' = :s"), {"s": name})


def _rejected(system: str, who: str = EMMA, reason: str = "Read access is enough for that.") -> str:
    made = it_system.request_access(_id(who), system, "admin", "I need it for the quarterly report")
    approvals_api.decide(made["approval_id"], "rejected", reason, _id(ALEX))
    return made["approval_id"]


def _resubmit(aid: str, who: str = EMMA, detail: str = "Read access to export the Q3 sales data, for 2 weeks.",
              level: str | None = "read"):
    body = {"justification": detail}
    if level:
        body["access_level"] = level
    return client.post(f"/api/approvals/{aid}/resubmit", headers=_h(who), json=body)


# ---------- my requests ----------

def test_my_requests_lists_only_my_own(system):
    aid = _rejected(system)
    mine = client.get("/api/approvals/mine", headers=_h(EMMA)).json()
    row = next(r for r in mine if r["id"] == aid)
    assert row["status"] == "rejected" and row["comment"] == "Read access is enough for that."
    assert row["can_resubmit"] is True and row["attempt"] == 1 and row["approver_name"] == "Maya Manager"
    assert aid not in {r["id"] for r in client.get("/api/approvals/mine", headers=_h(PRIYA)).json()}


# ---------- resubmitting ----------

def test_resubmit_makes_a_new_linked_request_to_the_same_approver(system):
    aid = _rejected(system)
    res = _resubmit(aid)
    assert res.status_code == 200, res.text
    mine = {r["id"]: r for r in res.json()}
    assert mine[aid]["resubmitted"] is True and mine[aid]["can_resubmit"] is False
    new = next(r for r in mine.values() if r["resubmitted_from"] == aid)
    assert new["status"] == "pending" and new["attempt"] == 2 and new["approver_name"] == "Maya Manager"
    assert new["payload"]["access_level"] == "read" and new["payload"]["system"] == system
    assert new["payload"]["justification"] == "Read access to export the Q3 sales data, for 2 weeks."
    with get_engine().connect() as conn:
        request = conn.execute(text("SELECT access_level, status FROM access_requests WHERE approval_id = :a"),
                               {"a": new["id"]}).mappings().one()
        bell = conn.execute(text("""SELECT title, body FROM notifications WHERE user_id = :u AND body LIKE :b
                                    ORDER BY created_at DESC LIMIT 1"""), {"u": _id(MAYA), "b": f"%{system}%"}).mappings().one()
        audit = conn.execute(text("SELECT action FROM audit_log WHERE target_id = :a"), {"a": new["id"]}).scalars().all()
    assert dict(request) == {"access_level": "read", "status": "pending"}
    assert "asked again" in bell["title"] and "Read access is enough for that." in bell["body"] and "attempt 2" in bell["body"]
    assert "request_access_resubmitted" in audit


def test_the_level_can_stay_the_same(system):
    aid = _rejected(system)
    new = next(r for r in _resubmit(aid, level=None).json() if r["resubmitted_from"] == aid)
    assert new["payload"]["access_level"] == "admin"


def test_a_rejection_can_be_resubmitted_only_once(system):
    aid = _rejected(system)
    assert _resubmit(aid).status_code == 200
    res = _resubmit(aid)
    assert res.status_code == 409 and "already" in res.json()["detail"]


def test_only_a_rejected_request_and_only_your_own(system):
    pending = it_system.request_access(_id(EMMA), system, "read", "For the monthly report")["approval_id"]
    assert _resubmit(pending).status_code == 409
    aid = _rejected(system)
    assert _resubmit(aid, who=PRIYA).status_code == 404
    assert client.post("/api/approvals/not-a-uuid/resubmit", headers=_h(EMMA), json={"justification": "x" * 20}).status_code == 422


@pytest.mark.parametrize("detail,level", [("too short", "read"), ("x" * 1001, "read"), ("A good long reason here", "owner")])
def test_detail_and_level_are_checked(system, detail, level):
    aid = _rejected(system)
    assert _resubmit(aid, detail=detail, level=level).status_code == 400
    assert client.get("/api/approvals/mine", headers=_h(EMMA)).json()[0]["id"] == aid  # nothing new made


def test_three_attempts_at_most(system):
    first = _rejected(system)
    second = next(r for r in _resubmit(first).json() if r["resubmitted_from"] == first)["id"]
    approvals_api.decide(second, "rejected", "Still not needed.", _id(ALEX))
    third = next(r for r in _resubmit(second).json() if r["resubmitted_from"] == second)
    assert third["attempt"] == 3
    approvals_api.decide(third["id"], "rejected", "No.", _id(ALEX))
    row = next(r for r in client.get("/api/approvals/mine", headers=_h(EMMA)).json() if r["id"] == third["id"])
    assert row["can_resubmit"] is False
    res = _resubmit(third["id"])
    assert res.status_code == 409 and "3 times" in res.json()["detail"]


# ---------- the approver's side ----------

def test_waiting_for_me_shows_the_attempt_and_the_earlier_reason(system):
    aid = _rejected(system)
    new_id = next(r for r in _resubmit(aid).json() if r["resubmitted_from"] == aid)["id"]
    waiting = client.get("/api/approvals?status=pending&scope=mine", headers=_h(MAYA)).json()
    row = next(r for r in waiting if r["id"] == new_id)
    assert row["attempt"] == 2 and row["previous_reason"] == "Read access is enough for that."
    assert row["previous_payload"]["access_level"] == "admin"
    assert all(r["approver_id"] == _id(MAYA) for r in waiting)
    assert client.get("/api/approvals?scope=mine", headers=_h(IVAN)).json() == []  # nothing addressed to IT support


def test_deciding_a_resubmitted_request_tells_the_requester(system):
    aid = _rejected(system)
    new_id = next(r for r in _resubmit(aid).json() if r["resubmitted_from"] == aid)["id"]
    res = client.post(f"/api/approvals/{new_id}/decide", headers=_h(ALEX), json={"decision": "approved"})
    assert res.status_code == 200
    assert approvals_api.get(new_id)["status"] == "approved"
    with get_engine().connect() as conn:  # sent after the 5-second undo window (the test client waits)
        bell = conn.execute(text("""SELECT title, link FROM notifications WHERE user_id = :u AND body LIKE :b
                                    AND kind = 'approval_approved'"""), {"u": _id(EMMA), "b": f"%{system}%"}).mappings().one()
    assert bell["title"] == "Your request has been approved" and bell["link"] == "/app/my-requests"
