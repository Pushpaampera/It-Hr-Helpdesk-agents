"""People following a ticket (CC; routers/tickets.py followers, migration 0018): who can add and
remove them, what a follower can see and do (read only, never staff notes, never HR tickets),
the bell notifications they get, and that followed tickets stay out of people's own lists. Uses
the seeded demo accounts; every ticket made here (and with it its followers) is deleted again."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.agents import ticketing
from app.db import check_db_connection, get_engine
from app.main import app

pytestmark = pytest.mark.skipif(not check_db_connection()[0], reason="requires a seeded database")

client = TestClient(app)
PASSWORD = "Demo@1234"
EMMA, PRIYA, AIDEN = "emma.employee@acme.test", "priya.sharma@acme.test", "aiden.ramirez@acme.test"
IVAN, HANNAH, ALEX = "ivan.it@acme.test", "hannah.hr@acme.test", "alex.admin@acme.test"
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
def ticket():
    created: list[str] = []

    def _make(route: str = "IT", owner: str = EMMA) -> str:
        t = ticketing.create_ticket(_id(owner), None, route, "Test ticket: my laptop won't start", {"original_question": "x"})
        created.append(t["ticket_id"])
        return t["ticket_id"]

    yield _make
    with get_engine().begin() as conn:
        for tid in created:
            conn.execute(text("DELETE FROM notifications WHERE link LIKE :l"), {"l": f"%{tid}%"})
            conn.execute(text("DELETE FROM tickets WHERE id = :id"), {"id": tid})


def _add(tid: str, who: str, person: str):
    return client.post(f"/api/tickets/{tid}/followers", headers=_h(who), json={"user_id": _id(person)})


def _bells(tid: str, person: str) -> list[str]:
    with get_engine().connect() as conn:
        return conn.execute(text("SELECT title FROM notifications WHERE link LIKE :l AND user_id = :u ORDER BY created_at"),
                            {"l": f"%{tid}%", "u": _id(person)}).scalars().all()


# ---------- adding ----------

def test_the_requester_adds_a_colleague_who_can_then_read_it(ticket):
    tid = ticket()
    assert client.get(f"/api/tickets/{tid}", headers=_h(PRIYA)).status_code == 404  # not before
    res = _add(tid, EMMA, PRIYA)
    assert res.status_code == 200, res.text
    assert [f["name"] for f in res.json()["followers"]] == ["Priya Sharma"]
    assert any(e["type"] == "follower_added" and "Priya Sharma" in e["note"] for e in res.json()["events"])
    assert any("added you to ticket" in t for t in _bells(tid, PRIYA))

    view = client.get(f"/api/tickets/{tid}", headers=_h(PRIYA))
    assert view.status_code == 200
    perms = view.json()["permissions"]
    assert perms["is_follower"] and not perms["can_manage"] and not perms["is_requester"]
    assert not perms["staff_view"] and not perms["can_add_followers"]
    assert "context" not in view.json()["ticket"]  # the AI's working notes stay staff-only


def test_the_team_can_add_people_too(ticket):
    tid = ticket()
    assert _add(tid, IVAN, AIDEN).status_code == 200
    assert _add(tid, ALEX, PRIYA).status_code == 200


def test_who_cannot_add_people(ticket):
    tid = ticket()
    assert _add(tid, PRIYA, AIDEN).status_code == 404   # can't even see the ticket
    _add(tid, EMMA, PRIYA)
    assert _add(tid, PRIYA, AIDEN).status_code == 403   # a follower can't add others
    assert _add(tid, HANNAH, AIDEN).status_code == 404  # HR don't see IT tickets


def test_no_duplicates_no_requester_and_a_limit(ticket):
    tid = ticket()
    assert _add(tid, EMMA, PRIYA).status_code == 200
    assert _add(tid, EMMA, PRIYA).status_code == 409
    assert _add(tid, IVAN, EMMA).status_code == 400  # she raised it
    res = client.post(f"/api/tickets/{tid}/followers", headers=_h(EMMA),
                      json={"user_id": "00000000-0000-0000-0000-000000000000"})
    assert res.status_code == 404


def test_hr_tickets_cannot_have_followers(ticket):
    tid = ticket("HR")
    res = _add(tid, EMMA, PRIYA)
    assert res.status_code == 400 and "HR" in res.json()["detail"]
    assert client.get(f"/api/tickets/{tid}", headers=_h(EMMA)).json()["permissions"]["can_add_followers"] is False


def test_a_follower_never_sees_an_hr_ticket_even_if_a_row_exists(ticket):
    """Belt and braces: even a follower row on an HR ticket gives no access."""
    tid = ticket("HR")
    with get_engine().begin() as conn:
        conn.execute(text("INSERT INTO ticket_cc (ticket_id, user_id, added_by_name) VALUES (:t, :u, 'test')"),
                     {"t": tid, "u": _id(PRIYA)})
    assert client.get(f"/api/tickets/{tid}", headers=_h(PRIYA)).status_code == 404
    following = client.get("/api/tickets?scope=following", headers=_h(PRIYA)).json()
    assert tid not in {t["id"] for t in following}


# ---------- what a follower sees and can do ----------

def test_a_follower_reads_but_cannot_write_or_change(ticket):
    tid = ticket()
    _add(tid, EMMA, PRIYA)
    assert client.post(f"/api/tickets/{tid}/messages", headers=_h(PRIYA), json={"body": "Any news?"}).status_code == 403
    assert client.patch(f"/api/tickets/{tid}", headers=_h(PRIYA), json={"status": "closed"}).status_code == 403
    assert client.post(f"/api/tickets/{tid}/extend", headers=_h(PRIYA),
                       json={"hours": 24, "reason": "x"}).status_code == 403
    files = client.post(f"/api/tickets/{tid}/attachments", headers=_h(PRIYA),
                        files=[("files", ("a.txt", b"hello", "text/plain"))])
    assert files.status_code == 403


def test_a_follower_never_sees_staff_notes(ticket):
    tid = ticket()
    _add(tid, EMMA, PRIYA)
    client.post(f"/api/tickets/{tid}/messages", headers=_h(IVAN), json={"body": "Internal: check the BIOS", "kind": "internal"})
    client.post(f"/api/tickets/{tid}/messages", headers=_h(IVAN), json={"body": "We're ordering a new battery", "kind": "reply"})
    notes = [e["note"] for e in client.get(f"/api/tickets/{tid}", headers=_h(PRIYA)).json()["events"]]
    assert "We're ordering a new battery" in notes
    assert "Internal: check the BIOS" not in notes


def test_followed_tickets_stay_out_of_own_lists(ticket):
    tid = ticket()
    _add(tid, EMMA, PRIYA)
    own = {t["id"] for t in client.get("/api/tickets", headers=_h(PRIYA)).json()}
    following = client.get("/api/tickets?scope=following", headers=_h(PRIYA)).json()
    paged = client.get("/api/tickets/paged?scope=following", headers=_h(PRIYA)).json()
    assert tid not in own
    assert [t["id"] for t in following] == [tid] and following[0]["following"] is True
    assert [t["id"] for t in paged["items"]] == [tid] and paged["total"] == 1
    emma_list = client.get("/api/tickets", headers=_h(EMMA)).json()
    assert next(t for t in emma_list if t["id"] == tid)["following"] is False


# ---------- notifications ----------

def test_followers_hear_about_the_teams_updates_only(ticket):
    tid = ticket()
    _add(tid, EMMA, PRIYA)
    before = len(_bells(tid, PRIYA))
    client.post(f"/api/tickets/{tid}/messages", headers=_h(IVAN), json={"body": "Note to self", "kind": "internal"})
    client.post(f"/api/tickets/{tid}/messages", headers=_h(EMMA), json={"body": "Still broken"})
    assert len(_bells(tid, PRIYA)) == before  # no bell for staff notes or Emma's own messages
    client.post(f"/api/tickets/{tid}/messages", headers=_h(IVAN), json={"body": "Battery ordered", "kind": "reply"})
    client.post(f"/api/tickets/{tid}/extend", headers=_h(IVAN), json={"hours": 48, "reason": "Waiting for the battery"})
    client.patch(f"/api/tickets/{tid}", headers=_h(IVAN), json={"status": "resolved", "resolution": "Replaced the battery."})
    client.post(f"/api/tickets/{tid}/messages", headers=_h(EMMA), json={"body": "It died again"})  # reopens
    titles = _bells(tid, PRIYA)[before:]
    assert any("replied on" in t for t in titles)
    assert any("needs a little more time" in t for t in titles)
    assert any("is resolved" in t for t in titles)
    assert any("was reopened" in t for t in titles)
    assert len(titles) == 4
    with get_engine().connect() as conn:
        statuses = set(conn.execute(text("SELECT email_status FROM notifications WHERE link LIKE :l AND user_id = :u"),
                                    {"l": f"%{tid}%", "u": _id(PRIYA)}).scalars())
    assert statuses == {"not_requested"}  # bell only: an email is never even tried


# ---------- removing ----------

def test_a_follower_can_stop_following(ticket):
    tid = ticket()
    _add(tid, EMMA, PRIYA)
    res = client.delete(f"/api/tickets/{tid}/followers/{_id(PRIYA)}", headers=_h(PRIYA))
    assert res.status_code == 200 and res.json() == {"stopped_following": True}
    assert client.get(f"/api/tickets/{tid}", headers=_h(PRIYA)).status_code == 404
    events = client.get(f"/api/tickets/{tid}", headers=_h(EMMA)).json()["events"]
    assert any(e["type"] == "follower_removed" and "stopped following" in e["note"] for e in events)


def test_only_the_requester_or_the_team_remove_others(ticket):
    tid = ticket()
    _add(tid, EMMA, PRIYA)
    _add(tid, EMMA, AIDEN)
    assert client.delete(f"/api/tickets/{tid}/followers/{_id(AIDEN)}", headers=_h(PRIYA)).status_code == 403
    res = client.delete(f"/api/tickets/{tid}/followers/{_id(AIDEN)}", headers=_h(EMMA))
    assert res.status_code == 200 and [f["name"] for f in res.json()["followers"]] == ["Priya Sharma"]
    assert client.delete(f"/api/tickets/{tid}/followers/{_id(PRIYA)}", headers=_h(IVAN)).status_code == 200
    assert client.delete(f"/api/tickets/{tid}/followers/{_id(PRIYA)}", headers=_h(IVAN)).status_code == 404


# ---------- finding people ----------

def test_finding_people_to_add(ticket):
    tid = ticket()
    res = client.get(f"/api/tickets/{tid}/followers/candidates?q=pri", headers=_h(EMMA))
    assert res.status_code == 200
    people = res.json()
    assert [p["name"] for p in people] == ["Priya Sharma"]
    assert set(people[0]) == {"id", "name", "department", "title"}  # no email
    assert client.get(f"/api/tickets/{tid}/followers/candidates?q=em", headers=_h(EMMA)).json() == []  # not herself
    assert client.get(f"/api/tickets/{tid}/followers/candidates?q=p", headers=_h(EMMA)).json() == []   # 2+ letters
    assert client.get(f"/api/tickets/{tid}/followers/candidates?q=%25", headers=_h(EMMA)).json() == []  # "%" is literal
    _add(tid, EMMA, PRIYA)
    assert client.get(f"/api/tickets/{tid}/followers/candidates?q=pri", headers=_h(EMMA)).json() == []
    assert client.get(f"/api/tickets/{tid}/followers/candidates?q=ai", headers=_h(PRIYA)).status_code == 403
