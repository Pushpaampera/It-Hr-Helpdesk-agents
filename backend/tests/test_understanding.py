"""Understanding messy messages, for every role (agents/spelling.py, agents/understand.py,
agents/graph.py): typos and chat short forms are fixed, a message the router can't place is
predicted by meaning (answered, or "Did you mean ...?"), and only things outside the company's IT
and HR help get "I can't answer that here". Runs the real chat (mock mode) as a throwaway employee;
everything made is deleted again."""
import json
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.agents import general_chat, spelling
from app.db import check_db_connection, get_engine
from app.main import app
from app.security import hash_password

pytestmark = pytest.mark.skipif(not check_db_connection()[0], reason="requires a seeded database")
client = TestClient(app)


# ---------- spelling ----------

@pytest.mark.parametrize("typed,meant", [
    ("my wify not wrking", "my wifi not working"),
    ("vnp eror 691", "vpn error 691"),
    ("wat is wfh policy", "what is work from home policy"),
    ("my acount is lockd", "my account is locked"),
    ("can u help with my tickts akso", "can you help with my tickets also"),
    ("wen is salry date", "when is salary date"),
    ("mail box full", "mailbox full"),
    ("matternity leave how many days", "maternity leave how many days"),
    ("lapi is very slow", "laptop is very slow"),
])
def test_typos_and_short_forms_are_understood(typed, meant):
    assert spelling.correct(typed) == meant


@pytest.mark.parametrize("message", [
    "I am tired today", "I need to lease a car", "My manager wanted the report", "The printer is jammed",
    "Please check my payslip for March", "VPN error 691",
])
def test_real_words_are_never_changed(message):
    assert spelling.correct(message) == message


# ---------- the whole chat ----------

@pytest.fixture(scope="module")
def employee():
    email = f"zz.understand.{uuid.uuid4().hex[:8]}@test.invalid"
    with get_engine().begin() as conn:
        uid = str(conn.execute(
            text("""INSERT INTO users (name, email, password_hash, role, department)
                    VALUES ('ZZ Understand Tester', :e, :p, 'employee', 'Testing') RETURNING id"""),
            {"e": email, "p": hash_password("Test@12345")},
        ).scalar_one())
    token = client.post("/api/auth/login", json={"email": email, "password": "Test@12345"}).json()["access_token"]
    yield uid, {"Authorization": f"Bearer {token}"}
    with get_engine().begin() as conn:
        runs = [str(r) for r in conn.execute(text("SELECT id FROM agent_runs WHERE user_id = :u"), {"u": uid}).scalars()]
        for table in ("checkpoint_writes", "checkpoint_blobs", "checkpoints"):
            conn.execute(text(f"DELETE FROM {table} WHERE thread_id = ANY(:r)"), {"r": runs})
        for table in ("feedback", "bandit_decisions", "agent_events"):
            conn.execute(text(f"DELETE FROM {table} WHERE run_id = ANY(CAST(:r AS uuid[]))"), {"r": runs})
        conn.execute(text("DELETE FROM agent_runs WHERE user_id = :u"), {"u": uid})
        conn.execute(text("DELETE FROM conversations WHERE user_id = :u"), {"u": uid})
        conn.execute(text("DELETE FROM audit_log WHERE actor_id = :u OR ip = 'testclient'"), {"u": uid})
        conn.execute(text("DELETE FROM users WHERE id = :u"), {"u": uid})


def _final(headers: dict, message: str) -> dict:
    from sse_starlette.sse import AppStatus

    AppStatus.should_exit_event = None
    conv = client.post("/api/conversations", headers=headers, json={}).json()["id"]
    with client.stream("POST", "/api/chat/stream", headers=headers,
                       json={"message": message, "conversation_id": conv}) as res:
        body = "".join(res.iter_text())
    events = [json.loads(ln[5:]) for ln in body.replace("\r\n", "\n").split("\n") if ln.startswith("data:")]
    return next(e for e in reversed(events) if e["type"] in ("final", "confirmation_required"))


@pytest.mark.parametrize("message,route", [
    ("my acount is lockd", "IT"),            # spelling + the router
    ("mail box full", "IT"),                 # spelling + the router
    ("second screen not showing dock", "IT"),
    ("vnp eror 691", "IT"),
    ("wat is wfh policy", "HR"),
    ("wen is salry date", "HR"),
])
def test_messy_company_questions_get_answered(employee, message, route):
    final = _final(employee[1], message)
    text_ = final.get("answer") or final.get("prompt") or ""
    assert general_chat.GENERAL_FALLBACK not in text_, message
    assert final.get("route") in (route, None) and (final.get("sources") or final["type"] == "confirmation_required"), final


def test_a_message_only_loosely_like_a_guide_gets_did_you_mean(employee):
    final = _final(employee[1], "my phone not getting company mails")
    assert final.get("suggestions") and general_chat.GENERAL_FALLBACK not in final["answer"]
    assert "not completely sure" in final["answer"]


