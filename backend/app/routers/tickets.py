"""Tickets: where a person takes over from the AI.

Who sees what (see _visible):
  employee   -> their own tickets
  it_support -> IT and General tickets, tickets assigned to them, and their own requests (IT
                support use the assistant for their own leave / pay / policy questions too)
  hr         -> HR tickets, tickets assigned to them, and their own
  admin      -> every ticket

Who can work a ticket (see _can_manage): admin, the team that owns its category (IT support for
IT/General, HR for HR) and its assignee. Working a ticket means: take it, change status /
priority / assignee, reply to the employee or ask them a question, write an internal note, ask an
admin for help (a "consult"), and resolve it with a note of what fixed it. Employees reply on their
own ticket; replying to a resolved one reopens it.

Internal notes and consults are staff-only: the employee's view never includes them.
Everyone involved is notified in the bell (and by email for important things, per their choice).

Deadlines: a ticket is due its priority's hours after it was raised (agents/ticketing.py). The team
working it can extend the deadline with a reason the employee sees; changing the priority
restarts the deadline from that moment. Both are stored in tickets.due_at.

Followers (CC): the person who raised an IT / General ticket, or the team working it, can add
colleagues. A follower can read the ticket (never staff-only notes or the AI conversation) and gets
a bell on the team's replies, the resolution, a deadline extension and a reopen; they can't write
or change anything, and can stop following. Never on HR tickets (checked in _visible). Followed
tickets show in the lists only under scope 'following'.

Raising a ticket directly (POST /api/tickets, the "Raise a ticket" form): anyone signed in can
raise an IT or HR ticket themselves, without the AI assistant. It gets the same number, routing,
deadline, follow-up reminders, notifications and audit entries as one the Ticket Agent raises.
Employees pick low / medium / high; only staff can mark a ticket urgent. Staff can raise a ticket
for an employee who phoned or came to the desk (IT support for IT tickets, HR for HR tickets,
admins for either); that employee is told.

Files (attachments): anyone who can post a message can send files with it (up to 5, 10 MB each,
types checked in app/ticket_files.py). A file has its message's visibility, so a file on an
internal note is staff-only. Downloading uses the same rules as seeing the ticket. The person who
added a file, or an admin, can remove it; the history keeps a "removed" line.
"""
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import ticket_files
from app.agents.ticketing import (
    FINISHED, FORM_TOPICS, OVERDUE_SQL, SLA_HOURS, TEAM_LABEL, announce_new_ticket, due_at, insert_ticket, team_for,
)
from app.db import get_db
from app.deps import get_current_user, require_roles
from app.mock_apis import it_system, record_audit
from app.models.user import User
from app.notify import notify, notify_role

router = APIRouter(prefix="/api/tickets", tags=["tickets"])

STAFF_ROLES = ("it_support", "hr", "admin")
VALID_STATUSES = ("open", "in_progress", "waiting", "resolved", "closed")
VALID_PRIORITIES = ("low", "medium", "high", "urgent")
# Fixed SQL fragments per team (constants, never user input).
TEAM_CATEGORY_SQL = {"it_support": "t.category IN ('IT', 'General')", "hr": "t.category = 'HR'"}
MAX_TEXT = 4000


# ---------- access rules ----------

# A ticket this person follows (CC). Never an HR ticket: HR matters stay between the employee and
# HR, so the category is checked here, where every access goes through.
FOLLOWING_SQL = ("(t.category <> 'HR' AND EXISTS "
                 "(SELECT 1 FROM ticket_cc f WHERE f.ticket_id = t.id AND f.user_id = :uid))")
MAX_FOLLOWERS = 10


def _visible(user: User, include_followed: bool = True) -> tuple[str, dict]:
    """SQL condition (on tickets t JOIN users u) for the tickets this user may see. Followed (CC)
    tickets count too, unless `include_followed` is False (the lists show them only under
    "Following", so the Overview pages and "my tickets" counts stay the person's own)."""
    params = {"uid": str(user.id)}
    if user.role == "admin":
        return "TRUE", params
    if user.role == "it_support":
        base = f"({TEAM_CATEGORY_SQL['it_support']} OR t.assignee_id = :uid OR t.user_id = :uid)"
    elif user.role == "hr":
        base = f"({TEAM_CATEGORY_SQL['hr']} OR t.assignee_id = :uid OR t.user_id = :uid)"
    else:
        base = "t.user_id = :uid"
    return (f"({base} OR {FOLLOWING_SQL})" if include_followed else base), params


def _can_manage(ticket: dict, user: User) -> bool:
    if user.role == "admin":
        return True
    if user.role not in STAFF_ROLES:
        return False
    return team_for(ticket["category"]) == user.role or str(ticket.get("assignee_id")) == str(user.id)


def _staff_view(ticket: dict, user: User) -> bool:
    """True when this person sees the ticket as staff (internal notes, consults), not as the
    employee who raised it."""
    return _can_manage(ticket, user)


def _load_ticket(db: Session, ticket_id: str, user: User) -> dict:
    visible, params = _visible(user)
    row = db.execute(
        text(
            f"""SELECT t.*, u.name AS user_name, u.department AS user_department, a.name AS assignee_name
                  FROM tickets t JOIN users u ON u.id = t.user_id
                  LEFT JOIN users a ON a.id = t.assignee_id
                 WHERE t.id = :id AND {visible}"""
        ),
        {"id": ticket_id, **params},
    ).mappings().first()
    if not row:
        raise HTTPException(404, "Ticket not found")
    return dict(row)


def can_view_run(db: Session, run_id: str, user: User) -> bool:
    """IT support may open an agent run only when it belongs to a ticket they can see (as staff,
    not as a follower: the conversation behind a ticket is for the people working it)."""
    visible, params = _visible(user, include_followed=False)
    return db.execute(
        text(f"SELECT 1 FROM tickets t JOIN users u ON u.id = t.user_id WHERE t.run_id = :rid AND {visible} LIMIT 1"),
        {"rid": run_id, **params},
    ).first() is not None


# ---------- helpers ----------

def _sla(row: dict) -> dict:
    """The ticket's deadline: its own (set by an extension or a priority change) or else the
    standard one for its priority, counted from when it was raised."""
    due = row.get("due_at") or due_at(row["created_at"], row["priority"])
    overdue = row["status"] not in FINISHED and datetime.now(timezone.utc) > due
    return {"due_at": due, "overdue": overdue}


# History lines whose note the system writes itself ("Assigned to Ivan IT.", "Priority changed
# from low to high…"), so the audit log can repeat it. Every other note is someone's own words
# (replies, staff notes, the resolution, questions to another team): the audit log records only
# that it happened.
_AUDIT_NOTE_TYPES = {"assigned", "priority_change", "follower_added", "follower_removed",
                     "deadline_extended", "attachment_removed"}


