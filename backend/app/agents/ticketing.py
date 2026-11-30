"""The Ticket Agent. Creates a ticket with a concise context summary when an answer is
unresolved, escalated, or the user asks for a human — and hands it to a person straight away:
IT / General tickets go to the IT support person with the fewest unfinished tickets, HR tickets
to the HR person with the fewest. The assignee is notified; the employee is told who has it.

Also home to the small ticket rules the Tickets API shares (which team owns a category, the
response-time target per priority), so the agent and the human side never disagree."""
import json
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.db import get_engine
from app.mock_apis import record_audit

PRIORITY_KEYWORDS = {
    "urgent": ["urgent", "asap", "immediately", "critical", "right now"],
    "high": ["important", "blocked", "can't work", "cannot work", "escalate"],
}

# Which staff role works each ticket category.
TEAM_FOR_CATEGORY = {"IT": "it_support", "General": "it_support", "HR": "hr"}
TEAM_LABEL = {"it_support": "IT support", "hr": "HR", "admin": "admin"}

# How long a ticket may stay unfinished before it shows as overdue.
SLA_HOURS = {"urgent": 4, "high": 8, "medium": 24, "low": 72}
FINISHED = ("resolved", "closed")


# The same deadline rule in SQL, on a tickets row aliased `t` (the Tickets list and Reports): a
# ticket's own deadline (extended, or restarted by a priority change) or else the standard one.
DUE_SQL = (
    "COALESCE(t.due_at, t.created_at + make_interval(hours => CASE t.priority "
    + " ".join(f"WHEN '{p}' THEN {int(h)}" for p, h in SLA_HOURS.items())
    + " ELSE 24 END))"
)
OVERDUE_SQL = "(t.status NOT IN (" + ", ".join(f"'{s}'" for s in FINISHED) + f") AND now() > {DUE_SQL})"


def team_for(category: str) -> str:
    return TEAM_FOR_CATEGORY.get(category, "it_support")


def due_at(created_at: datetime, priority: str) -> datetime:
    return created_at + timedelta(hours=SLA_HOURS.get(priority, 24))


def _infer_priority(query: str) -> str:
    q = query.lower()
    for level in ("urgent", "high"):
        if any(kw in q for kw in PRIORITY_KEYWORDS[level]):
            return level
    return "medium"


def pick_assignee(conn: Connection, category: str, requester_id: str | None = None) -> dict | None:
    """The active person in the category's team with the fewest unfinished tickets (ties: by
    name, so it's predictable), never the person who raised it (IT support raising their own IT
    ticket goes to a colleague). None if the team has nobody else."""
    row = conn.execute(
        text(
            """SELECT u.id, u.name, u.role,
                      (SELECT count(*) FROM tickets t
                        WHERE t.assignee_id = u.id AND t.status NOT IN ('resolved', 'closed')) AS load
                 FROM users u
                WHERE u.role = :role AND u.is_active AND u.id IS DISTINCT FROM CAST(:requester AS uuid)
                ORDER BY load, u.name
                LIMIT 1"""
        ),
        {"role": team_for(category), "requester": requester_id},
    ).mappings().first()
    return {"id": str(row["id"]), "name": row["name"], "role": row["role"]} if row else None


# The "Raise a ticket" form (routers/tickets.py, POST /api/tickets): the topics a person picks
# from when they raise a ticket themselves instead of asking the AI. Kept in the ticket's context.
FORM_TOPICS = {
    "IT": ["Laptop or hardware", "Software or apps", "Network or Wi-Fi", "Email or accounts",
           "Access or permissions", "Something else"],
    "HR": ["Leave", "Pay or payslips", "Benefits", "Policies", "Letters or documents", "Something else"],
}


