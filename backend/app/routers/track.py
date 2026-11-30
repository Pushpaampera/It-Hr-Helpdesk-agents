"""GET /api/track: everything I asked for, in one list, for the My requests page (every role).

Operator, 2026-11-28: track tickets, access requests and leave together, each with simple status
steps and a dated timeline, like Request Hub. Private HR cases stay on Talk to HR (confidential).

Only the signed-in person's own requests. A ticket's timeline uses only the events the employee
already sees on the ticket (visibility 'public'), never internal notes or questions to an admin.
Each item:
  kind ('ticket' | 'access' | 'leave'), id, title, ref, created_at, updated_at,
  state ('open' | 'done' | 'declined'), status_label,
  steps [{label, state: 'done' | 'current' | 'todo' | 'failed'}], timeline [{at, text}],
  link (tickets: the ticket page), access (access requests: the My requests row, for resubmitting).
"""
import re

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models.user import User
from app.routers.approvals import my_requests as my_access_requests

router = APIRouter(prefix="/api/track", tags=["track"])

AGENT_ACTORS = {"tess": "the Ticket Agent (AI)"}
TEAM = {"HR": "HR", "IT": "IT support", "General": "IT support"}
# Ticket events the employee sees that don't belong in a progress timeline.
SKIP_EVENTS = {"follower_added", "follower_removed", "attachment_removed"}
LEAVE_LABEL = {"annual": "Annual leave", "sick": "Sick leave", "casual": "Casual leave", "parental": "Parental leave"}


def _short(value: str | None, limit: int = 140) -> str:
    value = re.sub(r"\s+", " ", value or "").strip()
    return value if len(value) <= limit else f"{value[:limit].rstrip()}…"


def _iso(value) -> str | None:
    return value.isoformat() if value else None


def _steps(labels: list[str], reached: int, failed: bool = False) -> list[dict]:
    """`reached`: index of the current step (len(labels) = all done). `failed`: the last step is a no."""
    out = []
    for i, label in enumerate(labels):
        if i < reached:
            state = "done"
        elif i == reached:
            state = "current"
        else:
            state = "todo"
        out.append({"label": label, "state": state})
    if failed:
        out[-1]["state"] = "failed"
    return out


def _ticket_question(summary: str) -> str:
    match = re.search(r'"([^"]+)"', summary or "")
    return _short(match.group(1) if match else summary, 90)


def _ticket_event_text(e: dict, me: str) -> str | None:
    who = AGENT_ACTORS.get(e["actor"], e["actor"])
    mine = e["actor"] == me
    kind, note = e["type"], _short(e["note"])
    if kind in SKIP_EVENTS:
        return None
    if kind == "created":
        return "Ticket raised by the Ticket Agent (AI)" if e["actor"] in AGENT_ACTORS else f"Ticket raised by {who}"
    if kind == "question":
        return f"{who} asked you a question: {note}" if note else f"{who} asked you a question"
    if kind == "message":
        return f"{who} replied: {note}" if note else f"{who} replied"
    if kind == "employee_reply":
        return "You replied" if mine else f"{who} replied"
    if kind == "resolved":
        return f"Solved by {who}: {note}" if note else f"Solved by {who}"
    if kind == "reopened":
        return "You reopened it" if mine else f"Reopened by {who}"
    return note or None


def _tickets(db: Session, user: User) -> list[dict]:
    rows = db.execute(
        text("""SELECT t.id, t.number, t.category, t.status, t.summary, t.waiting_on, t.created_at, t.resolved_at,
                       a.name AS assignee_name
                  FROM tickets t LEFT JOIN users a ON a.id = t.assignee_id
                 WHERE t.user_id = :me ORDER BY t.created_at DESC"""),
        {"me": str(user.id)},
    ).mappings().all()
    if not rows:
        return []
    events = db.execute(
        text("""SELECT ticket_id, actor, type, note, created_at FROM ticket_events
                 WHERE ticket_id = ANY(CAST(:ids AS uuid[])) AND visibility = 'public'
                 ORDER BY created_at, type <> 'created'"""),  # "raised" first when steps share a time
        {"ids": [str(r["id"]) for r in rows]},
    ).mappings().all()
    by_ticket: dict[str, list] = {}
    for e in events:
        by_ticket.setdefault(str(e["ticket_id"]), []).append(dict(e))

    items = []
    for t in rows:
        team = TEAM.get(t["category"], "IT support")
        status = t["status"]
        if status in ("resolved", "closed"):
            reached, label, state = 4, "Solved" if status == "resolved" else "Closed", "done"
        elif status == "waiting" and t["waiting_on"] == "employee":
            reached, label, state = 2, "Waiting for your answer", "open"
        elif status in ("in_progress", "waiting"):
            reached, label, state = 2, f"{t['assignee_name']} is on it" if t["assignee_name"] else f"With {team}", "open"
        else:  # open: with the team (assigned or not), nobody started yet
            reached, label, state = 1, f"With {team}", "open"
        timeline, last_type = [], None
        for e in by_ticket.get(str(t["id"]), []):
            if line := _ticket_event_text(e, user.name):
                entry = {"at": e["created_at"].isoformat(), "text": line}
                # Several hand-overs in a row: only where it ended up matters to the employee.
                if e["type"] == "assigned" and last_type == "assigned":
                    timeline[-1] = entry
                else:
                    timeline.append(entry)
                last_type = e["type"]
        items.append({
            "kind": "ticket", "id": str(t["id"]), "title": _ticket_question(t["summary"]), "ref": t["number"],
            "created_at": t["created_at"].isoformat(),
            "updated_at": timeline[-1]["at"] if timeline else t["created_at"].isoformat(),
            "state": state, "status_label": label,
            "steps": _steps(["Raised", f"With {team}", "In progress", "Solved"], reached),
            "timeline": timeline, "link": f"/app/tickets?ticket={t['id']}", "access": None,
        })
    return items