@pytest.mark.parametrize("message", ["what is the capital of france", "tell me a joke about cats", "the ac in office too cold"])
def test_only_things_outside_the_company_are_declined(employee, message):
    final = _final(employee[1], message)
    assert general_chat.GENERAL_FALLBACK in final["answer"]


def test_asking_about_my_tickets_says_where_they_are(employee):
    final = _final(employee[1], "can u help with my tickts akso")
    assert "Tickets" in final["answer"] and general_chat.GENERAL_FALLBACK not in final["answer"]


def test_with_a_real_ai_model_non_company_questions_are_still_declined(employee, monkeypatch):
    """Even with mock mode off, a question outside the company never reaches an AI model for an
    answer: it gets the same polite reply."""
    import app.agents.supervisor as sup
    from app.agents import llm
    from app.config import get_settings

    async def router(system, user, model, mock_text):  # the router model: "not IT or HR"
        return llm.LLMResult(text='{"route": "OTHER", "confidence": 0.9, "needs_action": false, "vague": false, '
                                  '"intent": "general knowledge"}', tokens_in=1, tokens_out=1, latency_ms=1, model="test")

    async def no_answers(*args, **kwargs):
        raise AssertionError("no AI answer may be asked for a non-company question")

    settings = get_settings()
    monkeypatch.setattr(settings, "LLM_MOCK_MODE", False)
    monkeypatch.setattr(settings, "GROQ_API_KEY", settings.GROQ_API_KEY or "test-key")
    monkeypatch.setattr(sup, "call_groq_json", router)
    monkeypatch.setattr(llm, "call_gemini_with_groq_fallback", no_answers)
    final = _final(employee[1], "who won the football world cup in 2018")
    assert general_chat.GENERAL_FALLBACK in final["answer"]



# ---------- talking like a person, without outside answers ----------

@pytest.mark.parametrize("message,kind", [
    ("helo", "greeting"), ("gud morning", "greeting"), ("ok", "acknowledge"), ("okay thanks", "thanks"),
    ("tq", "thanks"), ("great job", "compliment"), ("you are very helpful", "compliment"), ("lol", "laughter"),
    ("sorry", "apology"), ("are you there?", "presence"), ("I need help", "need_help"), ("I had a bad day", "feelings"),
    ("who made you", "creator"), ("yes", "yes"), ("no", "no"),
])
def test_everyday_conversation_gets_a_natural_reply(message, kind):
    assert general_chat.small_talk_kind(spelling.correct(message)) == kind
    reply = general_chat.small_talk_reply(kind, "Priya")
    assert reply and general_chat.GENERAL_FALLBACK not in reply


@pytest.mark.parametrize("message", [
    "I'm frustrated my vpn keeps failing", "thanks but my vpn still doesnt work", "hello, my vpn is not working",
])
def test_a_real_problem_inside_small_talk_is_still_a_problem(message):
    assert general_chat.small_talk_kind(spelling.correct(message)) is None


def test_a_greeting_with_an_outside_question_greets_back_but_gives_no_answer(employee):
    final = _final(employee[1], "hi, what's the capital of france?")
    assert final["answer"].startswith("Hi ") and general_chat.GENERAL_FALLBACK in final["answer"]
    assert "Paris" not in final["answer"]


@pytest.mark.parametrize("message", ["i feel like giving up", "I can't go on anymore", "I feel so hopeless"])
def test_softer_crisis_wording_gets_the_urgent_private_reply(message):
    from app.agents import hr_confidential
    match = hr_confidential.detect(message)
    assert match and match.crisis


@pytest.mark.parametrize("message", ["giving up on this printer", "I can't go on the VPN", "no point restarting it"])
def test_everyday_giving_up_is_not_a_crisis(message):
    from app.agents import hr_confidential
    match = hr_confidential.detect(message)
    assert not (match and match.crisis)


# ---------- asking for access, in everyday wording (2026-11-30) ----------
# "I need write access to Jira for my project" was answered from IT guides instead of becoming an
# access request: only "need access" with nothing in between was recognised.

@pytest.mark.parametrize("message,system,level", [
    ("I need write access to Jira for my project", "Jira", "write"),
    ("I need access to Jira", "Jira", "read"),
    ("Can I get admin access to AWS?", "AWS", "admin"),
    ("I would like access to Zendesk", "Zendesk", "read"),
    ("I'd like read access to Power BI", "Power BI", "read"),
])
def test_asking_for_access_becomes_an_access_request(message, system, level):
    from app.agents.action import _mock_tool_call
    from app.agents.supervisor import _mock_route
    assert _mock_route(message)["needs_action"] is True
    call = _mock_tool_call(message)
    assert call["name"] == "request_access"
    assert (call["arguments"]["system"], call["arguments"]["access_level"]) == (system, level)


@pytest.mark.parametrize("message", [
    "How do I get access to Jira?",
    "What access does a new starter get?",
    "My laptop won't connect to the VPN, error 619",
])
def test_questions_about_access_stay_questions(message):
    from app.agents.supervisor import _mock_route
    assert _mock_route(message)["needs_action"] is False
