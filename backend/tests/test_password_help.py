"""Password help (2026-11-27, migration 0022):

  * In the chat (app/agents/password_help.py): a forgotten password for anything outside this
    HelpDesk (Outlook / Teams, Windows, Git, payroll...) raises a high-priority IT ticket; the Task Action Agent asks
    which password first if the message doesn't say. Nothing is reset in the chat.
  * On the sign-in page (app/routers/forgot_password.py): the HelpDesk's own password is reset with
    a 6-digit code sent to the WORK email; "I can't open my email" raises an IT ticket, and IT
    support issues a temporary HelpDesk password from it.

Everything runs as throwaway people made here and removed afterwards (with their tickets, the
notifications about them, their audit entries and limits). Emails are never sent: the code email is
replaced so the test can read the code, and SMTP is off when the suite runs."""
import asyncio
import json
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.agents import password_help as pw_help
from app.agents.events import new_run_id
from app.agents.graph import resume_after_user_reply, start_chat
from app.db import check_db_connection, get_engine
from app.main import app
from app.routers import forgot_password as fp
from app.security import hash_password, verify_password

client = TestClient(app)
PASSWORD = "Test@12345"
NEW_PASSWORD = "Brand-New-2026"
IVAN = "ivan.it@acme.test"


# ------------------------------------------------------------------ no database needed

@pytest.mark.parametrize("message", [
    "I forgot my password", "forgot password", "Please reset my password", "How do I reset my password?",
    "I can't remember my password", "My password expired", "password reset please",
    "I forgot my Teams password", "reset my VPN password", "how do I change my payroll password?",
    "I forgot my GitHub password",
])
def test_recognises_forgotten_passwords(message):
    assert pw_help.is_reset_request(message)


@pytest.mark.parametrize("message", [
    "VPN error 691 even after I reset my password", "Forgot the Wi-Fi password",
    "Can you reset Ivan's password?", "How many sick days do I get?", "my laptop is slow",
    "I reset my password and now Outlook keeps asking", "reset the password for my colleague",
])
def test_ignores_other_messages(message):
    assert not pw_help.is_reset_request(message)


@pytest.mark.parametrize("message,account", [
    ("I forgot my mail password", "microsoft"), ("forgot my Outlook password", "microsoft"),
    ("I forgot my Teams password", "microsoft"), ("reset my VPN password", "windows"),
    ("I forgot my laptop password", "windows"), ("forgot my GitHub password", "git"),
    ("I can't remember my payroll password", "payroll"), ("forgot my HR portal login password", "hr_portal"),
    ("I forgot my helpdesk password", "helpdesk"),
    ("I forgot my password", None), ("forgot the password for email and payroll", None),
])
def test_knows_which_password(message, account):
    assert pw_help.account_in(message) == account


@pytest.mark.parametrize("message,expected", [
    ("Microsoft 365 (Outlook, Teams)", "microsoft"), ("Git (GitHub)", "git"), ("This HelpDesk", "helpdesk"),
    ("Something else", "other"), ("my outlook one", "microsoft"), ("cancel", "cancel"),
    ("what's the leave policy", None),
])
def test_reads_the_which_password_reply(message, expected):
    assert pw_help.read_account_reply(message) == expected


# ------------------------------------------------------------------ against the database

db = pytest.mark.skipif(not check_db_connection()[0], reason="requires a seeded database")