def _access(db: Session, user: User) -> list[dict]:
    rows = my_access_requests(current_user=user, db=db)
    if not rows:
        return []
    deciders = dict(db.execute(
        text("""SELECT DISTINCT ON (target_id) target_id, actor_name FROM audit_log
                 WHERE target_id = ANY(:ids) AND action IN ('approval_approved', 'approval_rejected')
                 ORDER BY target_id, ts DESC"""),
        {"ids": [str(r["id"]) for r in rows]},
    ).all())
    items = []
    for r in rows:
        payload = r["payload"] or {}
        system, level = payload.get("system") or "a system", payload.get("access_level") or "access"
        approver = r["approver_name"] or "an admin"
        decider = deciders.get(str(r["id"])) or approver
        timeline = [{"at": r["created_at"].isoformat(),
                     "text": (f"You sent it again (attempt {r['attempt']}): {level} access to {system}"
                              if r["resubmitted_from"] else f"You asked for {level} access to {system}")},
                    {"at": r["created_at"].isoformat(), "text": f"Sent to {approver} for approval"}]
        if r["status"] == "approved":
            reached, label, state, failed = 3, "Granted", "done", False
        elif r["status"] == "rejected":
            reached, label, state, failed = 3, "Not granted", "declined", True
        else:
            reached, label, state, failed = 1, f"With {approver}", "open", False
        if r["decided_at"]:
            verb = "Approved" if r["status"] == "approved" else "Not approved"
            timeline.append({"at": r["decided_at"].isoformat(),
                             "text": f"{verb} by {decider}" + (f": {_short(r['comment'])}" if r["comment"] else "")})
        if r["resubmitted"]:
            timeline.append({"at": timeline[-1]["at"], "text": "You sent it again with more detail (see the newer request)"})
        items.append({
            "kind": "access", "id": str(r["id"]), "title": f"{level.capitalize()} access to {system}", "ref": system,
            "created_at": r["created_at"].isoformat(), "updated_at": timeline[-1]["at"],
            "state": state, "status_label": label,
            # The last step says the outcome: "Granted", or "Not granted" when refused.
            "steps": _steps(["Asked", f"With {approver.split(' ')[0] if r['approver_name'] else 'an admin'}",
                             "Not granted" if failed else "Granted"], reached, failed),
            "timeline": timeline, "link": None,
            "access": {**r, "id": str(r["id"]), "created_at": _iso(r["created_at"]), "decided_at": _iso(r["decided_at"]),
                       "resubmitted_from": str(r["resubmitted_from"]) if r["resubmitted_from"] else None},
        })
    return items


def _leave(db: Session, user: User) -> list[dict]:
    rows = db.execute(
        text("""SELECT l.id, l.leave_type, l.start_date, l.end_date, l.days, l.status, l.created_at, l.decided_at,
                       l.decision_comment, d.name AS decided_by_name
                  FROM leave_requests l LEFT JOIN users d ON d.id = l.decided_by
                 WHERE l.user_id = :me ORDER BY l.created_at DESC"""),
        {"me": str(user.id)},
    ).mappings().all()
    items = []
    for lv in rows:
        kind = LEAVE_LABEL.get(lv["leave_type"], f"{lv['leave_type'].replace('_', ' ').capitalize()} leave")
        start, end = lv["start_date"], lv["end_date"]
        dates = start.strftime("%b %-d") if start == end else f"{start.strftime('%b %-d')} – {end.strftime('%b %-d')}"
        days = float(lv["days"])
        days_text = f"{days:g} day{'' if days == 1 else 's'}"
        timeline = [{"at": lv["created_at"].isoformat(), "text": f"You asked for {days_text} of {kind.lower()} ({dates})"},
                    {"at": lv["created_at"].isoformat(), "text": "Sent to HR for approval"}]
        if lv["status"] == "approved":
            reached, label, state, failed = 3, "Approved", "done", False
        elif lv["status"] == "rejected":
            reached, label, state, failed = 3, "Declined", "declined", True
        else:
            reached, label, state, failed = 1, "With HR", "open", False
        if lv["decided_at"] and lv["status"] in ("approved", "rejected"):
            verb = "Approved" if lv["status"] == "approved" else "Declined"
            by = lv["decided_by_name"] or "HR"
            timeline.append({"at": lv["decided_at"].isoformat(),
                             "text": f"{verb} by {by}" + (f": {_short(lv['decision_comment'])}" if lv["decision_comment"] else "")})
        items.append({
            "kind": "leave", "id": str(lv["id"]), "title": f"{kind}, {dates}", "ref": days_text,
            "created_at": lv["created_at"].isoformat(), "updated_at": timeline[-1]["at"],
            "state": state, "status_label": label,
            "steps": _steps(["Asked", "With HR", "Declined" if failed else "Approved"], reached, failed),
            "timeline": timeline, "link": None, "access": None,
        })
    return items


@router.get("")
def track_my_requests(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    items = _tickets(db, current_user) + _access(db, current_user) + _leave(db, current_user)
    # Still going first, then the most recent activity.
    items.sort(key=lambda i: i["updated_at"], reverse=True)
    items.sort(key=lambda i: i["state"] != "open")
    counts = {"open": sum(i["state"] == "open" for i in items), "finished": sum(i["state"] != "open" for i in items)}
    return {"items": items, "counts": counts}
