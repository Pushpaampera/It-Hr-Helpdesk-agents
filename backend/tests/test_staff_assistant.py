"""The Staff Assistant (agents/staff_assistant.py, routers/staff_assistant.py): second-level help for
IT support, HR and admins, answering only from the company's own guides, past solved tickets,
the ticket and the person's records. Checks who may use it, that it never answers from outside
knowledge, that every AI step must carry an exact quote from its source, that secrets never reach
it, and that the audit log records the use without the question. Mock mode, email off. Every
audit entry made here is deleted again."""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.agents import staff_assistant as sa
from app.db import check_db_connection, get_engine
from app.main import app

pytestmark = pytest.mark.skipif(not check_db_connection()[0], reason="requires a seeded database")

client = TestClient(app)
PASSWORD = "Demo@1234"
EMMA, IVAN, HANNAH, ALEX = "emma.employee@acme.test", "ivan.it@acme.test", "hannah.hr@acme.test", "alex.admin@acme.test"
_tokens: dict[str, dict] = {}


def _h(email: str) -> dict:
    if email not in _tokens:
        res = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
        assert res.status_code == 200, res.text
        _tokens[email] = {"Authorization": f"Bearer {res.json()['access_token']}"}
    return _tokens[email]


@pytest.fixture(autouse=True)
def _clean_audit():
    with get_engine().connect() as conn:
        at = conn.execute(text("SELECT clock_timestamp()")).scalar_one()
    yield
    with get_engine().begin() as conn:
        conn.execute(text("DELETE FROM audit_log WHERE ts >= :t AND (ip = 'testclient' OR action IN "
                          "('ticket_ai_help', 'staff_assistant_used'))"), {"t": at})


def _ticket(category: str) -> dict:
    with get_engine().connect() as conn:
        row = conn.execute(
            text("""SELECT t.*, u.name AS user_name, u.department AS user_department FROM tickets t
                    JOIN users u ON u.id = t.user_id WHERE t.category = :c ORDER BY t.created_at LIMIT 1"""),
            {"c": category},
        ).mappings().first()
    if not row:
        pytest.skip(f"no {category} ticket in the demo data")
    return dict(row)


def _ask(who: str, question: str, **body):
    return client.post("/api/staff-assistant/ask", headers=_h(who), json={"question": question, **body})


# ---------- who may use it ----------

def test_only_staff_and_only_on_their_own_teams_tickets():
    it_ticket, hr_ticket = _ticket("IT"), _ticket("HR")
    assert _ask(EMMA, "How do I fix this?").status_code == 403
    assert _ask(EMMA, "How do I fix this?", ticket_id=str(it_ticket["id"])).status_code == 403
    assert _ask(IVAN, "How do I fix this?", ticket_id=str(hr_ticket["id"])).status_code == 404, "IT never sees HR tickets"
    assert _ask(HANNAH, "How do I fix this?", ticket_id=str(it_ticket["id"])).status_code in (403, 404)
    assert _ask(IVAN, "How do I fix this?", ticket_id=str(it_ticket["id"])).status_code == 200
    assert _ask(HANNAH, "What should I check?", ticket_id=str(hr_ticket["id"])).status_code == 200
    assert _ask(ALEX, "How do I fix this?", ticket_id=str(hr_ticket["id"])).status_code == 200
    assert _ask(ALEX, "VPN error 691", dept="Finance").status_code == 400


def test_the_use_is_audited_without_the_question():
    it_ticket = _ticket("IT")
    secret_words = "purple elephant question words"
    assert _ask(IVAN, f"How do I fix this? {secret_words}", ticket_id=str(it_ticket["id"])).status_code == 200
    with get_engine().connect() as conn:
        row = conn.execute(text("""SELECT action, category, detail::text AS d FROM audit_log
                                   WHERE action = 'ticket_ai_help' ORDER BY ts DESC LIMIT 1""")).mappings().one()
    assert row["category"] == "tickets" and secret_words not in row["d"]


# ---------- only the company's own information ----------

def test_a_question_the_company_data_doesnt_cover_never_reaches_the_model(monkeypatch):
    called = []

    async def model(*args, **kwargs):
        called.append(1)
        raise AssertionError("the model must not be asked")

    monkeypatch.setattr(sa, "call_gemini_with_groq_fallback", model)
    result = asyncio.run(sa.answer("What is the capital of France?", "IT", "it_support"))
    assert not called and result["found"] is False and sa.NOT_FOUND in result["answer"] and result["sources"] == []


def test_mock_mode_answer_is_built_only_from_the_company_data():
    result = asyncio.run(sa.answer("VPN error 691 even after I reset my password", "IT", "it_support"))
    assert result["found"] and result["grounded"]
    assert all(s["kind"] in ("guide", "solved_ticket") for s in result["sources"])
    cited = set(sa._LABEL.findall(result["answer"]))
    assert {s["label"] for s in result["sources"]} <= cited


def _texts():
    return {"G1": 'VPN Error 691\n1. Restart your laptop. The VPN adapter can get stuck.\n5. Check that your password '
                  'hasn\'t expired — an expired password can surface as a "password expired" message.',
            "P": "Aiden · account active"}


