"""Recent chats (routers/conversations.py, routers/chat.py, migration 0020): a chat is named after
its first question, both sides of it are saved, each person keeps only their 10 most recent chats,
removing a chat never touches the AI run records behind it, and nobody can write into a chat that
isn't theirs. Everything runs as a throwaway user made here and deleted again afterwards, so the
demo accounts' chats are never touched. Mock mode, email off."""
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.agents.runs_store import chat_title, save_message
from app.db import check_db_connection, get_engine
from app.main import app
from app.routers.conversations import KEEP_CHATS
from app.security import hash_password

pytestmark = pytest.mark.skipif(not check_db_connection()[0], reason="requires a seeded database")

client = TestClient(app)
PASSWORD = "Test@12345"


def _make_user(tag: str) -> tuple[str, dict]:
    email = f"zz.chats.{tag}.{uuid.uuid4().hex[:8]}@test.invalid"
    with get_engine().begin() as conn:
        uid = conn.execute(
            text("""INSERT INTO users (name, email, password_hash, role, department)
                    VALUES ('ZZ Chat Tester', :e, :p, 'employee', 'Testing') RETURNING id"""),
            {"e": email, "p": hash_password(PASSWORD)},
        ).scalar_one()
    res = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert res.status_code == 200, res.text
    return str(uid), {"Authorization": f"Bearer {res.json()['access_token']}"}


def _delete_user(uid: str) -> None:
    with get_engine().connect() as conn:
        runs = [str(r) for r in conn.execute(text("SELECT id FROM agent_runs WHERE user_id = :u"), {"u": uid}).scalars()]
    with get_engine().begin() as conn:
        # A paused chat's saved state (what agents/graph.py's discard_paused_run removes).
        for table in ("checkpoint_writes", "checkpoint_blobs", "checkpoints"):
            conn.execute(text(f"DELETE FROM {table} WHERE thread_id = ANY(:r)"), {"r": runs})
        tickets = [str(t) for t in conn.execute(text("SELECT id FROM tickets WHERE user_id = :u"), {"u": uid}).scalars()]
        conn.execute(text("DELETE FROM ticket_events WHERE ticket_id = ANY(CAST(:t AS uuid[]))"), {"t": tickets})
        conn.execute(text("DELETE FROM tickets WHERE user_id = :u"), {"u": uid})
        conn.execute(text("DELETE FROM notifications WHERE user_id = :u"), {"u": uid})
        for table in ("feedback", "bandit_decisions", "agent_events"):
            conn.execute(text(f"DELETE FROM {table} WHERE run_id = ANY(CAST(:r AS uuid[]))"), {"r": runs})
        conn.execute(text("DELETE FROM agent_runs WHERE user_id = :u"), {"u": uid})
        conn.execute(text("DELETE FROM conversations WHERE user_id = :u"), {"u": uid})
        conn.execute(text("DELETE FROM login_attempts WHERE email LIKE 'zz.chats.%'"))
        conn.execute(text("DELETE FROM users WHERE id = :u"), {"u": uid})


@pytest.fixture
def tester():
    uid, headers = _make_user("a")
    yield uid, headers
    _delete_user(uid)


@pytest.fixture
def other():
    uid, headers = _make_user("b")
    yield uid, headers
    _delete_user(uid)


def _chat(uid: str, minutes_ago: int, question: str | None = None) -> str:
    """A saved chat whose last activity was `minutes_ago` minutes ago."""
    at = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    with get_engine().begin() as conn:
        cid = str(conn.execute(
            text("INSERT INTO conversations (user_id, title, created_at) VALUES (:u, :t, :at) RETURNING id"),
            {"u": uid, "t": question or f"Question {minutes_ago}", "at": at},
        ).scalar_one())
        conn.execute(
            text("INSERT INTO messages (conversation_id, role, content, created_at) VALUES (:c, 'user', :q, :at)"),
            {"c": cid, "q": question or f"Question {minutes_ago}", "at": at},
        )
    return cid