def insert_ticket(conn, *, user_id: str, category: str, priority: str, summary: str, context: dict,
                  run_id: str | None, created_by: str, created_by_id: str | None, created_note: str,
                  audit_actor_id: str | None, audit_detail: dict, assigned_by: str, assigned_by_audit: str) -> dict:
    """The steps every new ticket shares, whoever raises it (the Ticket Agent, the sign-in page or the
    form): a number, the row, a "created" line, and the team member with the fewest unfinished
    tickets. Writes the audit entries on `conn` (a connection or session); doesn't commit.
    `created_by` / `created_by_id` author the "created" line; `assigned_by` the "assigned" line, and
    `assigned_by_audit` names that actor in the audit log. Returns the ticket, plus the id of the
    "created" line as `created_event_id` (files sent with the form hang off it)."""
    assignee = pick_assignee(conn, category, user_id)
    number = "TCK-" + str(conn.execute(text("SELECT nextval('ticket_number_seq')")).scalar_one())
    ticket_id = str(conn.execute(
        text(
            """INSERT INTO tickets (number, user_id, run_id, category, priority, status, summary, context, assignee_id)
               VALUES (:number, :uid, :run_id, :category, :priority, 'open', :summary, :context, :assignee)
               RETURNING id"""
        ),
        {"number": number, "uid": user_id, "run_id": run_id, "category": category, "priority": priority,
         "summary": summary, "context": json.dumps(context), "assignee": assignee["id"] if assignee else None},
    ).scalar_one())
    created_event_id = str(conn.execute(
        text("""INSERT INTO ticket_events (ticket_id, actor, type, note, author_id)
                VALUES (:tid, :actor, 'created', :note, :author) RETURNING id"""),
        {"tid": ticket_id, "actor": created_by, "note": created_note, "author": created_by_id},
    ).scalar_one())
    record_audit(conn, audit_actor_id, "ticket_created", "ticket", ticket_id, audit_detail)
    if assignee:
        note = (f"Assigned to {assignee['name']} ({TEAM_LABEL[assignee['role']]}), "
                "who had the fewest open tickets.")
        conn.execute(
            text("INSERT INTO ticket_events (ticket_id, actor, type, note) VALUES (:tid, :actor, 'assigned', :note)"),
            {"tid": ticket_id, "actor": assigned_by, "note": note},
        )
        record_audit(conn, None, "ticket_assigned", "ticket", ticket_id, {"note": note}, actor_name=assigned_by_audit)
    return {
        "ticket_id": ticket_id, "number": number, "priority": priority, "category": category,
        "assignee_id": assignee["id"] if assignee else None, "assignee_name": assignee["name"] if assignee else None,
        "created_event_id": created_event_id,
    }


def create_ticket(user_id: str, run_id: str | None, route: str, query: str, context: dict,
                  priority: str | None = None, source: str = "assistant") -> dict:
    """`source`: 'assistant' (The Ticket Agent, from a chat) or 'sign_in_page' ("Forgot password?" -> "I can't
    open my email", app/routers/forgot_password.py: no chat behind it)."""
    from_sign_in = source == "sign_in_page"
    category = route if route in ("IT", "HR") else "General"
    priority = priority or _infer_priority(query)
    summary = (
        f"User asked: \"{query}\". " + context.get("summary_note", "No confident automated answer was available.")
    )
    with get_engine().begin() as conn:
        # Audit: the person raised it (through the assistant); the Ticket Agent, the AI, picked who works on it.
        ticket = insert_ticket(
            conn, user_id=user_id, category=category, priority=priority, summary=summary, context=context,
            run_id=run_id, created_by="tess", created_by_id=None,
            created_note=("Ticket created from the sign-in page (\"Forgot password?\"), without signing in."
                          if from_sign_in else
                          "Ticket created automatically by the Ticket Agent with the full conversation context."),
            audit_actor_id=user_id,
            audit_detail={"note": "Asked from the sign-in page (not signed in)." if from_sign_in else "Raised through the AI assistant.",
                          "priority": priority, "category": category},
            assigned_by="tess", assigned_by_audit="Ticket Agent (AI assistant)",
        )
    ticket.pop("created_event_id")
    return ticket


def announce_new_ticket(ticket: dict, query: str, body: str | None = None) -> None:
    """Tells the assignee (or, if nobody could be assigned, the whole team) that a ticket is
    waiting. Run off the event loop: it may send email. `body` replaces the default text."""
    from app.notify import notify, notify_role

    title = f"New {ticket['category']} ticket {ticket['number']}"
    body = ((body + " ") if body else f"The AI assistant couldn't solve this one: \"{query[:180]}\". ") + \
        f"Priority: {ticket['priority']}. Please pick it up on the Tickets page."
    link = f"/app/tickets?ticket={ticket['ticket_id']}"
    important = ticket["priority"] in ("urgent", "high")
    if ticket.get("assignee_id"):
        notify(ticket["assignee_id"], "ticket_assigned", title, body, link=link, important=important)
    else:
        notify_role(team_for(ticket["category"]), "ticket_unassigned", title, body, link=link, important=important)