@pytest.fixture
def people():
    """Makes throwaway people (and removes them, and everything about them, afterwards)."""
    made: list[dict] = []
    with get_engine().connect() as conn:
        started = conn.execute(text("SELECT now()")).scalar_one()

    def make(active: bool = True) -> dict:
        email = f"zz.pwhelp.{uuid.uuid4().hex[:8]}@test.invalid"
        with get_engine().begin() as conn:
            uid = str(conn.execute(
                text("""INSERT INTO users (name, email, password_hash, role, department, is_active)
                        VALUES ('ZZ Password Tester', :e, :p, 'employee', 'Testing', :a) RETURNING id"""),
                {"e": email, "p": hash_password(PASSWORD), "a": active},
            ).scalar_one())
        person = {"id": uid, "email": email, "name": "ZZ Password Tester", "role": "employee", "department": "Testing"}
        made.append(person)
        return person

    yield make
    with get_engine().begin() as conn:
        ids = [p["id"] for p in made]
        emails = [p["email"] for p in made]
        tickets = [str(t) for t in conn.execute(text("SELECT id FROM tickets WHERE user_id = ANY(CAST(:u AS uuid[]))"),
                                                {"u": ids}).scalars()]
        runs = [str(r) for r in conn.execute(text("SELECT id FROM agent_runs WHERE user_id = ANY(CAST(:u AS uuid[]))"),
                                             {"u": ids}).scalars()]
        for tid in tickets:  # the IT person told about each ticket
            conn.execute(text("DELETE FROM notifications WHERE created_at >= :t AND link LIKE :l"),
                         {"t": started, "l": f"%{tid}%"})
        conn.execute(text("DELETE FROM notifications WHERE user_id = ANY(CAST(:u AS uuid[]))"), {"u": ids})
        conn.execute(text("""DELETE FROM audit_log WHERE ts >= :t AND (actor_id = ANY(CAST(:u AS uuid[]))
                             OR target_id = ANY(:targets))"""), {"t": started, "u": ids, "targets": ids + tickets})
        conn.execute(text("DELETE FROM ticket_events WHERE ticket_id = ANY(CAST(:t AS uuid[]))"), {"t": tickets})
        conn.execute(text("DELETE FROM tickets WHERE id = ANY(CAST(:t AS uuid[]))"), {"t": tickets})
        for table in ("checkpoint_writes", "checkpoint_blobs", "checkpoints"):
            conn.execute(text(f"DELETE FROM {table} WHERE thread_id = ANY(:r)"), {"r": runs})
        for table in ("feedback", "bandit_decisions", "agent_events"):
            conn.execute(text(f"DELETE FROM {table} WHERE run_id = ANY(CAST(:r AS uuid[]))"), {"r": runs})
        conn.execute(text("DELETE FROM agent_runs WHERE id = ANY(CAST(:r AS uuid[]))"), {"r": runs})
        conn.execute(text("DELETE FROM conversations WHERE user_id = ANY(CAST(:u AS uuid[]))"), {"u": ids})
        conn.execute(text("DELETE FROM password_help_requests WHERE email LIKE 'zz.pwhelp.%' OR created_at >= :t"),
                     {"t": started})
        conn.execute(text("DELETE FROM login_attempts WHERE email LIKE 'zz.pwhelp.%'"))
        # Too many wrong codes lock sign-in like wrong passwords do; that entry names only the email.
        conn.execute(text("""DELETE FROM audit_log WHERE ts >= :t AND action = 'login_locked'
                             AND detail->>'email' LIKE 'zz.pwhelp.%'"""), {"t": started})
        conn.execute(text("DELETE FROM users WHERE email = ANY(:e)"), {"e": emails})
        # Ivan signing in for a test is not demo activity.
        conn.execute(text("""DELETE FROM audit_log WHERE ts >= :t AND action = 'signed_in'
                             AND actor_id = (SELECT id FROM users WHERE email = :ivan)"""), {"t": started, "ivan": IVAN})


@pytest.fixture
def codes(monkeypatch):
    """Captures each code email instead of sending it."""
    sent: list[SimpleNamespace] = []

    def fake_send(address, name, body):
        code = body.split("is: ", 1)[1].split("\n", 1)[0]
        sent.append(SimpleNamespace(address=address, code=code, body=body))
        return "sent", None

    monkeypatch.setattr(fp, "send_code_email", fake_send)
    return sent


def _tickets(user_id: str) -> list[dict]:
    with get_engine().connect() as conn:
        return [dict(r) for r in conn.execute(
            text("SELECT id, number, category, priority, status, context FROM tickets WHERE user_id = :u ORDER BY created_at"),
            {"u": user_id}).mappings()]


def _password_hash(user_id: str) -> str:
    with get_engine().connect() as conn:
        return conn.execute(text("SELECT password_hash FROM users WHERE id = :u"), {"u": user_id}).scalar_one()


async def _drain(queue: asyncio.Queue) -> list[dict]:
    events = []
    while True:
        item = await asyncio.wait_for(queue.get(), timeout=30)
        if item is None:
            return events
        events.append(item)


