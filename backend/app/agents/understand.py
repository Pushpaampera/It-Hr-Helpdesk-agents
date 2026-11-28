"""Understanding a message the router couldn't place: predict what it's about instead of saying
"I can't help". Used for every role, after spelling.correct and the router (agents/graph.py).

When the router says OTHER (no IT / HR words it recognised) and it isn't small talk, the message
is compared by MEANING with the company's IT and HR guides:
  - close enough (>= ANSWER_FLOOR): it's treated as that team's question and answered normally
    ("my account is locked", "mail box full", "second screen not showing dock");
  - somewhat close (>= SUGGEST_FLOOR): the person gets "Did you mean ...?" with the closest guide
    titles as one-click replies ("my phone not getting company mails");
  - not close at all: it really is outside the company's IT and HR help ("capital of France",
    "tell me a joke"), and only then the assistant says so.

Cut-offs measured on the real guides (2026-11-27), after spelling correction: questions the
guides answer scored 0.40-0.87 ("mail box full" 0.67, "account is locked" 0.57); loosely related
0.30-0.38 ("my phone not getting company mails" -> Outlook, "how do I join the training" ->
onboarding); unrelated 0.07-0.28 ("capital of France", "the AC is too cold", "parking slot").
"""
from dataclasses import dataclass, field

from sqlalchemy import text

from app.db import get_engine
from app.rag.embedder import embed_query

ANSWER_FLOOR = 0.40
SUGGEST_FLOOR = 0.30
MAX_SUGGESTIONS = 3


@dataclass
class Guess:
    dept: str | None = None          # "IT" or "HR" of the best guide
    title: str | None = None
    score: float = 0.0
    suggestions: list[str] = field(default_factory=list)  # closest guide titles, best first

    @property
    def confident(self) -> bool:
        return self.score >= ANSWER_FLOOR

    @property
    def worth_asking(self) -> bool:
        return SUGGEST_FLOOR <= self.score < ANSWER_FLOOR and bool(self.suggestions)


def best_guess(message: str) -> Guess:
    """The company guide this message most likely means, by meaning (IT and HR together)."""
    vec = "[" + ",".join(str(x) for x in embed_query(message)) + "]"
    with get_engine().connect() as conn:
        rows = conn.execute(
            text("""SELECT a.dept, a.title, 1 - (k.embedding <=> CAST(:v AS vector)) AS similarity
                      FROM kb_chunks k JOIN knowledge_articles a ON a.id = k.article_id
                     WHERE k.embedding IS NOT NULL AND a.archived_at IS NULL
                     ORDER BY k.embedding <=> CAST(:v AS vector) LIMIT 12"""),
            {"v": vec},
        ).all()
    if not rows:
        return Guess()
    titles: list[str] = []
    for _, title, similarity in rows:
        if similarity >= SUGGEST_FLOOR and title not in titles:
            titles.append(title)
    best = rows[0]
    return Guess(dept=best[0], title=best[1], score=float(best[2]), suggestions=titles[:MAX_SUGGESTIONS])


def did_you_mean_reply(guess: Guess) -> str:
    return ("I'm not completely sure what you mean, but I think it may be one of these. "
            "Choose one, or tell me a little more in your own words.")


OUT_OF_SCOPE = (
    "I couldn't match that to anything in Ampera's IT or HR help, so I can't answer it here. "
    "I can help with things like Wi-Fi, VPN, passwords, email, laptops, leave, pay and company policies. "
    "If your question is about one of those, try saying it another way, even with simple words."
)
