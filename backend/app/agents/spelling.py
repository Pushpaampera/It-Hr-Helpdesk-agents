"""Forgiving spelling: "my wify not wrking", "vnp eror 691", "i want leve tmrw" are read as "my wifi
not working", "vpn error 691", "i want leave tomorrow" before routing, the leave / password checks
and the guide search. Used for every role.

Deliberately predictable (no LLM, same in LLM_MOCK_MODE):
  - Chat short forms are expanded from a fixed list ("u" -> "you", "tmrw" -> "tomorrow",
    "wfh" -> "work from home").
  - A word is only corrected when it is NOT a real English word, so "tired", "lease" or "wanted"
    are never touched. Real words come from the search model's own word list (about 21,000
    words, shipped with the app), plus the company's guides.
  - It is corrected only towards a helpdesk word: the fixed list below plus every word used in
    the company's IT and HR guides (refreshed every 10 minutes, so a new policy's words count).
    Same first letter, at least 4 letters, and a close match (difflib).
The person's own words are still what the chat shows and stores; only what the agents read is
corrected.
"""
import difflib
import re
import time
from functools import lru_cache

VOCABULARY = frozenset("""
leave leaves sick casual annual parental maternity paternity vacation holiday holidays
day days week weeks month today tomorrow yesterday morning afternoon
monday tuesday wednesday thursday friday saturday sunday
january february march april june july august september october november december
apply request cancel approve approved reject rejected reason because balance remaining
fever doctor medical hospital appointment wedding family emergency funeral surgery unwell
password passwords reset forgot forgotten expired unlock locked account login
laptop computer keyboard monitor printer mouse screen charger battery
outlook email mailbox internet network wireless software install update access
payroll payslip payslips salary bonus insurance benefits reimbursement travel
policy policies onboarding performance review
ticket tickets working connecting connection printing expenses error errors crashing freezing
slow opening sync syncing credited deducted deduction overtime manager approval
""".split())

# Real words that look like a helpdesk word but mean something else: never "fixed".
_KEEP = frozenset("""
lease live love lave sock seek slick pass passed past word world worse sake lake sure
apple reply real reach weak wake peak mouth monthly tray trial dates date data
""".split())

# Short forms and short typos people use in chat.
_SHORT = {
    # dates
    "tmrw": "tomorrow", "tmr": "tomorrow", "tmrow": "tomorrow", "tomo": "tomorrow", "2moro": "tomorrow",
    "2morrow": "tomorrow", "tdy": "today", "2day": "today", "wek": "week", "wk": "week",
    "mon": "monday", "tue": "tuesday", "wed": "wednesday", "thu": "thursday", "thur": "thursday",
    "thurs": "thursday", "fri": "friday",
    # helpdesk words
    "lv": "leave", "pwd": "password", "pswd": "password", "passwd": "password", "pw": "password",
    "wify": "wifi", "wifii": "wifi", "wiifi": "wifi", "wfi": "wifi", "vnp": "vpn", "vpm": "vpn",
    "lapi": "laptop", "lappy": "laptop", "lapy": "laptop", "lptp": "laptop", "lapto": "laptop",
    "tkt": "ticket", "tckt": "ticket", "tkts": "tickets", "acc": "account", "acct": "account",
    "wfh": "work from home", "sal": "salary", "mgr": "manager", "ofc": "office", "pc": "computer",
    # everyday chat
    "u": "you", "ur": "your", "r": "are", "pls": "please", "plz": "please", "plss": "please",
    "wat": "what", "wht": "what", "wut": "what", "hw": "how", "wen": "when", "whn": "when",
    "hav": "have", "hv": "have", "mny": "many", "abt": "about", "cn": "can", "cud": "could",
    "wud": "would", "shud": "should", "thx": "thanks", "thnx": "thanks", "ty": "thanks",
    "msg": "message", "bcz": "because", "bcoz": "because", "bcuz": "because", "coz": "because",
    "cuz": "because", "akso": "also", "aslo": "also", "alos": "also", "allso": "also",
    "nt": "not", "nw": "now", "frm": "from", "wid": "with", "wth": "with", "wit": "with", "usr": "user",
    "dnt": "don't",
    "dont": "don't", "cant": "can't", "wont": "won't", "doesnt": "doesn't", "isnt": "isn't",
    "im": "I'm", "ive": "I've",
}

# Two-word spellings of one word ("mail box" -> "mailbox").
_PHRASES = [
    (re.compile(r"\bmail\s+box\b", re.IGNORECASE), "mailbox"),
    (re.compile(r"\bpay\s+slips?\b", re.IGNORECASE), "payslip"),
    (re.compile(r"\bwi\s+fi\b", re.IGNORECASE), "wifi"),
    (re.compile(r"\bout\s+look\b", re.IGNORECASE), "outlook"),
    (re.compile(r"\bpass\s+word\b", re.IGNORECASE), "password"),
    (re.compile(r"\blap\s+top\b", re.IGNORECASE), "laptop"),
]

_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9']*")
_REFRESH_SECONDS = 600
_guide_words: tuple[float, frozenset[str]] = (0.0, frozenset())


@lru_cache(maxsize=1)
def _english_words() -> frozenset[str]:
    """Real English words, from the search model's own word list (it ships with the app)."""
    try:
        from app.rag.embedder import _model

        return frozenset(w for w in _model().tokenizer.get_vocab() if w.isalpha() and len(w) >= 3)
    except Exception:  # noqa: BLE001 - no model available: fall back to the helpdesk words only
        return frozenset()


def _words_from_guides() -> frozenset[str]:
    """Every word (4+ letters, used at least twice) in the company's live guides."""
    global _guide_words
    loaded_at, words = _guide_words
    if words and time.monotonic() - loaded_at < _REFRESH_SECONDS:
        return words
    try:
        from collections import Counter

        from sqlalchemy import text

        from app.db import get_engine

        with get_engine().connect() as conn:
            rows = conn.execute(text("SELECT title, body FROM knowledge_articles WHERE archived_at IS NULL")).all()
        counts = Counter(w.lower() for title, body in rows for w in re.findall(r"[A-Za-z]{4,}", f"{title} {body}"))
        words = frozenset(w for w, n in counts.items() if n >= 2)
    except Exception:  # noqa: BLE001 - no database: the fixed helpdesk words still work
        words = words or frozenset()
    _guide_words = (time.monotonic(), words)
    return words


def _fix_word(word: str) -> str:
    low = word.lower()
    if low in _SHORT:
        fixed = _SHORT[low]
        return fixed.capitalize() if word[0].isupper() and fixed != "I'm" else fixed
    if not low[0].isalpha() or not low.isalpha():
        return word
    targets = VOCABULARY | _words_from_guides()
    if len(low) < 4 or low in targets or low in _KEEP or low in _english_words():
        return word  # a real word (or too short to judge): never changed
    candidates = [v for v in targets if v[0] == low[0] and abs(len(v) - len(low)) <= 2]
    match = difflib.get_close_matches(low, candidates, n=1, cutoff=0.8)
    if not match:
        return word
    fixed = match[0]
    return fixed.capitalize() if word[0].isupper() else fixed


def correct(text: str) -> str:
    """The message with chat short forms expanded and likely typos of helpdesk words fixed;
    everything else unchanged."""
    for pattern, replacement in _PHRASES:
        text = pattern.sub(replacement, text)
    return _WORD.sub(lambda m: _fix_word(m.group(0)), text)