async def _start(user: dict, message: str) -> tuple[str, list[dict]]:
    run_id, queue = new_run_id(), asyncio.Queue()
    task = asyncio.create_task(start_chat(user, message, None, run_id, queue))
    events = await _drain(queue)
    await task
    await asyncio.sleep(0.2)  # the IT person's notification is written off the event loop
    return run_id, events


async def _reply(run_id: str, message: str) -> list[dict]:
    queue: asyncio.Queue = asyncio.Queue()
    task = asyncio.create_task(resume_after_user_reply(run_id, message, queue=queue))
    events = await _drain(queue)
    await task
    await asyncio.sleep(0.2)
    return events


def _gate(events: list[dict]) -> dict | None:
    gates = [e for e in events if e["type"] == "confirmation_required"]
    return gates[-1] if gates else None


def _final(events: list[dict]) -> dict | None:
    finals = [e for e in events if e["type"] == "final"]
    return finals[-1] if finals else None


# ------------------------------------------------------------------ the chat: an IT ticket

@db
@pytest.mark.asyncio
async def test_a_named_password_raises_an_it_ticket_straight_away(people):
    person = people()
    before = _password_hash(person["id"])
    _, events = await _start(person, "I forgot my Teams password")

    assert _gate(events) is None, "no questions: it says which password"
    final = _final(events)
    [ticket] = _tickets(person["id"])
    assert final["ticket_number"] == ticket["number"] and ticket["number"] in final["answer"]
    assert "Microsoft 365 (Outlook, Teams)" in final["answer"] and "Never share your password" in final["answer"]
    assert (ticket["category"], ticket["priority"], ticket["status"]) == ("IT", "high", "open")
    context = ticket["context"] if isinstance(ticket["context"], dict) else json.loads(ticket["context"])
    assert context["kind"] == "password_help" and context["account"] == "microsoft"
    assert "confirm it's really them" in context["summary_note"]
    assert _password_hash(person["id"]) == before, "nothing is reset in the chat"
    with get_engine().connect() as conn:
        told = conn.execute(text("SELECT count(*) FROM notifications WHERE link LIKE :l"),
                            {"l": f"%{ticket['id']}%"}).scalar_one()
    assert told >= 1, "the IT person is told"


@db
@pytest.mark.asyncio
async def test_asks_which_password_then_raises_the_ticket(people):
    person = people()
    run_id, events = await _start(person, "I forgot my password")
    gate = _gate(events)
    assert gate["gate"] == pw_help.ACCOUNT_GATE and "Git (GitHub)" in gate["options"]
    assert not _tickets(person["id"])

    final = _final(await _reply(run_id, "Git (GitHub)"))
    [ticket] = _tickets(person["id"])
    assert final["ticket_number"] == ticket["number"] and "Git (GitHub)" in final["answer"]


@db
@pytest.mark.asyncio
async def test_a_second_request_points_to_the_open_ticket(people):
    person = people()
    await _start(person, "I forgot my Outlook password")
    _, events = await _start(person, "forgot my email password again")
    [ticket] = _tickets(person["id"])
    final = _final(events)
    assert "already have ticket" in final["answer"] and ticket["number"] in final["answer"]
    assert not final.get("ticket_number")

    # A different password is a different ticket.
    await _start(person, "I forgot my VPN password")
    assert len(_tickets(person["id"])) == 2


@db
@pytest.mark.asyncio
async def test_the_helpdesk_password_points_to_the_sign_in_page(people):
    person = people()
    _, events = await _start(person, "I forgot my helpdesk password")
    assert "Forgot password?" in _final(events)["answer"]
    assert not _tickets(person["id"])


@db
@pytest.mark.asyncio
async def test_cancel_raises_nothing(people):
    person = people()
    run_id, _ = await _start(person, "please reset my password")
    final = _final(await _reply(run_id, "Cancel"))
    assert final["answer"] == pw_help.CANCELLED_REPLY
    assert not _tickets(person["id"])


@pytest.fixture
def chat_client():
    """A `with TestClient(app)` session for one multi-turn chat. sse_starlette keeps a global
    shutdown event bound to the first event loop it saw, so it is cleared for each session."""
    from sse_starlette.sse import AppStatus

    AppStatus.should_exit_event = None
    with TestClient(app) as tc:
        yield tc
    AppStatus.should_exit_event = None