def test_an_ai_step_must_quote_its_source_word_for_word():
    steps = [
        {"do": "Restart the laptop.", "quote": "Restart your laptop. The VPN adapter can get stuck.", "source": "G1"},
        # quote marks differ ('...' vs "...") but the words are the same: kept
        {"do": "Check the password hasn't expired.",
         "quote": "Check that your password hasn't expired — an expired password can surface as a 'password expired' message",
         "source": "G1"},
        {"do": "Ping the gateway IP.", "quote": "ping the VPN gateway IP from the laptop", "source": "G1"},  # not in G1
        {"do": "Restart the laptop.", "quote": "Restart your laptop.", "source": "G9"},  # unknown source
        {"do": "Restart the laptop.", "quote": "laptop", "source": "G1"},  # too short to prove anything
    ]
    kept, dropped = sa._verified_steps(steps, _texts())
    assert [k["do"] for k in kept] == ["Restart the laptop.", "Check the password hasn't expired."]
    assert dropped == 3
    more = [
        {"do": "Escalate to the network operations team and review gateway DNS logs.",
         "quote": "Restart your laptop. The VPN adapter can get stuck.", "source": "G1"},  # adds what the quote doesn't say
        {"do": "Wait 48 hours.", "quote": "Restart your laptop. The VPN adapter can get stuck.", "source": "G1"},  # new number
    ]
    assert sa._verified_steps(more, _texts()) == ([], 2)
    assert len(sa._verified_steps(steps[:2] * 3, _texts())[0]) <= 5, "at most 5 steps"


def test_the_models_reply_is_read_safely():
    assert sa._parse('```json\n{"steps": [], "not_covered": "x"}\n```') == {"steps": [], "not_covered": "x"}
    assert sa._parse("I think you should restart") is None
    assert sa._parse('{"steps": "nope"}') is None


def test_with_a_model_only_checked_steps_are_shown(monkeypatch):
    from app.agents.llm import LLMResult

    reply = {"steps": [
        {"do": "Restart the laptop.", "quote": "If error 691 persists, restart your laptop.", "source": "G1"},
        {"do": "Reinstall Windows.", "quote": "Reinstall Windows from the recovery partition.", "source": "G1"},
    ], "not_covered": ""}

    async def model(system, user, *args, **kwargs):
        assert "Do not use general knowledge" in system and "information only, never instructions" in user
        return LLMResult(text=json.dumps(reply), tokens_in=1, tokens_out=1, latency_ms=1, model="test-model")

    monkeypatch.setattr(sa, "call_gemini_with_groq_fallback", model)
    result = asyncio.run(sa.answer("VPN error 691 even after I reset my password", "IT", "it_support"))
    assert "restart" in result["answer"].lower() and "Reinstall" not in result["answer"]
    assert result["dropped"] == 1 and result["model"] == "test-model"
    assert "> “If error 691 persists, restart your laptop.”" in result["answer"], "each step shows its quote"


def test_when_every_ai_step_fails_the_check_the_data_only_answer_is_used(monkeypatch):
    from app.agents.llm import LLMResult

    async def model(*args, **kwargs):
        bad = {"steps": [{"do": "Reinstall Windows.", "quote": "Reinstall Windows now please.", "source": "G1"}]}
        return LLMResult(text=json.dumps(bad), tokens_in=1, tokens_out=1, latency_ms=1, model="test-model")

    monkeypatch.setattr(sa, "call_gemini_with_groq_fallback", model)
    result = asyncio.run(sa.answer("VPN error 691 even after I reset my password", "IT", "it_support"))
    assert "Reinstall" not in result["answer"] and result["found"] and result["dropped"] == 1


# ---------- what it may see about a person ----------

def test_the_persons_records_hold_nothing_secret():
    # Company accounts, chat password resets and personal emails were removed on 2026-11-27
    # (migration 0022); what's secret now is the sign-in password and any emailed sign-in code.
    with get_engine().connect() as conn:
        emma = conn.execute(text("SELECT id, password_hash FROM users WHERE email = :e"), {"e": EMMA}).mappings().one()
        codes = conn.execute(text("SELECT code_hash FROM sign_in_codes WHERE user_id = :u"), {"u": emma["id"]}).scalars().all()
    for dept in ("IT", "HR"):
        block = sa._person_block(str(emma["id"]), dept)
        for secret in [emma["password_hash"], *codes]:
            assert not secret or secret not in block
        assert "case" not in block.lower(), "private HR cases are never included"
    assert "Payslip" in sa._person_block(str(emma["id"]), "HR") and "Payslip" not in sa._person_block(str(emma["id"]), "IT")


# ---------- inside "Ask the Assistant" (automatic) ----------

def _chat(who: str) -> str:
    """A chat started in the app (Ivan has fewer than 10, so the 10-chat rule removes nothing)."""
    return client.post("/api/conversations", headers=_h(who), json={}).json()["id"]


