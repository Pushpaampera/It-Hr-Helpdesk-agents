"""The Task Action Agent's password help in the chat: "I forgot my Outlook password" -> an IT support ticket.

Passwords for things outside this HelpDesk (Microsoft 365 / Outlook / Teams, Windows / VPN, Git,
payroll, HR portal, anything else) live in those systems, so the assistant never resets them
itself. It raises a high-priority IT ticket, and IT support checks it's really the person and
resets it in that system's own tools. One chat turn, plus one question when the message doesn't
say which password:

  1. "I forgot my password" -> the Front Desk Agent sends it straight to the Task Action Agent (IT, an action), for every role.
  2. Which password?        -> read from the message; if it doesn't say, the Task Action Agent asks (buttons).
  3. Ticket                 -> raised straight away; if one for the same password is still open,
                               the Task Action Agent points to it instead of raising a second one.

The HelpDesk's own password is different: someone who forgot it can't sign in to ask, so it's
reset from "Forgot password?" on the sign-in page (app/routers/forgot_password.py). Asked here,
The Task Action Agent points there.

Recognising a request is a plain word check (no LLM), so it behaves the same in LLM_MOCK_MODE
and never depends on a model guessing "needs_action" right.
"""
import re

from sqlalchemy import text

from app.db import get_engine

# The gate name on the "which password?" question (the chat shows the options as buttons).
ACCOUNT_GATE = "password_help_account"
# The step written on the Task Action Agent's agent event while that question is open (chat.py reads it).
ASKING_STEP = "which_account"

# ---------------------------------------------------------------- recognising a request

_PW = r"pass\s?words?"
_REQUEST_PATTERNS = (
    re.compile(rf"\b(?:forgot|forgotten|forget|forgetting|can'?t remember|cannot remember|can not remember|"
               rf"don'?t remember|do not remember|lost)\b[^.?!]{{0,40}}\b{_PW}\b", re.IGNORECASE),
    re.compile(rf"\b{_PW}\b[^.?!]{{0,30}}\b(?:forgot|forgotten)\b", re.IGNORECASE),
    re.compile(rf"\b(?:reset|recover|retrieve|change)\b[^.?!]{{0,30}}\b{_PW}\b", re.IGNORECASE),
    re.compile(rf"\b{_PW}\s+(?:reset|recovery|change)\b", re.IGNORECASE),
    re.compile(rf"\b{_PW}\b[^.?!]{{0,30}}\bexpired\b", re.IGNORECASE),
)
# Passwords that aren't one of the person's accounts (Wi-Fi, a protected file).
_NOT_AN_ACCOUNT = re.compile(
    r"\b(?:wi-?fi|wireless|guest network|router|hotspot|bios|zip|pdf|excel|word file|voicemail)\b", re.IGNORECASE
)
# A reset that already happened: "VPN error 691 even after I reset my password".
_ALREADY_DONE = re.compile(
    r"\b(?:after|since|already|just)\s+(?:i\s+|i've\s+|i have\s+)?(?:reset|changed|recovered)\b"
    r"|\b(?:i|i've|i have)\s+(?:already\s+)?(?:reset|changed)\s+my\s+(?:\w+\s+)?pass\s?words?\s+"
    r"(?:and|but|yesterday|today|last)\b",
    re.IGNORECASE,
)
# Somebody else's password: never raise a reset for the asker's own account for that.
_SOMEONE_ELSE = re.compile(
    r"\b(?!my\b|your\b)[a-z]+'s\s+(?:\w+\s+)?pass\s?words?\b|\b(?:his|her|their)\s+(?:\w+\s+)?pass\s?words?\b"
    r"|\bpass\s?words?\s+(?:of|for)\s+(?:my\s+)?(?:colleague|teammate|manager|boss|team|him|her|them|someone|somebody)\b",
    re.IGNORECASE,
)


def _norm(message: str) -> str:
    return message.replace("’", "'")


def is_reset_request(message: str) -> bool:
    """True for "I forgot my password", "forgot my Teams password", "reset my VPN password", "how do
    I change my payroll password?", "my password expired": about the person's OWN accounts."""
    t = _norm(message)
    if _NOT_AN_ACCOUNT.search(t) or _ALREADY_DONE.search(t) or _SOMEONE_ELSE.search(t):
        return False
    return any(p.search(t) for p in _REQUEST_PATTERNS)


# ---------------------------------------------------------------- which password

ACCOUNTS: dict[str, dict] = {
    "microsoft": {
        "label": "Microsoft 365 (Outlook, Teams)",
        "words": re.compile(r"\b(?:e-?mails?|mails?|outlook|mailbox|inbox|webmail|teams|microsoft|office\s?365|o365|m365|"
                            r"onedrive|sharepoint)\b", re.IGNORECASE),
    },
    "windows": {
        "label": "Windows / VPN login",
        "words": re.compile(r"\b(?:windows|laptop|computer|pc|desktop|vpn|domain)\b", re.IGNORECASE),
    },
    "git": {
        "label": "Git (GitHub)",
        "words": re.compile(r"\b(?:git|github|gitlab|bitbucket)\b", re.IGNORECASE),
    },
    "payroll": {
        "label": "Payroll portal",
        "words": re.compile(r"\b(?:payroll|payslips?|pay\s?slips?|salary|pay portal)\b", re.IGNORECASE),
    },
    "hr_portal": {
        "label": "HR portal",
        "words": re.compile(r"\b(?:hr portal|hrms|hr system|hr site|hr app|leave portal|workday)\b", re.IGNORECASE),
    },
    "helpdesk": {
        "label": "This HelpDesk",
        "words": re.compile(r"\b(?:help\s?desk|this (?:site|app|portal|website|helpdesk))\b", re.IGNORECASE),
    },
    "other": {"label": "Something else", "words": None},
}
# The buttons on "which password?", in this order.
ACCOUNT_OPTIONS = [ACCOUNTS[k]["label"] for k in ("microsoft", "windows", "git", "payroll", "hr_portal", "helpdesk", "other")]
CANCEL_OPTION = "Cancel"