def _stream(tc: TestClient, message: str, headers: dict, conversation_id: str) -> list[dict]:
    events = []
    with tc.stream("POST", "/api/chat/stream", json={"message": message, "conversation_id": conversation_id},
                   headers=headers) as res:
        for line in res.iter_lines():
            if line.startswith("data:"):
                events.append(json.loads(line[5:].strip()))
    return events


def _login(email: str, password: str = PASSWORD) -> dict:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@db
def test_through_the_chat_endpoint_the_button_answers_and_a_new_question_moves_on(people, chat_client):
    person = people()
    headers = _login(person["email"])
    conv = client.post("/api/conversations", json={}, headers=headers).json()["id"]

    assert _gate(_stream(chat_client, "I forgot my password", headers, conv))["gate"] == pw_help.ACCOUNT_GATE
    final = _final(_stream(chat_client, "Payroll portal", headers, conv))
    assert final["ticket_number"] and "Payroll portal" in final["answer"]

    # Asked again, then a new question instead of an answer: no ticket, the question is answered.
    _stream(chat_client, "I forgot my password", headers, conv)
    events = _stream(chat_client, "How many sick days do I get?", headers, conv)
    assert not [e for e in events if e.get("gate") == pw_help.ACCOUNT_GATE]
    assert len(_tickets(person["id"])) == 1


# ------------------------------------------------------------------ the sign-in page: a code

def _ask_code(email: str):
    return client.post("/api/auth/forgot-password", json={"email": email})


def _reset(email: str, code: str, password: str = NEW_PASSWORD):
    return client.post("/api/auth/forgot-password/reset", json={"email": email, "code": code, "new_password": password})


@db
def test_a_code_to_the_work_email_resets_the_helpdesk_password(people, codes):
    person = people()
    res = _ask_code(person["email"].upper())
    assert res.status_code == 200 and res.json()["message"] == fp.CODE_SENT_REPLY
    [sent] = codes
    assert sent.address == person["email"], "only ever the work email on the account"
    assert len(sent.code) == 6 and sent.code.isdigit()

    wrong = "000000" if sent.code != "000000" else "111111"
    assert _reset(person["email"], wrong).status_code == 400
    assert _reset(person["email"], sent.code, "weak").status_code == 400, "the password rules still apply"
    assert _reset(person["email"], sent.code).status_code == 200
    assert verify_password(NEW_PASSWORD, _password_hash(person["id"]))
    assert client.post("/api/auth/login", json={"email": person["email"], "password": PASSWORD}).status_code == 401
    login = client.post("/api/auth/login", json={"email": person["email"], "password": NEW_PASSWORD})
    assert login.status_code == 200 and login.json()["user"]["must_change_password"] is False

    assert _reset(person["email"], sent.code, "Another-Pass-77").status_code == 400, "a code works once"
    with get_engine().connect() as conn:
        left = conn.execute(text("SELECT count(*) FROM sign_in_codes WHERE user_id = :u AND code_hash IS NOT NULL"),
                            {"u": person["id"]}).scalar_one()
        told = conn.execute(text("SELECT title FROM notifications WHERE user_id = :u"), {"u": person["id"]}).scalars().all()
        actions = conn.execute(text("SELECT action FROM audit_log WHERE actor_id = :u ORDER BY ts"),
                               {"u": person["id"]}).scalars().all()
    assert left == 0, "no usable code is left behind"
    assert "Your HelpDesk password was changed" in told
    assert {"password_reset_code_sent", "password_reset_wrong_code", "password_reset_done"} <= set(actions)


@db
def test_the_reply_never_says_whether_an_account_exists(people, codes):
    person = people(active=False)
    unknown = f"zz.pwhelp.nobody.{uuid.uuid4().hex[:6]}@test.invalid"
    replies = {_ask_code(e).json()["message"] for e in (unknown, person["email"])}
    assert replies == {fp.CODE_SENT_REPLY}
    assert not codes, "no code for an unknown email or a deactivated account"
    assert _reset(unknown, "123456").json()["detail"] == fp.WRONG_CODE
    assert client.post("/api/auth/forgot-password", json={"email": "not an email"}).status_code == 400


