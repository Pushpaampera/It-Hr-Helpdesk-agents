"""POST /api/staff-assistant/ask: second-level help for IT support, HR and admins, inside
"Ask the Assistant" (app/agents/staff_assistant.py).

The chat page sends a staff member's message here first, with `auto: true`. If the message is
about their own problem, the answer is `{"route": "own"}` and the page uses the normal assistant
(/api/chat/stream) exactly as for everyone; nothing is saved here. If it's about their work (a
ticket number, a chat opened from a ticket, someone else's problem, or a follow-up to a work
answer), this answers and saves both messages to the chat. Employees can't call it.

- A ticket is only used if this person works it as staff (its team, or an admin): IT support
  never gets HR tickets and HR never gets IT ones.
- Read-only: it changes nothing. The audit log records that it was used, never the question.
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.agents import spelling, staff_assistant
from app.agents.runs_store import save_message
from app.agents.ticketing import team_for
from app.db import get_db
from app.deps import require_roles
from app.mock_apis import log_action
from app.models.user import User
from app.routers.chat import _check_own_chat
from app.routers.tickets import _can_manage, _load_ticket

router = APIRouter(prefix="/api/staff-assistant", tags=["staff-assistant"])

STAFF = require_roles("it_support", "hr", "admin")
ROLE_DEPT = {"it_support": "IT", "hr": "HR"}


class Turn(BaseModel):
    q: str = Field(max_length=1000)
    a: str = Field(max_length=4000)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    ticket_id: str | None = None      # a chat opened from a ticket
    conversation_id: str | None = None
    auto: bool = False                # decide work vs own problem (the chat page)
    follow_up: bool = False           # the previous answer in this chat was work help
    dept: str | None = None           # admin, no ticket: "IT", "HR" or empty for both
    history: list[Turn] = Field(default_factory=list, max_length=6)


def _ticket_for(db: Session, user: User, ticket_id: str | None, question: str):
    """The ticket this is about: the attached one, or a number in the message. Returns
    (ticket | None, problem text | None) where the problem explains why it can't be used."""
    if ticket_id:
        ticket = _load_ticket(db, ticket_id, user)  # 404 if they can't see it
        if not _can_manage(ticket, user):
            raise HTTPException(403, "This ticket belongs to another team.")
        return ticket, None
    match = staff_assistant.TICKET_NUMBER.search(question)
    if not match:
        return None, None
    number = match.group(0).upper()
    row = db.execute(text("SELECT id FROM tickets WHERE number = :n"), {"n": number}).first()
    if not row:
        return None, f"I couldn't find ticket {number}. Check the number on the Tickets page."
    try:
        ticket = _load_ticket(db, str(row[0]), user)
    except HTTPException:
        return None, f"Ticket {number} isn't one your team works on, so I can't look at it."
    if not _can_manage(ticket, user):
        return None, f"Ticket {number} belongs to another team, so I can't look at it."
    return ticket, None


@router.post("/ask")
async def ask(req: AskRequest, current_user: User = Depends(STAFF), db: Session = Depends(get_db)):
    question = " ".join(req.question.split())
    if not question:
        raise HTTPException(400, "Please type a question.")
    if req.conversation_id:
        _check_own_chat(req.conversation_id, current_user)

    # What the assistant reads, with typos and chat short forms fixed ("vnp eror", "u", "tkt");
    # the chat keeps the person's own words.
    understood = spelling.correct(question)
    if req.auto and not staff_assistant.wants_work_help(understood, bool(req.ticket_id), req.follow_up):
        return {"route": "own"}  # their own problem: the normal assistant answers

    ticket, problem = _ticket_for(db, current_user, req.ticket_id, question)
    if ticket:
        dept = "HR" if team_for(ticket["category"]) == "hr" else "IT"
    elif current_user.role == "admin":
        if req.dept not in (None, "", "IT", "HR"):
            raise HTTPException(400, "Choose IT or HR.")
        dept = req.dept or None
    else:
        dept = ROLE_DEPT[current_user.role]

    if not ticket and not problem and not req.history and staff_assistant.is_general_request(understood):
        problem = staff_assistant.GUIDANCE  # not a problem yet: say how to ask
    if problem:
        result = {"answer": problem, "sources": [], "grounded": True, "found": False, "dropped": 0,
                  "used": {"guides": 0, "solved_tickets": 0, "ticket": False, "records": False}}
    else:
        result = await staff_assistant.answer(
            understood, dept, current_user.role, ticket=ticket, history=[t.model_dump() for t in req.history],
        )

    if req.conversation_id:
        save_message(req.conversation_id, "user", question)
        # The ticket is kept with the answer, so a reopened chat continues on the same ticket.
        saved_sources = [{"title": s["title"], "label": s["label"], "kind": s["kind"], "id": s["id"]}
                         for s in result["sources"]]
        if ticket:
            saved_sources.append({"title": ticket["number"], "label": "T", "kind": "ticket", "id": str(ticket["id"])})
        save_message(req.conversation_id, "assistant", result["answer"], routed_to=f"STAFF_{dept or 'ALL'}",
                     sources=saved_sources)
    if ticket:
        log_action(str(current_user.id), "ticket_ai_help", "ticket", str(ticket["id"]), {})
    else:
        log_action(str(current_user.id), "staff_assistant_used", "staff_assistant", None, {"team": dept or "IT and HR"})
    return {**result, "route": "work", "dept": dept,
            "ticket": {"id": str(ticket["id"]), "number": ticket["number"]} if ticket else None}