_CANCEL = re.compile(r"^\s*no\s*\.?\s*$|\b(?:cancel|stop|never\s?mind|forget it|abort|quit)\b", re.IGNORECASE)
_SOMETHING_ELSE = re.compile(r"\b(?:something else|another|other|different)\b", re.IGNORECASE)


def label(account: str) -> str:
    return ACCOUNTS.get(account, ACCOUNTS["other"])["label"]


def account_in(message: str) -> str | None:
    """Which password a message is about, or None when it doesn't say (or names several)."""
    t = _norm(message)
    found = [k for k, a in ACCOUNTS.items() if a["words"] is not None and a["words"].search(t)]
    # "my HR portal password" / "payroll in the HR app": the most specific single match wins.
    if "hr_portal" in found and "payroll" in found:
        found.remove("payroll")
    return found[0] if len(found) == 1 else None


def read_account_reply(message: str) -> str | None:
    """A reply to "which password?": an account key, 'cancel', or None (it's a new question)."""
    clean = message.strip().lower()
    for key, a in ACCOUNTS.items():
        if clean == a["label"].lower() or clean == key:
            return key
    if _CANCEL.search(message):
        return "cancel"
    if (found := account_in(message)) is not None:
        return found
    if _SOMETHING_ELSE.search(message) and len(clean.split()) <= 6:
        return "other"
    return None


def asking_which_account(run_id: str) -> bool:
    """True while this run is paused on "which password?" (chat.py: is a message an answer to it?).
    Read from the run's last the Task Action Agent event, which is written to the database before the question."""
    with get_engine().connect() as conn:
        step = conn.execute(
            text("""SELECT detail->>'step' FROM agent_events WHERE run_id = :r AND agent = 'action'
                    ORDER BY seq DESC LIMIT 1"""), {"r": run_id},
        ).scalar()
    return step == ASKING_STEP


# ---------------------------------------------------------------- tickets

def open_ticket_for(user_id: str, account: str) -> dict | None:
    """The person's still-open password ticket for the same account, if there is one."""
    with get_engine().connect() as conn:
        row = conn.execute(
            text("""SELECT t.id, t.number, a.name AS assignee_name FROM tickets t
                    LEFT JOIN users a ON a.id = t.assignee_id
                    WHERE t.user_id = :u AND t.context->>'kind' = 'password_help' AND t.context->>'account' = :acc
                      AND t.status NOT IN ('resolved', 'closed')
                    ORDER BY t.created_at DESC LIMIT 1"""), {"u": user_id, "acc": account},
        ).mappings().first()
    return dict(row) if row else None


def ticket_context(query: str, account: str) -> dict:
    name = label(account) if account != "other" else "a company account"
    return {
        "original_question": query, "route": "IT", "sources": [],
        "kind": "password_help", "account": account, "account_label": label(account),
        "summary_note": (
            f"They forgot their {name} password and asked the assistant for help. Please first confirm it's "
            "really them (for example by phone, on a video call or in person), then reset it in that system's own "
            "admin tools. Never ask for their password, and never send a password by email or on this ticket."
        ),
    }


# ---------------------------------------------------------------- what the Task Action Agent says

ACCOUNT_PROMPT = (
    "I'll ask IT support to reset it for you. **Which password did you forget?** Choose one below, or type it in "
    "your own words."
)
ACCOUNT_REASK_PROMPT = "Sorry, I didn't catch which one. Please choose the password below, or choose **Cancel**."
CANCELLED_REPLY = "Okay, I haven't raised anything. If you need help with a password later, just ask me."
HELPDESK_REPLY = (
    "You're signed in to this HelpDesk right now, so there's nothing to reset here.\n\n"
    "If you forget your HelpDesk password, choose **Forgot password?** on the sign-in page. We email a 6-digit "
    "code to your work email, and you choose a new password there. If you can't open your email, that page lets "
    "you ask IT support instead."
)


def ticket_reply(account: str, number: str, assignee_name: str | None) -> str:
    who = f"**{assignee_name}** from IT support" if assignee_name else "someone from IT support"
    what = f"your **{label(account)}** password" if account != "other" else "your password"
    return (
        f"I've raised ticket **{number}** to reset {what}, and {who} will help you.\n\n"
        "They'll first check it's really you (for example by phone or in person), then reset it and tell you what "
        "to do next. You can follow it on the Tickets page.\n\n"
        "Never share your password with anyone, IT support included."
    )


def already_open_reply(account: str, ticket: dict) -> str:
    who = f"**{ticket['assignee_name']}** from IT support" if ticket.get("assignee_name") else "IT support"
    what = f"your **{label(account)}** password" if account != "other" else "a password"
    return (
        f"You already have ticket **{ticket['number']}** open for {what}, and {who} is on it, so I haven't raised "
        "another one. You can follow it, or add a message, on the Tickets page."
    )