def _run(uid: str, cid: str, status: str) -> str:
    with get_engine().begin() as conn:
        return str(conn.execute(
            text("""INSERT INTO agent_runs (conversation_id, user_id, query, status)
                    VALUES (:c, :u, 'test question', :s) RETURNING id"""),
            {"c": cid, "u": uid, "s": status},
        ).scalar_one())


def _chat_ids(uid: str) -> set[str]:
    with get_engine().connect() as conn:
        return {str(c) for c in conn.execute(text("SELECT id FROM conversations WHERE user_id = :u"), {"u": uid}).scalars()}


def _stream(headers: dict, message: str, conversation_id: str) -> list[dict]:
    from sse_starlette.sse import AppStatus

    # sse-starlette keeps one exit event bound to the first test's event loop; reset it (as the
    # leave-request and password-reset tests do).
    AppStatus.should_exit_event = None
    with client.stream("POST", "/api/chat/stream", headers=headers,
                       json={"message": message, "conversation_id": conversation_id}) as res:
        assert res.status_code == 200, res.read()
        body = "".join(res.iter_text())
    return [json.loads(line[5:]) for line in body.replace("\r\n", "\n").split("\n") if line.startswith("data:")]


# ---------- names ----------

def test_chat_title_is_the_first_question_on_one_line():
    assert chat_title("  My laptop\n won't   connect ") == "My laptop won't connect"
    long = "Why does my second monitor stay black every single time I connect the laptop to the dock"
    title = chat_title(long)
    assert len(title) <= 61 and title.endswith("…")
    assert long.startswith(title[:-1]) and not title[:-1].endswith(" ")
    assert chat_title("x" * 80) == "x" * 60 + "…"  # one long word is cut, not dropped


def test_first_message_names_the_chat_and_later_ones_do_not(tester):
    uid, headers = tester
    cid = client.post("/api/conversations", headers=headers, json={}).json()["id"]
    save_message(cid, "user", "Outlook stopped syncing")
    save_message(cid, "assistant", "Try restarting Outlook.")
    save_message(cid, "user", "Still broken")
    listed = client.get("/api/conversations", headers=headers).json()
    assert listed[0]["title"] == "Outlook stopped syncing"
    assert listed[0]["last_message"] == "Still broken" and listed[0]["message_count"] == 3
    assert listed[0]["last_reply"] == "Try restarting Outlook."


def test_private_hr_matter_gets_a_neutral_name_and_keeps_no_words(tester):
    uid, headers = tester
    cid = client.post("/api/conversations", headers=headers, json={}).json()["id"]
    events = _stream(headers, "I want to report harassment by my manager", cid)
    assert events[-1]["type"] == "final"
    detail = client.get(f"/api/conversations/{cid}", headers=headers).json()
    assert detail["conversation"]["title"] == "Private HR matter"
    assert "harassment" not in json.dumps(detail["messages"]).lower()


# ---------- both sides are saved ----------

def test_the_assistants_answer_is_saved_with_the_question(tester):
    uid, headers = tester
    cid = client.post("/api/conversations", headers=headers, json={}).json()["id"]
    events = _stream(headers, "What's the work from home policy?", cid)
    answer = next(e for e in events if e["type"] in ("final", "confirmation_required"))
    said = answer.get("answer") or answer.get("prompt")
    messages = client.get(f"/api/conversations/{cid}", headers=headers).json()["messages"]
    assert [m["role"] for m in messages][:2] == ["user", "assistant"]
    assert messages[0]["content"] == "What's the work from home policy?"
    assert messages[1]["content"] == said


# ---------- only the 10 most recent are kept ----------

def test_starting_a_chat_removes_the_oldest_beyond_ten(tester):
    uid, headers = tester
    chats = [_chat(uid, minutes_ago=100 - i) for i in range(KEEP_CHATS)]  # chats[0] is the oldest
    new = client.post("/api/conversations", headers=headers, json={}).json()["id"]
    kept = _chat_ids(uid)
    assert len(kept) == KEEP_CHATS and new in kept
    assert chats[0] not in kept and set(chats[1:]) <= kept