def _event(db: Session, ticket_id: str, actor: User | str, type_: str, note: str | None, internal: bool = False,
           audit_note: str | None = None) -> str:
    """Adds a line to the ticket's history and returns its id. The same line goes to the audit log,
    in the same transaction. `audit_note` is what the audit log may show instead of `note`."""
    name = actor if isinstance(actor, str) else actor.name
    author_id = None if isinstance(actor, str) else str(actor.id)
    event_id = str(db.execute(
        text(
            """INSERT INTO ticket_events (ticket_id, actor, type, note, author_id, visibility)
               VALUES (:id, :actor, :type, :note, :author, :vis) RETURNING id"""
        ),
        {"id": ticket_id, "actor": name, "type": type_, "note": note, "author": author_id,
         "vis": "internal" if internal else "public"},
    ).scalar_one())
    shown = audit_note or (note if type_ in _AUDIT_NOTE_TYPES or isinstance(actor, str) else None)
    record_audit(db, author_id, f"ticket_{type_}", "ticket", ticket_id,
                 {"note": shown} if shown else {}, actor_name=name if isinstance(actor, str) else None)
    return event_id


def _clean(body: str | None, what: str) -> str:
    value = (body or "").strip()
    if not value:
        raise HTTPException(400, f"Please write {what}.")
    if len(value) > MAX_TEXT:
        raise HTTPException(400, f"Please keep it under {MAX_TEXT} characters.")
    return value


def _duration(hours: int) -> str:
    """'4 hours', '1 day', '2 days'."""
    if hours % 24 == 0:
        days = hours // 24
        return f"{days} day{'s' if days != 1 else ''}"
    return f"{hours} hour{'s' if hours != 1 else ''}"


def _link(ticket_id: str) -> str:
    return f"/app/tickets?ticket={ticket_id}"


def _with_attachments(db: Session, ticket_id: str, events: list[dict], user: User) -> list[dict]:
    """Adds each message's files (name, type, size; never the contents) to the events this person
    may see. Files on events they can't see (internal notes, for the employee) are left out."""
    by_event: dict[str, list[dict]] = {}
    shown = {str(e["id"]) for e in events}
    if shown:
        rows = db.execute(
            text(
                """SELECT id, event_id, filename, content_type, size_bytes, uploaded_by, uploaded_by_name, created_at
                     FROM ticket_attachments WHERE ticket_id = :id ORDER BY created_at, filename"""
            ),
            {"id": ticket_id},
        ).mappings().all()
        for r in rows:
            if str(r["event_id"]) in shown:
                item = {k: r[k] for k in ("id", "filename", "content_type", "size_bytes", "uploaded_by_name", "created_at")}
                item["can_remove"] = user.role == "admin" or str(r["uploaded_by"]) == str(user.id)
                by_event.setdefault(str(r["event_id"]), []).append(item)
    return [{**e, "attachments": by_event.get(str(e["id"]), [])} for e in events]


def _followers(db: Session, ticket_id: str) -> list[dict]:
    rows = db.execute(
        text("""SELECT f.user_id, u.name, u.department, u.title, f.added_by_name, f.created_at
                  FROM ticket_cc f JOIN users u ON u.id = f.user_id
                 WHERE f.ticket_id = :id ORDER BY f.created_at, u.name"""),
        {"id": ticket_id},
    ).mappings().all()
    return [dict(r) for r in rows]


def _is_follower(db: Session, ticket_id: str, user: User) -> bool:
    return db.execute(text("SELECT 1 FROM ticket_cc WHERE ticket_id = :t AND user_id = :u"),
                      {"t": ticket_id, "u": str(user.id)}).first() is not None


def _can_add_followers(ticket: dict, user: User) -> bool:
    """The person who raised it and the team working it; never on an HR ticket."""
    if ticket["category"] == "HR":
        return False
    return str(ticket["user_id"]) == str(user.id) or _can_manage(ticket, user)


def _tell_followers(db: Session, ticket: dict, background: BackgroundTasks, title: str, body: str,
                    exclude: str | None = None) -> None:
    """A bell notification (never email) for everyone following the ticket, about an update from
    the team. Nothing for HR tickets (they have no followers who can see them)."""
    if ticket["category"] == "HR":
        return
    ids = db.execute(text("SELECT user_id FROM ticket_cc WHERE ticket_id = :t"), {"t": str(ticket["id"])}).scalars().all()
    for uid in ids:
        if str(uid) != exclude:
            background.add_task(notify, str(uid), "ticket_followed", title, body[:600], _link(str(ticket["id"])), False, False)


def _detail(db: Session, ticket_id: str, user: User) -> dict:
    ticket = _load_ticket(db, ticket_id, user)
    staff_view = _staff_view(ticket, user)
    events = db.execute(
        text(
            f"""SELECT id, actor, type, note, author_id, visibility, created_at FROM ticket_events
                 WHERE ticket_id = :id {'' if staff_view else "AND visibility = 'public'"}
                 ORDER BY created_at"""
        ),
        {"id": ticket_id},
    ).mappings().all()
    consults = []
    if staff_view:
        consults = [dict(c) for c in db.execute(
            text(
                """SELECT c.id, c.target_role, c.question, c.answer, c.status, c.created_at, c.answered_at,
                          c.requested_by, r.name AS requested_by_name, a.name AS answered_by_name
                     FROM ticket_consults c JOIN users r ON r.id = c.requested_by
                     LEFT JOIN users a ON a.id = c.answered_by
                    WHERE c.ticket_id = :id ORDER BY c.created_at"""
            ),
            {"id": ticket_id},
        ).mappings().all()]
    if not staff_view:
        ticket.pop("context", None)  # the AI's internal working notes are for staff
    return {
        "ticket": {**ticket, **_sla(ticket)},
        "events": _with_attachments(db, ticket_id, [dict(e) for e in events], user),
        "consults": consults,
        "followers": _followers(db, ticket_id),
        "permissions": {
            "can_manage": _can_manage(ticket, user),
            "is_requester": str(ticket["user_id"]) == str(user.id),
            "staff_view": staff_view,
            "can_answer_consult": user.role == "admin" and any(c["status"] == "open" for c in consults),
            "is_follower": _is_follower(db, ticket_id, user),
            "can_add_followers": _can_add_followers(ticket, user),
        },
    }


# ---------- list ----------

PAGE_SIZE = 25

_LIST_COLUMNS = """t.id, t.number, t.user_id, u.name AS user_name, u.department AS user_department,
                   t.category, t.priority, t.status, t.summary, t.assignee_id, a.name AS assignee_name,
                   t.waiting_on, t.resolved_at, t.created_at, t.due_at,
                   (SELECT count(*) FROM ticket_consults c WHERE c.ticket_id = t.id AND c.status = 'open') AS open_consults,
                   EXISTS (SELECT 1 FROM ticket_cc f WHERE f.ticket_id = t.id AND f.user_id = :uid) AS following"""
