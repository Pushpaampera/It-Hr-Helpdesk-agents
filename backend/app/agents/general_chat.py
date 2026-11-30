"""Replies for messages that aren't an IT or HR request (the Supervisor's OTHER route).

Two kinds:
  1. Small talk — greetings, "how can you help?", "who are you?", thanks, goodbyes. These get a
     warm, useful, deterministic reply (no LLM call needed, works in LLM_MOCK_MODE). Checked
     *before* routing so "hi, how can you help me" never reaches a fallback template.
  2. Anything else that matched nothing in the company's guides, even by meaning
     (agents/understand.py): it's outside the company's IT and HR help, so it is declined
     politely with GENERAL_FALLBACK, with or without an AI model (operator, 2026-11-27). The
     assistant never answers general-knowledge questions.

The old behaviour echoed the message back with "I'm not totally sure how to help with …", which
read as broken for perfectly ordinary messages."""
import re




_END = r"[\s,!.?'😊🙂😀😄😂👍🙏]*$"
_HELLO = (r"(?:hi+|hello+|helo|hlo|hlw|hey+|heya|hai|hy|hiya|howdy|yo|namaste|greetings|"
          r"good (?:morning|afternoon|evening|day)|gud (?:morning|mrng|evening)|gm|morning|evening)")

SMALL_TALK_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("capabilities", re.compile(
        r"\b(how (can|could|do|will) (you|u) help|what (can|could|do) (you|u) (do|help)|what (can|should) i ask|"
        r"what are (you|u) (for|able to do)|what do (you|u) do|help me( out)?$|^help$|what is this (app|tool|place)|"
        r"how does this work)\b",
        re.IGNORECASE,
    )),
    ("creator", re.compile(
        r"\b(who (made|built|created|developed|designed) (you|u)|who owns (you|u)|are (you|u) (chatgpt|gpt|google|gemini|siri|alexa))\b",
        re.IGNORECASE,
    )),
    ("identity", re.compile(
        r"\b(who are (you|u)|what('?s| is) (your|ur) name|your name|what are (you|u)|are (you|u) (a )?(bot|robot|human|real|ai))\b",
        re.IGNORECASE,
    )),
    # "can you help with my tickets?" (employees; staff get work help first): where tickets live.
    ("tickets", re.compile(
        r"\b(?:my|the|about|with|see|check|where are|status of)\s+(?:open\s+)?tickets?\b(?!\s+(?:about|for|on)\b)",
        re.IGNORECASE,
    )),
    # Only a whole message of thanks ("ok thanks", "thank you so much"): "thanks, but my VPN still
    # fails" is a real problem and goes on to IT.
    ("thanks", re.compile(
        r"^\s*(?:(?:ok|okay|great|cool|nice|perfect)[, ]+)?(?:thanks?|thank (?:you|u)|thanku|thx|thnx|tq|tqsm|ty|cheers|"
        r"much appreciated|appreciate it)(?: (?:so|very) much| a lot| again| for (?:the|your) help| buddy| bot)?" + _END,
        re.IGNORECASE,
    )),
    ("goodbye", re.compile(r"^\s*(bye|goodbye|see (you|ya)|good ?night|gn|that'?s all|nothing else|take care)\b", re.IGNORECASE)),
    ("how_are_you", re.compile(r"\b(how are (you|u)|how r (you|u)|how'?s it going|how are things|what'?s up|wassup|how do you do)\b", re.IGNORECASE)),
    ("greeting", re.compile(rf"^\s*{_HELLO}(?: there| team| bot| assistant)?{_END}", re.IGNORECASE)),
    ("presence", re.compile(r"^\s*(are (you|u) (there|here|awake|online|working)|(you|u) there|anyone (there|here)|hello\?+)" + _END, re.IGNORECASE)),
    ("need_help", re.compile(
        r"^\s*(i need (some )?(help|assistance|support)|help( me)? please|please help( me)?|can (you|u) help|"
        r"i have a (problem|question|doubt|query|issue)|i('ve| have) got a (problem|question))" + _END,
        re.IGNORECASE,
    )),
    ("compliment", re.compile(
        r"^\s*(great job|good job|well done|nice work|good work|(you('re| are)|u r|ur) (so |very |really )?"
        r"(great|awesome|amazing|helpful|smart|the best|good|brilliant|cool)|good bot|love (it|this|you)|awesome|amazing|brilliant)" + _END,
        re.IGNORECASE,
    )),
    ("laughter", re.compile(r"^\s*(lol+|lmao|rofl|ha(ha)+|he(he)+|😂+|🤣+)" + _END, re.IGNORECASE)),
    ("apology", re.compile(r"^\s*(sorry|so sorry|my bad|oops|apologies|sorry for (that|the trouble|bothering you))" + _END, re.IGNORECASE)),
    ("feelings", re.compile(
        r"\b(?:i'?m|i am|im|feeling|i feel|i'?ve been|i have been)\s+(?:so |very |really |a bit |quite |kind of )?"
        r"(bored|tired|sad|down|low|upset|frustrated|annoyed|angry|lonely|worried|nervous|overwhelmed|exhausted|not ok|not okay)\b"
        r"|\b(?:bad|tough|rough|long|hard) day\b",
        re.IGNORECASE,
    )),
    ("yes", re.compile(r"^\s*(yes|yeah|yep|yup|ya|yea|sure)" + _END, re.IGNORECASE)),
    ("no", re.compile(r"^\s*(no|nope|nah|not now|no thanks|no thank you)" + _END, re.IGNORECASE)),
    ("acknowledge", re.compile(
        r"^\s*(ok+|okay|okie|k+|cool|nice|great|good|fine|alright|all right|got it|noted|perfect|understood|i see|"
        r"hm+|oh+|ah+|wow|interesting)" + _END,
        re.IGNORECASE,
    )),
]