def test_a_recently_used_old_chat_is_kept(tester):
    uid, headers = tester
    chats = [_chat(uid, minutes_ago=100 - i) for i in range(KEEP_CHATS)]
    save_message(chats[0], "user", "a new question in my oldest chat")  # now the most recent
    client.post("/api/conversations", headers=headers, json={})
    kept = _chat_ids(uid)
    assert chats[0] in kept and chats[1] not in kept


def test_removing_a_chat_keeps_its_run_records_and_tickets(tester):
    uid, headers = tester
    oldest = _chat(uid, minutes_ago=500)
    run = _run(uid, oldest, "escalated")
    with get_engine().begin() as conn:
        conn.execute(
            text("""INSERT INTO tickets (number, user_id, category, priority, status, summary, run_id)
                    VALUES (:n, :u, 'IT', 'medium', 'open', 'Test ticket', :r)"""),
            {"n": f"ZZ-{uuid.uuid4().hex[:6]}", "u": uid, "r": run},
        )
    for i in range(KEEP_CHATS):
        _chat(uid, minutes_ago=100 - i)
    assert client.post("/api/conversations", headers=headers, json={}).status_code == 200
    assert oldest not in _chat_ids(uid)
    with get_engine().connect() as conn:
        row = conn.execute(text("SELECT conversation_id, status FROM agent_runs WHERE id = :r"), {"r": run}).mappings().one()
        assert row["conversation_id"] is None and row["status"] == "escalated"
        assert conn.execute(text("SELECT count(*) FROM tickets WHERE run_id = :r"), {"r": run}).scalar_one() == 1
        assert conn.execute(text("SELECT count(*) FROM messages WHERE conversation_id = :c"), {"c": oldest}).scalar_one() == 0


@pytest.mark.parametrize("status", ["running", "awaiting_approval", "awaiting_user_confirmation"])
def test_a_chat_still_waiting_on_something_is_never_removed(tester, status):
    uid, headers = tester
    waiting = _chat(uid, minutes_ago=500)
    _run(uid, waiting, status)
    for i in range(KEEP_CHATS):
        _chat(uid, minutes_ago=100 - i)
    client.post("/api/conversations", headers=headers, json={})
    assert waiting in _chat_ids(uid)


def test_the_list_is_newest_first_and_marks_chats_that_became_tickets(tester):
    uid, headers = tester
    older, newer = _chat(uid, minutes_ago=30), _chat(uid, minutes_ago=5)
    run = _run(uid, older, "escalated")
    with get_engine().begin() as conn:
        conn.execute(
            text("""INSERT INTO tickets (number, user_id, category, priority, status, summary, run_id)
                    VALUES (:n, :u, 'IT', 'medium', 'open', 'Test ticket', :r)"""),
            {"n": f"ZZ-{uuid.uuid4().hex[:6]}", "u": uid, "r": run},
        )
    listed = client.get("/api/conversations", headers=headers).json()
    assert [c["id"] for c in listed] == [newer, older]
    assert [c["has_ticket"] for c in listed] == [False, True]


def test_the_list_never_shows_more_than_ten(tester):
    uid, headers = tester
    for i in range(KEEP_CHATS + 2):  # e.g. demo data seeded before the limit existed
        _chat(uid, minutes_ago=100 - i)
    assert len(client.get("/api/conversations", headers=headers).json()) == KEEP_CHATS


# ---------- own chats only ----------

def test_nobody_can_write_into_someone_elses_chat(tester, other):
    uid, headers = tester
    theirs = _chat(other[0], minutes_ago=1, question="Other person's question")
    res = client.post("/api/chat/stream", headers=headers, json={"message": "hello", "conversation_id": theirs})
    assert res.status_code == 404
    with get_engine().connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM messages WHERE conversation_id = :c"), {"c": theirs}).scalar_one() == 1


@pytest.mark.parametrize("bad", ["not-a-uuid", str(uuid.uuid4())])
def test_a_removed_or_made_up_chat_is_refused_clearly(tester, bad):
    _, headers = tester
    res = client.post("/api/chat/stream", headers=headers, json={"message": "hello", "conversation_id": bad})
    assert res.status_code == 404
    assert "no longer available" in res.json()["detail"]