_LIST_FROM = """FROM tickets t JOIN users u ON u.id = t.user_id
               LEFT JOIN users a ON a.id = t.assignee_id"""


def _list_filter(user: User, status: str | None, category: str | None, scope: str | None) -> tuple[str, dict]:
    """The WHERE clause (and its parameters) for a ticket list: what this person may see, narrowed
    by status, category and scope. Shared by the full list and the page-by-page list."""
    if scope == "following":
        visible, params = _visible(user)
        where = [visible, FOLLOWING_SQL]
    else:
        visible, params = _visible(user, include_followed=False)
        where = [visible]
    if status:
        where.append("t.status = :status")
        params["status"] = status
    if category:
        where.append("t.category = :category")
        params["category"] = category
    if scope == "mine":
        where.append("t.assignee_id = :me")
        params["me"] = str(user.id)
    elif scope == "own":
        where.append("t.user_id = :me")
        params["me"] = str(user.id)
    elif scope == "unassigned":
        where.append("t.assignee_id IS NULL AND t.status NOT IN ('resolved', 'closed')")
    elif scope == "asked":
        where.append("EXISTS (SELECT 1 FROM ticket_consults c WHERE c.ticket_id = t.id AND c.status = 'open')")
    elif scope == "overdue":
        where.append(OVERDUE_SQL)  # the same deadline rule as _sla, in SQL
    return " AND ".join(where), params