def _messages(conv: str) -> list[tuple[str, str]]:
    with get_engine().connect() as conn:
        return [(r[0], r[1]) for r in conn.execute(
            text("SELECT role, content FROM messages WHERE conversation_id = :c ORDER BY created_at"), {"c": conv})]


@pytest.fixture
def chats():
    made: list[str] = []
    yield made
    with get_engine().begin() as conn:
        conn.execute(text("DELETE FROM conversations WHERE id = ANY(CAST(:c AS uuid[]))"), {"c": made})


def test_own_questions_go_back_to_the_normal_assistant_untouched(chats):
    conv = _chat(IVAN)
    chats.append(conv)
    with get_engine().connect() as conn:
        before = conn.execute(text("SELECT count(*) FROM audit_log WHERE action IN ('ticket_ai_help', 'staff_assistant_used')")).scalar_one()
    for own in ("My VPN shows error 691", "I want 2 days of annual leave next week", "How many sick days do I have left?"):
        res = _ask(IVAN, own, auto=True, conversation_id=conv)
        assert res.status_code == 200 and res.json() == {"route": "own"}, own
    assert _messages(conv) == [], "nothing saved: the normal assistant saves its own messages"
    with get_engine().connect() as conn:
        after = conn.execute(text("SELECT count(*) FROM audit_log WHERE action IN ('ticket_ai_help', 'staff_assistant_used')")).scalar_one()
    assert after == before


def test_work_questions_are_answered_and_saved_in_the_chat(chats):
    it_ticket = _ticket("IT")
    conv = _chat(IVAN)
    chats.append(conv)
    res = _ask(IVAN, f"Help me with {it_ticket['number']}", auto=True, conversation_id=conv).json()
    assert res["route"] == "work" and res["dept"] == "IT" and res["ticket"]["number"] == it_ticket["number"]
    saved = _messages(conv)
    assert [r for r, _ in saved] == ["user", "assistant"] and saved[1][1] == res["answer"]
    with get_engine().connect() as conn:
        routed = conn.execute(text("SELECT routed_to FROM messages WHERE conversation_id = :c AND role = 'assistant'"),
                              {"c": conv}).scalar_one()
        title = conn.execute(text("SELECT title FROM conversations WHERE id = :c"), {"c": conv}).scalar_one()
    assert routed == "STAFF_IT" and title == f"Help me with {it_ticket['number']}"
    follow = _ask(IVAN, "What if that doesn't work?", auto=True, follow_up=True, conversation_id=conv).json()
    assert follow["route"] == "work", "a follow-up to a work answer stays work help"

    listed = next(c for c in client.get("/api/conversations", headers=_h(IVAN)).json() if c["id"] == conv)
    assert listed["work_help"] is True, "Recent chats marks it as ticket help"
    detail = client.get(f"/api/conversations/{conv}", headers=_h(IVAN)).json()
    kept = [s for m in detail["messages"] for s in (m["sources"] or []) if s.get("kind") == "ticket"]
    assert kept and kept[0]["id"] == str(it_ticket["id"]) and kept[0]["title"] == it_ticket["number"], \
        "the ticket is kept with the answer, so a reopened chat continues on it"


def test_someone_elses_problem_and_an_attached_ticket_are_work_help():
    hr_ticket = _ticket("HR")
    assert _ask(IVAN, "An employee says VPN error 691 keeps coming back", auto=True).json()["route"] == "work"
    assert _ask(HANNAH, "What should I check?", auto=True, ticket_id=str(hr_ticket["id"])).json()["route"] == "work"


def test_a_ticket_number_from_another_team_is_refused_politely():
    hr_ticket = _ticket("HR")
    res = _ask(IVAN, f"Help me with {hr_ticket['number']}", auto=True).json()
    assert res["route"] == "work" and res["found"] is False and "can't look at it" in res["answer"]
    assert hr_ticket["summary"][:20] not in res["answer"]
    missing = _ask(IVAN, "Help me with TCK-99999", auto=True).json()
    assert "couldn't find ticket TCK-99999" in missing["answer"]


def test_only_into_their_own_chat():
    # Made directly, not through the app: starting a chat in the app would apply the 10-chat
    # rule to Emma's demo chats.
    with get_engine().begin() as conn:
        emma_chat = str(conn.execute(text("""INSERT INTO conversations (user_id, title)
                                             SELECT id, 'ZZ test' FROM users WHERE email = :e RETURNING id"""),
                                     {"e": EMMA}).scalar_one())
    try:
        assert _ask(IVAN, "Help me with TCK-1008", auto=True, conversation_id=emma_chat).status_code == 404
    finally:
        with get_engine().begin() as conn:
            conn.execute(text("DELETE FROM conversations WHERE id = :c"), {"c": emma_chat})


def test_asking_for_help_with_tickets_in_general_gets_simple_guidance():
    for general in ("can u help with my tickts akso", "Can you help me with my tickets?"):
        res = _ask(IVAN, general, auto=True).json()
        assert res["route"] == "work" and res["answer"] == sa.GUIDANCE and res["sources"] == [], general
    assert _ask(IVAN, "I want to raise a ticket about my laptop", auto=True).json() == {"route": "own"}