# Starts with a greeting ("hi, what's the capital of France?"): the reply greets back first.
GREETING_START = re.compile(rf"^\s*{_HELLO}\b", re.IGNORECASE)


def small_talk_kind(message: str) -> str | None:
    """Returns the small-talk category, or None if this is a real question. Only short messages
    count, so "hi, my VPN won't connect" still goes to IT."""
    if len(message.split()) > 10:
        return None
    for kind, pattern in SMALL_TALK_PATTERNS:
        if pattern.search(message):
            if kind == "feelings" and _names_a_topic(message):
                continue  # "I'm frustrated, my VPN keeps failing" is a VPN problem first
            return kind
    return None


def _names_a_topic(message: str) -> bool:
    from app.agents.supervisor import HR_KEYWORDS, IT_KEYWORDS

    low = message.lower()
    return any(k in low for k in IT_KEYWORDS | HR_KEYWORDS)


CAPABILITIES = (
    "Here's what I can do for you:\n\n"
    "- **Fix IT problems**: VPN and Wi-Fi, passwords and MFA, email, printers, laptops and software.\n"
    "- **Answer HR questions**: leave policies, your own leave balance, payroll, benefits and onboarding.\n"
    "- **Do things for you**: apply for leave, or request access to a system (your manager or an admin approves it).\n"
    "- **Get a person involved**: if I can't solve it, I'll offer to open a ticket for the IT or HR team.\n\n"
    "Just tell me what you need in your own words."
)


def small_talk_reply(kind: str, first_name: str) -> str:
    hi = f"Hi {first_name}!" if first_name else "Hi!"
    replies = {
        "capabilities": f"{hi} I'm the Ampera HelpDesk assistant. {CAPABILITIES}",
        "identity": (
            f"{hi} I'm the Ampera HelpDesk assistant, a small team of AI agents working together: "
            "The Front Desk Agent reads your question and passes it to the right specialist, the IT Support Agent handles IT, the HR Support Agent "
            "handles HR, and the Task Action Agent carries out requests like leave or system access. Every answer "
            f"comes from Ampera's own guides and policies.\n\n{CAPABILITIES}"
        ),
        "tickets": (
            f"{hi} Your tickets are on the **Tickets** page: you can see each one's status, who is "
            "working on it, reply to the team and add files there. If something is still wrong right now, "
            "tell me what's happening in your own words and I'll try to fix it straight away."
        ),
        "thanks": f"You're welcome{', ' + first_name if first_name else ''}! If anything else comes up, just ask.",
        "creator": (
            f"{hi} I was built by Ampera for its own helpdesk. I'm not a general search engine: I answer "
            "from Ampera's IT and HR guides and can do things like apply for leave or request access.\n\n"
            f"{CAPABILITIES}"
        ),
        "presence": f"Yes, I'm here{', ' + first_name if first_name else ''}! What can I help you with?",
        "need_help": (
            f"Of course{', ' + first_name if first_name else ''}, I'm here to help. What's going on? Tell me in "
            "your own words, like \"my Wi-Fi keeps dropping\" or \"I need 2 days of leave next week\"."
        ),
        "compliment": f"Thank you{', ' + first_name if first_name else ''}, that's kind of you! Is there anything else I can help with?",
        "laughter": "😄 Glad that made you smile! Anything else I can help you with?",
        "apology": "No need to apologise! What can I help you with?",
        "feelings": (
            f"I'm sorry you're feeling that way{', ' + first_name if first_name else ''}. If something at work is "
            "behind it, like a tech problem that keeps getting in the way or a question about leave, tell me and I'll "
            "do my best to help. If you'd like to talk to someone, the **Talk to HR** page is private: only the HR "
            "team can read it."
        ),
        "yes": "Sure! What would you like help with?",
        "no": f"No problem{', ' + first_name if first_name else ''}. I'm here whenever you need anything.",
        "acknowledge": "Got it! Is there anything else I can help you with?",
        "goodbye": f"Bye{', ' + first_name if first_name else ''}! I'm here whenever you need help with IT or HR.",
        "how_are_you": (
            f"I'm doing well, thanks for asking{', ' + first_name if first_name else ''}! "
            "What can I help you with today? It could be an IT problem, an HR question, or a request like booking leave."
        ),
        "greeting": (
            f"{hi} How can I help you today? You can ask about an IT problem (like a VPN error or a "
            "forgotten password), an HR question (like your leave balance or the parental leave policy), "
            "or ask me to do something for you, like applying for leave."
        ),
    }
    return replies[kind]


# Only reached when the message matched nothing in the guides, even by meaning
# (agents/understand.py): it really is outside the company's IT and HR help, so no answer is
# given (in any mode), but the reply stays friendly and says what it CAN help with.
GENERAL_FALLBACK = (
    "That's outside what I can answer here: I only answer from Ampera's own IT and HR help, so I can't "
    "look up general topics. I'm happy to help with things like Wi-Fi, VPN, passwords, email, laptops, "
    "leave, pay and company policies. If your question is about one of those, try saying it another way, "
    "even in simple words."
)


def out_of_scope_reply(message: str, first_name: str) -> str:
    """The polite decline, greeting back first when the message started with a greeting
    ("hi, what's the capital of France?" -> "Hi Priya! That's outside what I can answer here…")."""
    if GREETING_START.search(message):
        hi = f"Hi {first_name}!" if first_name else "Hi!"
        return f"{hi} {GENERAL_FALLBACK}"
    return GENERAL_FALLBACK


__all__ = ["small_talk_kind", "small_talk_reply", "out_of_scope_reply", "GENERAL_FALLBACK"]