@db
def test_a_new_code_replaces_the_old_one(people, codes):
    person = people()
    _ask_code(person["email"])
    _ask_code(person["email"])
    first, second = codes
    if first.code != second.code:
        assert _reset(person["email"], first.code).status_code == 400
    assert _reset(person["email"], second.code).status_code == 200


@db
def test_too_many_wrong_codes_end_the_code(people, codes):
    person = people()
    _ask_code(person["email"])
    [sent] = codes
    wrong = "000000" if sent.code != "000000" else "111111"
    for _ in range(fp.MAX_WRONG_CODES):
        assert _reset(person["email"], wrong).status_code == 400
    assert _reset(person["email"], sent.code).status_code in (400, 429), "the right code no longer works"
    assert verify_password(PASSWORD, _password_hash(person["id"]))


@db
def test_an_expired_code_is_refused(people, codes):
    person = people()
    _ask_code(person["email"])
    with get_engine().begin() as conn:
        conn.execute(text("UPDATE sign_in_codes SET expires_at = :t WHERE user_id = :u"),
                     {"t": datetime.now(timezone.utc) - timedelta(minutes=1), "u": person["id"]})
    assert _reset(person["email"], codes[0].code).status_code == 400


@db
def test_asking_too_often_is_limited_for_any_email(people, codes):
    person = people()
    unknown = f"zz.pwhelp.nobody.{uuid.uuid4().hex[:6]}@test.invalid"
    for email in (person["email"], unknown):
        for _ in range(fp.MAX_CODES_PER_EMAIL):
            assert _ask_code(email).status_code == 200
        assert _ask_code(email).status_code == 429
    assert len(codes) == fp.MAX_CODES_PER_EMAIL


# ------------------------------------------------------------------ "I can't open my email": IT support

@db
def test_cant_open_the_email_raises_an_it_ticket_and_it_issues_a_temporary_password(people, codes):
    person = people()
    unknown = f"zz.pwhelp.nobody.{uuid.uuid4().hex[:6]}@test.invalid"
    for email in (person["email"], unknown):
        res = client.post("/api/auth/forgot-password/it-help", json={"email": email})
        assert res.status_code == 200 and res.json()["message"] == fp.IT_HELP_REPLY
    client.post("/api/auth/forgot-password/it-help", json={"email": person["email"]})
    tickets = _tickets(person["id"])
    assert len(tickets) == 1, "one ticket, even when asked twice"
    ticket = tickets[0]
    context = ticket["context"] if isinstance(ticket["context"], dict) else json.loads(ticket["context"])
    assert (ticket["category"], ticket["priority"], context["kind"]) == ("IT", "high", "helpdesk_password")
    with get_engine().connect() as conn:
        told = conn.execute(text("SELECT title FROM notifications WHERE user_id = :u"), {"u": person["id"]}).scalars().all()
        note = conn.execute(text("SELECT note FROM ticket_events WHERE ticket_id = :t AND type = 'created'"),
                            {"t": ticket["id"]}).scalar_one()
    assert "IT support will help you sign in" in told
    assert "sign-in page" in note

    # Only IT support / admins issue the temporary password, from this kind of ticket.
    url = f"/api/tickets/{ticket['id']}/temporary-password"
    assert client.post(url, headers=_login(person["email"])).status_code == 403
    ivan = _login(IVAN, "Demo@1234")
    res = client.post(url, headers=ivan)
    assert res.status_code == 200, res.text
    temporary = res.json()["temporary_password"]
    assert temporary not in json.dumps(res.json()["ticket"]), "never written on the ticket"
    login = client.post("/api/auth/login", json={"email": person["email"], "password": temporary})
    assert login.status_code == 200 and login.json()["user"]["must_change_password"] is True


@db
@pytest.mark.asyncio
async def test_a_chat_password_ticket_has_no_temporary_password_button(people):
    person = people()
    await _start(person, "I forgot my Teams password")
    [ticket] = _tickets(person["id"])
    res = client.post(f"/api/tickets/{ticket['id']}/temporary-password", headers=_login(IVAN, "Demo@1234"))
    assert res.status_code == 400, "Outlook / Teams are reset in Microsoft's tools, not here"


def test_the_old_password_resets_page_is_gone():
    assert client.get("/api/it/accounts").status_code == 404