@router.get("")
def list_tickets(
    status: str | None = None,
    category: str | None = None,
    scope: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Every ticket this person can see (the Overview pages count from it; the Tickets page uses
    /paged). `scope` (staff): 'mine' = assigned to me, 'own' = ones I raised myself, 'unassigned',
    'asked' = (admin) IT support / HR asked an admin for help on it, 'overdue'; (everyone)
    'following' = tickets I was added to (CC). Anything else = everything I can see, without the
    ones I only follow."""
    where, params = _list_filter(current_user, status, category, scope)
    rows = db.execute(
        text(f"SELECT {_LIST_COLUMNS} {_LIST_FROM} WHERE {where} ORDER BY t.created_at DESC"), params,
    ).mappings().all()
    return [{**dict(r), **_sla(r)} for r in rows]


@router.get("/paged")
def list_tickets_paged(
    page: int = Query(1, ge=1),
    status: str | None = None,
    category: str | None = None,
    scope: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """The same list as GET /api/tickets, 25 at a time, newest first: `{items, total, page,
    page_size}`. A page past the end returns no items (and the real total)."""
    where, params = _list_filter(current_user, status, category, scope)
    total = db.execute(text(f"SELECT count(*) {_LIST_FROM} WHERE {where}"), params).scalar_one()
    rows = db.execute(
        text(f"""SELECT {_LIST_COLUMNS} {_LIST_FROM} WHERE {where}
                 ORDER BY t.created_at DESC, t.id DESC LIMIT :limit OFFSET :offset"""),
        {**params, "limit": PAGE_SIZE, "offset": (page - 1) * PAGE_SIZE},
    ).mappings().all()
    return {"items": [{**dict(r), **_sla(r)} for r in rows], "total": int(total), "page": page, "page_size": PAGE_SIZE}


@router.get("/staff", dependencies=[Depends(require_roles(*STAFF_ROLES))])
def list_staff(db: Session = Depends(get_db)):
    """People a ticket can be assigned to, with how many unfinished tickets each one has."""
    rows = db.execute(
        text(
            """SELECT u.id, u.name, u.role, u.title,
                      (SELECT count(*) FROM tickets t WHERE t.assignee_id = u.id
                          AND t.status NOT IN ('resolved', 'closed')) AS open_tickets
                 FROM users u WHERE u.is_active AND u.role IN ('it_support', 'hr', 'admin')
                ORDER BY u.role, u.name"""
        )
    ).mappings().all()
    return [dict(r) for r in rows]


# ---------- raise a ticket directly (no AI) ----------

FORM_PRIORITIES = ("low", "medium", "high")  # staff may also pick "urgent"
SUBJECT_MAX = 120
FORM_TICKETS_PER_HOUR = 10  # per person, so a stuck button or a script can't flood the queue


def _may_raise_for_others(user: User, category: str) -> bool:
    """IT support raise IT tickets for others, HR raise HR tickets, admins either."""
    return user.role == "admin" or (user.role in ("it_support", "hr") and team_for(category) == user.role)


@router.get("/requesters", dependencies=[Depends(require_roles(*STAFF_ROLES))])
def requester_candidates(q: str = Query("", max_length=80), db: Session = Depends(get_db)):
    """Staff raising a ticket for someone else: active people whose name matches `q` (2+
    characters). Name, department and job title only (no emails)."""
    term = q.strip()
    if len(term) < 2:
        return []
    pattern = "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    rows = db.execute(
        text("""SELECT id, name, department, title FROM users
                 WHERE is_active AND name ILIKE :pattern ORDER BY name LIMIT 8"""),
        {"pattern": pattern},
    ).mappings().all()
    return [dict(r) for r in rows]


@router.post("", status_code=201)
def raise_ticket(
    background: BackgroundTasks,
    team: str = Form(...),
    topic: str = Form(...),
    subject: str = Form(...),
    description: str = Form(...),
    priority: str = Form("medium"),
    for_user_id: str = Form(""),
    files: list[UploadFile] | None = File(None),
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """The "Raise a ticket" form (multipart: the fields above, optional `files`). Every check runs
    before anything is saved; the ticket and its files are saved together or not at all. The
    description is the first line of the ticket's history, with the files attached to it."""
    if team not in FORM_TOPICS:
        raise HTTPException(400, "Please choose IT or HR.")
    if topic not in FORM_TOPICS[team]:
        raise HTTPException(400, "Please choose what it's about from the list.")
    is_staff = current_user.role in STAFF_ROLES
    if priority not in FORM_PRIORITIES and not (is_staff and priority == "urgent"):
        raise HTTPException(400, "Please choose low, medium or high priority.")
    # The subject is shown in quotes everywhere (lists, notifications, the audit log), so it can't hold any.
    title = " ".join(subject.replace('"', "'").split())
    if len(title) < 3:
        raise HTTPException(400, "Please write a short subject (at least 3 characters).")
    if len(title) > SUBJECT_MAX:
        raise HTTPException(400, f"Please keep the subject under {SUBJECT_MAX} characters.")
    details = _clean(description, "what's happening")

    requester = current_user
    if for_user_id and for_user_id != str(current_user.id):
        if not _may_raise_for_others(current_user, team):
            raise HTTPException(403, f"Only the {TEAM_LABEL[team_for(team)]} team can raise {team} tickets for someone else.")
        try:
            UUID(for_user_id)
        except ValueError:
            raise HTTPException(400, "Please choose the person from the list.")
        requester = db.get(User, for_user_id)
        if not requester or not requester.is_active:
            raise HTTPException(400, "Please choose the person from the list.")
    on_behalf = requester.id != current_user.id

    recent = db.execute(
        text("""SELECT count(*) FROM tickets WHERE context->>'raised_by' = :me
                  AND created_at > now() - interval '1 hour'"""),
        {"me": str(current_user.id)},
    ).scalar_one()
    if recent >= FORM_TICKETS_PER_HOUR:
        raise HTTPException(429, "You've raised a lot of tickets in the last hour. Please wait a little, or add details to one you already raised.")

    checked = []
    uploads = [f for f in (files or []) if f.filename]
    if len(uploads) > ticket_files.MAX_FILES_PER_MESSAGE:
        raise HTTPException(400, f"You can attach up to {ticket_files.MAX_FILES_PER_MESSAGE} files at a time.")
    for upload in uploads:
        data = upload.file.read(ticket_files.MAX_FILE_BYTES + 1)
        name, content_type = ticket_files.check_file(upload.filename, data)
        checked.append((name, content_type, data))

    how = (f"Raised by {current_user.name} for {requester.name} with the form (no AI)." if on_behalf
           else "Raised with the form, without the AI assistant.")
    ticket = insert_ticket(
        db, user_id=str(requester.id), category=team, priority=priority,
        summary=f'Raised directly: "{title}". {details}',
        context={"source": "form", "topic": topic, "subject": title, "original_question": f"{title}. {details}",
                 "raised_by": str(current_user.id), "raised_by_name": current_user.name},
        run_id=None, created_by=current_user.name, created_by_id=str(current_user.id), created_note=details,
        audit_actor_id=str(current_user.id),
        audit_detail={"note": how, "priority": priority, "category": team, "topic": topic},
        assigned_by="HelpDesk", assigned_by_audit="HelpDesk",
    )
    for name, content_type, data in checked:
        db.execute(
            text(
                """INSERT INTO ticket_attachments
                       (ticket_id, event_id, uploaded_by, uploaded_by_name, filename, content_type, size_bytes, data)
                   VALUES (:tid, :eid, :uid, :uname, :name, :ctype, :size, :data)"""
            ),
            {"tid": ticket["ticket_id"], "eid": ticket["created_event_id"], "uid": str(current_user.id),
             "uname": current_user.name, "name": name, "ctype": content_type, "size": len(data), "data": data},
        )
    db.commit()

    who = f"{current_user.name} raised it for {requester.name}" if on_behalf else f"{requester.name} raised it"
    background.add_task(announce_new_ticket, ticket, title,
                        f'{who} directly (no AI), about {topic.lower()}: "{title[:180]}".')
    if on_behalf:
        background.add_task(
            notify, str(requester.id), "ticket_created", f"{current_user.name} raised ticket {ticket['number']} for you",
            f'"{title[:180]}". You can follow it and reply on the Tickets page.', _link(ticket["ticket_id"]), False,
        )
    return _detail(db, ticket["ticket_id"], current_user)


@router.get("/consults", dependencies=[Depends(require_roles(*STAFF_ROLES))])
def list_consults(
    status: str | None = "open", current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """Admins: every question asked of an admin. Others: the questions they asked. Newest first."""
    where = ["TRUE" if current_user.role == "admin" else "c.requested_by = :uid"]
    params: dict = {"uid": str(current_user.id)}
    if status:
        where.append("c.status = :status")
        params["status"] = status
    rows = db.execute(
        text(
            f"""SELECT c.id, c.ticket_id, t.number AS ticket_number, t.summary AS ticket_summary, t.priority,
                       c.target_role, c.question, c.answer, c.status, c.created_at, c.answered_at,
                       c.requested_by, r.name AS requested_by_name, r.role AS requested_by_role
                  FROM ticket_consults c JOIN tickets t ON t.id = c.ticket_id
                  JOIN users r ON r.id = c.requested_by
                 WHERE {' AND '.join(where)} ORDER BY c.created_at DESC"""
        ),
        params,
    ).mappings().all()
    return [dict(r) for r in rows]


@router.get("/{ticket_id}")
def get_ticket(ticket_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _detail(db, ticket_id, current_user)


# ---------- update (status / priority / assignee) ----------

class UpdateTicketRequest(BaseModel):
    status: str | None = None
    priority: str | None = None
    assignee_id: str | None = None
    note: str | None = None
    resolution: str | None = None


@router.patch("/{ticket_id}")
def update_ticket(
    ticket_id: str, req: UpdateTicketRequest, background: BackgroundTasks,
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    if current_user.role not in STAFF_ROLES:
        raise HTTPException(403, "Only IT support, HR or an admin can update tickets")
    ticket = _load_ticket(db, ticket_id, current_user)
    if not _can_manage(ticket, current_user):
        raise HTTPException(403, "This ticket belongs to another team. You can answer their question, but not change it.")
    if req.status is not None and req.status not in VALID_STATUSES:
        raise HTTPException(400, f"status must be one of {VALID_STATUSES}")
    if req.priority is not None and req.priority not in VALID_PRIORITIES:
        raise HTTPException(400, f"priority must be one of {VALID_PRIORITIES}")

    sets: list[str] = []
    params: dict = {"id": ticket_id}
    requester = str(ticket["user_id"])
    number = ticket["number"]

    if req.status is not None and req.status != ticket["status"]:
        sets.append("status = :status")
        params["status"] = req.status
        if req.status != "waiting":
            sets.append("waiting_on = NULL")
        if req.status == "resolved":
            resolution = _clean(req.resolution or req.note, "what fixed the problem, so the employee knows")
            sets += ["resolved_at = now()", "resolution = :resolution"]
            params["resolution"] = resolution
            _event(db, ticket_id, current_user, "resolved", resolution)
            background.add_task(
                notify, requester, "ticket_resolved", f"Your ticket {number} is resolved",
                f"{current_user.name} resolved it: {resolution}\nNot fixed? Reply on the ticket and it will reopen.",
                _link(ticket_id), True,
            )
            _tell_followers(db, ticket, background, f"{number}, which you follow, is resolved",
                            f"{current_user.name} resolved it: {resolution}", exclude=str(current_user.id))
        elif req.status == "closed":
            sets.append("resolved_at = COALESCE(resolved_at, now())")
            _event(db, ticket_id, current_user, "status_change", req.note or "Ticket closed.",
                   audit_note="Ticket closed.")
        else:
            if ticket["status"] in FINISHED:
                sets += ["resolved_at = NULL"]
            _event(db, ticket_id, current_user, "status_change", req.note or f"Status changed to {req.status.replace('_', ' ')}.",
                   audit_note=f"Status changed to {req.status.replace('_', ' ')}.")
            if req.status == "in_progress":
                background.add_task(
                    notify, requester, "ticket_update", f"{current_user.name} is working on {number}",
                    f"{current_user.name} from {TEAM_LABEL.get(current_user.role, 'support')} has started on your ticket.",
                    _link(ticket_id), False, False,
                )
    elif req.note:
        _event(db, ticket_id, current_user, "note", _clean(req.note, "a note"), internal=True)

    if req.priority is not None and req.priority != ticket["priority"]:
        # A new priority restarts the deadline from now, with the new priority's time.
        hours = SLA_HOURS[req.priority]
        sets += ["priority = :priority", "due_at = now() + make_interval(hours => :due_hours)"]
        params["priority"] = req.priority
        params["due_hours"] = hours
        _event(db, ticket_id, current_user, "priority_change",
               f"Priority changed from {ticket['priority']} to {req.priority}. "
               f"The deadline restarts: {_duration(hours)} from now.", internal=True)

    if req.assignee_id is not None and req.assignee_id != str(ticket.get("assignee_id")):
        assignee = db.execute(
            text("SELECT id, name, role FROM users WHERE id = :id AND is_active"), {"id": req.assignee_id}
        ).mappings().first()
        if not assignee or assignee["role"] not in (team_for(ticket["category"]), "admin"):
            raise HTTPException(400, f"Assign it to someone in {TEAM_LABEL[team_for(ticket['category'])]} (or an admin).")
        sets.append("assignee_id = :assignee_id")
        params["assignee_id"] = req.assignee_id
        _event(db, ticket_id, current_user, "assigned", f"Assigned to {assignee['name']}.")
        if str(assignee["id"]) != str(current_user.id):
            background.add_task(
                notify, str(assignee["id"]), "ticket_assigned", f"{current_user.name} gave you ticket {number}",
                ticket["summary"][:240], _link(ticket_id), ticket["priority"] in ("urgent", "high"),
            )

    if sets:
        db.execute(text(f"UPDATE tickets SET {', '.join(sets)} WHERE id = :id"), params)
    db.commit()
    return _detail(db, ticket_id, current_user)


@router.post("/{ticket_id}/claim")
def claim_ticket(
    ticket_id: str, background: BackgroundTasks,
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """'Take it': assign the ticket to me and start working on it."""
    ticket = _load_ticket(db, ticket_id, current_user)
    if current_user.role not in STAFF_ROLES or not _can_manage(ticket, current_user):
        raise HTTPException(403, "Only the team that owns this ticket can take it")
    if ticket["status"] in FINISHED:
        raise HTTPException(409, "This ticket is already finished")
    db.execute(
        text("""UPDATE tickets SET assignee_id = :me,
                   status = CASE WHEN status = 'open' THEN 'in_progress' ELSE status END
                 WHERE id = :id"""),
        {"me": str(current_user.id), "id": ticket_id},
    )
    _event(db, ticket_id, current_user, "assigned", f"{current_user.name} took this ticket.")
    db.commit()
    background.add_task(
        notify, str(ticket["user_id"]), "ticket_update", f"{current_user.name} is working on {ticket['number']}",
        f"{current_user.name} from {TEAM_LABEL.get(current_user.role, 'support')} has picked up your ticket.",
        _link(ticket_id), False, False,
    )
    return _detail(db, ticket_id, current_user)


# ---------- followers (CC) ----------

@router.get("/{ticket_id}/followers/candidates")
def follower_candidates(
    ticket_id: str, q: str = Query("", max_length=80),
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """Colleagues whose name matches `q` (2+ characters), to add as followers: active people only,
    not the requester or anyone already following. Name, department and job title (no emails).
    Only for whoever may add followers to this ticket."""
    ticket = _load_ticket(db, ticket_id, current_user)
    if not _can_add_followers(ticket, current_user):
        raise HTTPException(403, "Only the person who raised this ticket or the team working on it can add people")
    term = q.strip()
    if len(term) < 2:
        return []
    pattern = "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    rows = db.execute(
        text("""SELECT id, name, department, title FROM users
                 WHERE is_active AND id <> :requester AND name ILIKE :pattern
                   AND id NOT IN (SELECT user_id FROM ticket_cc WHERE ticket_id = :t)
                 ORDER BY name LIMIT 8"""),
        {"requester": str(ticket["user_id"]), "pattern": pattern, "t": ticket_id},
    ).mappings().all()
    return [dict(r) for r in rows]


class FollowerRequest(BaseModel):
    user_id: UUID


@router.post("/{ticket_id}/followers")
def add_follower(
    ticket_id: str, req: FollowerRequest, background: BackgroundTasks,
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """Adds a colleague who can then read the ticket (not the staff-only notes) and gets a bell
    notification on the team's updates. Up to 10 per ticket; not on HR tickets."""
    ticket = _load_ticket(db, ticket_id, current_user)
    if ticket["category"] == "HR":
        raise HTTPException(400, "HR tickets are private to you and HR, so nobody else can be added.")
    if not _can_add_followers(ticket, current_user):
        raise HTTPException(403, "Only the person who raised this ticket or the team working on it can add people")
    person = db.execute(text("SELECT id, name FROM users WHERE id = :id AND is_active"),
                        {"id": str(req.user_id)}).mappings().first()
    if not person:
        raise HTTPException(404, "Person not found")
    if str(person["id"]) == str(ticket["user_id"]):
        raise HTTPException(400, f"{person['name']} raised this ticket, so they already get every update.")
    count = db.execute(text("SELECT count(*) FROM ticket_cc WHERE ticket_id = :t"), {"t": ticket_id}).scalar_one()
    if count >= MAX_FOLLOWERS:
        raise HTTPException(400, f"A ticket can have up to {MAX_FOLLOWERS} people following it.")
    added = db.execute(
        text("""INSERT INTO ticket_cc (ticket_id, user_id, added_by, added_by_name)
                VALUES (:t, :u, :by, :by_name) ON CONFLICT (ticket_id, user_id) DO NOTHING"""),
        {"t": ticket_id, "u": str(person["id"]), "by": str(current_user.id), "by_name": current_user.name},
    ).rowcount
    if not added:
        raise HTTPException(409, f"{person['name']} is already following this ticket.")
    _event(db, ticket_id, current_user, "follower_added", f"{current_user.name} added {person['name']} to follow this ticket.")
    db.commit()
    background.add_task(
        notify, str(person["id"]), "ticket_followed", f"{current_user.name} added you to ticket {ticket['number']}",
        f"You can follow it on the Tickets page (Following): \"{ticket['summary'][:200]}\"",
        _link(ticket_id), False, False,
    )
    return _detail(db, ticket_id, current_user)


@router.delete("/{ticket_id}/followers/{user_id}")
def remove_follower(
    ticket_id: str, user_id: UUID,
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """A follower stops following; the requester or the team can remove anyone. Returns the
    ticket, or `{"stopped_following": true}` when the person can no longer see it."""
    ticket = _load_ticket(db, ticket_id, current_user)
    myself = str(user_id) == str(current_user.id)
    if not myself and not (str(ticket["user_id"]) == str(current_user.id) or _can_manage(ticket, current_user)):
        raise HTTPException(403, "Only the person who raised this ticket or the team working on it can remove people")
    name = db.execute(text("SELECT name FROM users WHERE id = :id"), {"id": str(user_id)}).scalar()
    removed = db.execute(text("DELETE FROM ticket_cc WHERE ticket_id = :t AND user_id = :u"),
                         {"t": ticket_id, "u": str(user_id)}).rowcount
    if not removed:
        raise HTTPException(404, "They aren't following this ticket")
    _event(db, ticket_id, current_user, "follower_removed",
           f"{current_user.name} stopped following this ticket." if myself
           else f"{current_user.name} removed {name} from the people following this ticket.")
    db.commit()
    try:
        return _detail(db, ticket_id, current_user)
    except HTTPException as exc:
        if exc.status_code == 404:
            return {"stopped_following": True}
        raise


# ---------- deadline: extend it ----------

MAX_EXTENSION_HOURS = 2160  # 90 days at a time


class ExtendRequest(BaseModel):
    hours: int
    reason: str


@router.post("/{ticket_id}/extend")
def extend_deadline(
    ticket_id: str, req: ExtendRequest, background: BackgroundTasks,
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """The team working the ticket (or an admin) gives it more time: the deadline moves later by
    `hours` (1 to 2160), with a reason. The employee sees the reason in the ticket's history and
    gets a bell notification. The new deadline must be in the future."""
    ticket = _load_ticket(db, ticket_id, current_user)
    if current_user.role not in STAFF_ROLES or not _can_manage(ticket, current_user):
        raise HTTPException(403, "Only the team working on this ticket can extend its deadline")
    if ticket["status"] in FINISHED:
        raise HTTPException(409, "This ticket is already finished")
    if not 1 <= req.hours <= MAX_EXTENSION_HOURS:
        raise HTTPException(400, f"Extend by 1 hour to {MAX_EXTENSION_HOURS // 24} days at a time.")
    reason = _clean(req.reason, "why it needs more time (the employee will see this)")

    new_due = _sla(ticket)["due_at"] + timedelta(hours=req.hours)
    if new_due <= datetime.now(timezone.utc):
        raise HTTPException(400, "The new deadline would still be in the past. Please add more time.")
    db.execute(text("UPDATE tickets SET due_at = :due WHERE id = :id"), {"due": new_due, "id": ticket_id})
    more = _duration(req.hours)
    _event(db, ticket_id, current_user, "deadline_extended", f"Deadline extended by {more}. Reason: {reason}")
    db.commit()
    if str(ticket["user_id"]) != str(current_user.id):
        background.add_task(
            notify, str(ticket["user_id"]), "ticket_update", f"{ticket['number']} needs a little more time",
            f"{current_user.name} extended the deadline by {more}. Reason: {reason}"[:600],
            _link(ticket_id), False, False,
        )
    _tell_followers(db, ticket, background, f"{ticket['number']}, which you follow, needs a little more time",
                    f"{current_user.name} extended the deadline by {more}. Reason: {reason}", exclude=str(current_user.id))
    return _detail(db, ticket_id, current_user)


# ---------- can't sign in: IT support issues a temporary HelpDesk password ----------

def _context(ticket: dict) -> dict:
    ctx = ticket.get("context") or {}
    if isinstance(ctx, str):
        try:
            ctx = json.loads(ctx)
        except ValueError:
            ctx = {}
    return ctx if isinstance(ctx, dict) else {}


@router.post("/{ticket_id}/temporary-password")
def issue_temporary_password(
    ticket_id: str, background: BackgroundTasks,
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """For a "can't sign in" ticket from the sign-in page (Forgot password? -> "I can't open my
    email", app/routers/forgot_password.py): once IT support has confirmed it's really the person,
    this gives them a temporary HelpDesk password (valid 15 minutes, must be changed at sign-in).
    It's returned ONCE, here, for IT support to pass on; it's never stored or written on the ticket.
    Other passwords (Outlook, Teams, Windows, Git...) are reset in those systems, not here."""
    if current_user.role not in ("it_support", "admin"):
        raise HTTPException(403, "Only IT support or an admin can reset a password")
    ticket = _load_ticket(db, ticket_id, current_user)
    if not _can_manage(ticket, current_user):
        raise HTTPException(403, "Only the team that owns this ticket can reset the password")
    if _context(ticket).get("kind") != "helpdesk_password":
        raise HTTPException(400, "This ticket isn't about a HelpDesk password")
    if ticket["status"] in FINISHED:
        raise HTTPException(409, "This ticket is already finished")
    requester = str(ticket["user_id"])
    if requester == str(current_user.id):
        raise HTTPException(400, "Someone else in IT support has to reset your own password")

    issued = it_system.issue_temporary_password(requester, str(current_user.id), "it_support", {"ticket": ticket["number"]})
    _event(db, ticket_id, current_user, "internal_note",
           f"{current_user.name} confirmed the employee's identity and issued a temporary HelpDesk password "
           "(valid 15 minutes, must be changed at sign-in). The password itself is not recorded.", internal=True)
    _event(db, ticket_id, current_user, "message",
           f"{current_user.name} has reset your HelpDesk password and will give you a temporary password directly. "
           "It works for 15 minutes, and you'll choose your own new password when you sign in.")
    db.execute(text("UPDATE tickets SET status = CASE WHEN status = 'open' THEN 'in_progress' ELSE status END, "
                    "assignee_id = COALESCE(assignee_id, :me) WHERE id = :id"),
               {"me": str(current_user.id), "id": ticket_id})
    db.commit()
    background.add_task(
        notify, requester, "password_reset", "Your HelpDesk password was reset by IT support",
        f"{current_user.name} from IT support reset your HelpDesk password and will give you a temporary "
        "password directly. It works for 15 minutes and must be changed when you sign in. If you didn't ask "
        "for this, tell IT support right away.",
        _link(ticket_id), True,
    )
    return {
        "temporary_password": issued["temporary_password"],
        "expires_at": issued["expires_at"].isoformat(),
        "ticket": _detail(db, ticket_id, current_user),
    }


# ---------- messages: staff <-> employee ----------

class MessageRequest(BaseModel):
    body: str
    # 'reply' (employee sees it), 'question' (employee sees it and the ticket waits for their
    # answer), 'internal' (staff only). Employees can only 'reply'.
    kind: str = "reply"


@router.post("/{ticket_id}/messages")
def post_message(
    ticket_id: str, req: MessageRequest, background: BackgroundTasks,
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    ticket = _load_ticket(db, ticket_id, current_user)
    body = _clean(req.body, "a message")
    _post_message(db, ticket_id, ticket, current_user, body, req.kind, background)
    db.commit()
    return _detail(db, ticket_id, current_user)


def _post_message(
    db: Session, ticket_id: str, ticket: dict, current_user: User, body: str, kind: str,
    background: BackgroundTasks, files_note: str = "",
) -> str:
    """Adds a message to the ticket (staff: reply / question / internal note; the employee: a
    reply, which answers a question or reopens a finished ticket), moves the ticket on and
    notifies whoever should know. Returns the message's event id. Every check that can refuse runs
    before anything is written. Doesn't commit. `files_note` (e.g. "Attached: screenshot.png") is
    added to the notification only."""
    number, requester = ticket["number"], str(ticket["user_id"])
    is_requester = requester == str(current_user.id)
    bell_text = f"{body[:480]}\n{files_note}"[:600] if files_note else body[:600]

    if _can_manage(ticket, current_user):
        if kind not in ("reply", "question", "internal"):
            raise HTTPException(400, "kind must be reply, question or internal")
        if kind == "internal":
            return _event(db, ticket_id, current_user, "internal_note", body, internal=True)
        if ticket["status"] in FINISHED:
            raise HTTPException(409, "This ticket is finished. Change its status first to keep working on it.")
        sets = ["assignee_id = COALESCE(assignee_id, :me)"]
        if kind == "question":
            sets += ["status = 'waiting'", "waiting_on = 'employee'"]
        elif ticket["status"] == "open":
            sets.append("status = 'in_progress'")
        db.execute(text(f"UPDATE tickets SET {', '.join(sets)} WHERE id = :id"), {"id": ticket_id, "me": str(current_user.id)})
        event_id = _event(db, ticket_id, current_user, "question" if kind == "question" else "message", body)
        if not is_requester:
            title = (f"{current_user.name} needs more information on {number}" if kind == "question"
                     else f"{current_user.name} replied on {number}")
            background.add_task(notify, requester, "ticket_message", title, bell_text, _link(ticket_id), True)
        _tell_followers(db, ticket, background, f"{current_user.name} replied on {number}, which you follow",
                        bell_text, exclude=str(current_user.id))
        return event_id

    if not is_requester:
        raise HTTPException(403, "Only the person who raised this ticket or the team working on it can post here")

    # The employee replying on their own ticket.
    reopened = ticket["status"] in FINISHED
    if reopened:
        db.execute(
            text("""UPDATE tickets SET status = CASE WHEN assignee_id IS NULL THEN 'open' ELSE 'in_progress' END,
                       waiting_on = NULL, resolved_at = NULL WHERE id = :id"""),
            {"id": ticket_id},
        )
        _event(db, ticket_id, current_user, "reopened", "The employee says it isn't fixed, so the ticket reopened.")
    elif ticket.get("waiting_on") == "employee":
        # Their answer is in. If staff also asked another team, the ticket now waits on that team.
        other = db.execute(
            text("""SELECT target_role FROM ticket_consults WHERE ticket_id = :id AND status = 'open'
                    ORDER BY created_at DESC LIMIT 1"""),
            {"id": ticket_id},
        ).scalar()
        db.execute(
            text("UPDATE tickets SET status = :status, waiting_on = :on WHERE id = :id"),
            {"id": ticket_id, "status": "waiting" if other else "in_progress", "on": other},
        )
    event_id = _event(db, ticket_id, current_user, "employee_reply", body)

    title = (f"{current_user.name} reopened {number}" if reopened else f"{current_user.name} replied on {number}")
    if ticket.get("assignee_id"):
        background.add_task(notify, str(ticket["assignee_id"]), "ticket_message", title, bell_text, _link(ticket_id), reopened)
    else:
        background.add_task(notify_role, team_for(ticket["category"]), "ticket_message", title, bell_text, _link(ticket_id), reopened)
    if reopened:
        _tell_followers(db, ticket, background, f"{number}, which you follow, was reopened",
                        f"{current_user.name} says it isn't fixed yet.", exclude=str(current_user.id))
    return event_id


# ---------- files (attachments) ----------

@router.post("/{ticket_id}/attachments")
def post_files(
    ticket_id: str, background: BackgroundTasks,
    files: list[UploadFile] = File(...),
    body: str = Form(""),
    kind: str = Form("reply"),
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """A message with up to 5 files (multipart form: `files`, optional `body`, `kind` as for
    /messages). Same rules as posting a message; every file is checked before anything is saved,
    and the message and its files are saved together or not at all."""
    ticket = _load_ticket(db, ticket_id, current_user)
    if not files:
        raise HTTPException(400, "Please choose a file to attach.")
    if len(files) > ticket_files.MAX_FILES_PER_MESSAGE:
        raise HTTPException(400, f"You can attach up to {ticket_files.MAX_FILES_PER_MESSAGE} files at a time.")
    checked = []
    for upload in files:
        data = upload.file.read(ticket_files.MAX_FILE_BYTES + 1)
        name, content_type = ticket_files.check_file(upload.filename, data)
        checked.append((name, content_type, data))

    names = [c[0] for c in checked]
    message = body.strip() or ("Shared a file." if len(checked) == 1 else f"Shared {len(checked)} files.")
    message = _clean(message, "a message")
    event_id = _post_message(db, ticket_id, ticket, current_user, message, kind, background,
                             files_note=f"Attached: {', '.join(names)}"[:240])
    for name, content_type, data in checked:
        db.execute(
            text(
                """INSERT INTO ticket_attachments
                       (ticket_id, event_id, uploaded_by, uploaded_by_name, filename, content_type, size_bytes, data)
                   VALUES (:tid, :eid, :uid, :uname, :name, :ctype, :size, :data)"""
            ),
            {"tid": ticket_id, "eid": event_id, "uid": str(current_user.id), "uname": current_user.name,
             "name": name, "ctype": content_type, "size": len(data), "data": data},
        )
    db.commit()
    return _detail(db, ticket_id, current_user)


def _load_attachment(db: Session, ticket: dict, attachment_id: UUID, user: User, with_data: bool = False) -> dict:
    """A file on a ticket this person can already see (see _load_ticket). A file on a staff-only
    note is 'not found' for the employee, exactly like the note itself."""
    row = db.execute(
        text(
            f"""SELECT a.id, a.filename, a.content_type, a.size_bytes, a.uploaded_by, e.visibility
                       {', a.data' if with_data else ''}
                  FROM ticket_attachments a JOIN ticket_events e ON e.id = a.event_id
                 WHERE a.id = :aid AND a.ticket_id = :tid"""
        ),
        {"aid": str(attachment_id), "tid": str(ticket["id"])},
    ).mappings().first()
    if not row or (row["visibility"] == "internal" and not _staff_view(ticket, user)):
        raise HTTPException(404, "File not found")
    return dict(row)


@router.get("/{ticket_id}/attachments/{attachment_id}")
def download_file(
    ticket_id: str, attachment_id: UUID,
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """The file itself, always as a download (never opened as a page), with the type the server
    checked when it was added."""
    ticket = _load_ticket(db, ticket_id, current_user)
    attachment = _load_attachment(db, ticket, attachment_id, current_user, with_data=True)
    name = attachment["filename"]
    plain = "".join(ch for ch in name if ch.isascii() and ch.isprintable() and ch not in '"\\') or "file"
    return Response(
        content=bytes(attachment["data"]),
        media_type=attachment["content_type"],
        headers={"Content-Disposition": f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name, safe='')}"},
    )


@router.delete("/{ticket_id}/attachments/{attachment_id}")
def remove_file(
    ticket_id: str, attachment_id: UUID,
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """The person who added the file, or an admin, removes it. The file is deleted; the ticket's
    history notes that it was removed (with the same visibility as the message it was on)."""
    ticket = _load_ticket(db, ticket_id, current_user)
    attachment = _load_attachment(db, ticket, attachment_id, current_user)
    if current_user.role != "admin" and str(attachment["uploaded_by"]) != str(current_user.id):
        raise HTTPException(403, "Only the person who added this file, or an admin, can remove it.")
    db.execute(text("DELETE FROM ticket_attachments WHERE id = :aid"), {"aid": str(attachment_id)})
    _event(db, ticket_id, current_user, "attachment_removed", f"Removed the file “{attachment['filename']}”.",
           internal=attachment["visibility"] == "internal")
    db.commit()
    return _detail(db, ticket_id, current_user)


# ---------- consults: asking another team for help ----------

class ConsultRequest(BaseModel):
    target_role: str
    question: str


@router.post("/{ticket_id}/consult")
def ask_team(
    ticket_id: str, req: ConsultRequest, background: BackgroundTasks,
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """Ask an admin a question about this ticket (e.g. a licence purchase, an exception). The
    employee doesn't see the question."""
    ticket = _load_ticket(db, ticket_id, current_user)
    if not _can_manage(ticket, current_user):
        raise HTTPException(403, "Only the team working on this ticket can ask for help on it")
    if req.target_role != "admin" or current_user.role == "admin":
        raise HTTPException(400, "IT support and HR can ask an admin for help")
    question = _clean(req.question, "your question")
    if ticket["status"] in FINISHED:
        raise HTTPException(409, "This ticket is finished")

    db.execute(
        text("""INSERT INTO ticket_consults (ticket_id, requested_by, target_role, question)
                VALUES (:id, :me, :role, :q)"""),
        {"id": ticket_id, "me": str(current_user.id), "role": req.target_role, "q": question},
    )
    team = TEAM_LABEL[req.target_role]
    _event(db, ticket_id, current_user, "consult_asked", f"Asked {team}: {question}", internal=True,
           audit_note=f"Asked {team} for help.")
    # A question to the employee stays the visible "waiting on" (it's their turn to act); the
    # ticket moves to waiting on this team once they answer (see post_message).
    if ticket.get("waiting_on") == "employee":
        db.execute(text("UPDATE tickets SET assignee_id = COALESCE(assignee_id, :me) WHERE id = :id"),
                   {"id": ticket_id, "me": str(current_user.id)})
    else:
        db.execute(
            text("UPDATE tickets SET status = 'waiting', waiting_on = :role, assignee_id = COALESCE(assignee_id, :me) WHERE id = :id"),
            {"id": ticket_id, "role": req.target_role, "me": str(current_user.id)},
        )
        _event(db, ticket_id, "System", "status_change", f"Waiting on {team}.")
    db.commit()
    background.add_task(
        notify_role, req.target_role, "ticket_consult",
        f"{current_user.name} ({TEAM_LABEL.get(current_user.role, current_user.role)}) needs your help on {ticket['number']}",
        question[:600], _link(ticket_id), ticket["priority"] in ("urgent", "high"), None, str(current_user.id),
    )
    return _detail(db, ticket_id, current_user)


class AnswerRequest(BaseModel):
    answer: str


@router.post("/{ticket_id}/consults/{consult_id}/answer")
def answer_team(
    ticket_id: str, consult_id: str, req: AnswerRequest, background: BackgroundTasks,
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    ticket = _load_ticket(db, ticket_id, current_user)
    consult = db.execute(
        text("SELECT id, target_role, requested_by, status, question FROM ticket_consults WHERE id = :cid AND ticket_id = :tid"),
        {"cid": consult_id, "tid": ticket_id},
    ).mappings().first()
    if not consult:
        raise HTTPException(404, "Question not found")
    if current_user.role != "admin":
        raise HTTPException(403, "Only an admin can answer this question")
    if consult["status"] != "open":
        raise HTTPException(409, "Someone has already answered this question")
    answer = _clean(req.answer, "your answer")

    db.execute(
        text("""UPDATE ticket_consults SET answer = :a, answered_by = :me, status = 'answered', answered_at = now()
                WHERE id = :cid"""),
        {"a": answer, "me": str(current_user.id), "cid": consult_id},
    )
    _event(db, ticket_id, current_user, "consult_answered",
           f"{TEAM_LABEL.get(current_user.role, current_user.role)} answered: {answer}", internal=True)
    still_open = db.execute(
        text("SELECT count(*) FROM ticket_consults WHERE ticket_id = :tid AND status = 'open'"), {"tid": ticket_id}
    ).scalar_one()
    if not still_open and ticket["status"] == "waiting" and ticket.get("waiting_on") == "admin":
        db.execute(text("UPDATE tickets SET status = 'in_progress', waiting_on = NULL WHERE id = :id"), {"id": ticket_id})
        _event(db, ticket_id, "System", "status_change", "Back in progress.")
    db.commit()
    background.add_task(
        notify, str(consult["requested_by"]), "ticket_consult_answered",
        f"{current_user.name} answered your question on {ticket['number']}", answer[:600], _link(ticket_id), False,
    )
    return _detail(db, ticket_id, current_user)
