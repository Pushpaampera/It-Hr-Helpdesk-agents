"""Automatic follow-up on tickets nobody is moving (migration 0024, started by app/main.py).

Every few minutes (SLA_WATCH_INTERVAL_MINUTES) one check looks at every unfinished ticket:

1. **Halfway reminder** (once per deadline): half the priority's time is left and no staff member
   has touched the ticket for that long. Goes to the person working it: bell + desktop pop-up.
2. **Overdue reminders** (repeat): the deadline has passed and the ticket isn't resolved. The first
   one goes at the deadline (bell, pop-up and email); then another every REPEAT_HOURS for the
   priority (bell and pop-up), counted from the last reminder or the last staff action, whichever
   is later. They stop when the ticket is resolved, closed, waiting on the employee, or given a
   new deadline (an extension or a priority change).
3. **Escalation**: when ESCALATE_AFTER reminders in a row have gone with no staff action, every
   admin is told (bell, pop-up, email) and the employee hears that it has been flagged. Once per
   run of ignored reminders: if staff act and then go quiet again, it can happen again.

"Staff action" is anything a staff member (IT support, HR, admin) records on the ticket: a reply,
a question, a note, a status or priority change, taking it, an extension. The employee's own
messages and this check's reminders don't count.

Nobody assigned, or the assignee deactivated: the reminders go to the whole team for the ticket's
category (or the admins if the team is empty). Waiting on the employee: no reminders, the next
move is theirs.

Each reminder is a row in ticket_sla_alerts, so nothing is sent twice, a restart loses nothing,
and several copies of the app can't double up (a PostgreSQL lock lets one run the check at a
time). Tickets already overdue when the feature arrived, or when the demo data is reset, carry a
'baseline' row and stay quiet for that deadline (`mark_overdue_as_seen`).

The decision for one ticket is the pure function `decide`, so the rules can be tested with any
"now"; `run_once` applies it to the database and sends the notifications after saving."""
import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.agents.ticketing import DUE_SQL, FINISHED, OVERDUE_SQL, SLA_HOURS, TEAM_LABEL, team_for
from app.config import get_settings
from app.db import get_engine
from app.mock_apis import record_audit

log = logging.getLogger(__name__)

# After the deadline, how often the person working the ticket is reminded while nobody acts.
REPEAT_HOURS = {"urgent": 1, "high": 2, "medium": 4, "low": 12}
# Overdue reminders in a row, with no staff action, before the admins are told.
ESCALATE_AFTER = 3
STAFF_ROLES = ("it_support", "hr", "admin")
ACTOR = "HelpDesk"
# PostgreSQL advisory lock id: only one copy of the app runs the check at a time.
_LOCK_KEY = 7_241_024


@dataclass
class Ticket:
    id: str
    number: str
    category: str
    priority: str
    summary: str
    user_id: str
    due: datetime
    last_staff_action: datetime | None = None
    assignee_id: str | None = None
    assignee_name: str | None = None
    # (stage, created_at) of the reminders already sent for THIS deadline.
    alerts: list[tuple[str, datetime]] = field(default_factory=list)


@dataclass
class Step:
    stage: str              # 'halfway' | 'overdue' | 'escalated'
    reminder_no: int = 0    # overdue: 1 for the first reminder after the deadline, 2, 3...
    streak: int = 0         # overdue: reminders since staff last acted, this one included


def decide(t: Ticket, now: datetime) -> list[Step]:
    """What to send for one unfinished ticket right now (nothing, or one or two steps)."""
    stages = [stage for stage, _ in t.alerts]
    if "baseline" in stages:
        return []
    half = timedelta(hours=SLA_HOURS.get(t.priority, 24) / 2)
    acted = t.last_staff_action

    if now < t.due:
        if "halfway" in stages or now < t.due - half:
            return []
        if acted and now - acted < half:  # someone is working on it
            return []
        return [Step("halfway")]

    sent = sorted(at for stage, at in t.alerts if stage == "overdue")
    if sent:
        since = max(sent[-1], acted) if acted else sent[-1]
        if now - since < timedelta(hours=REPEAT_HOURS.get(t.priority, 4)):
            return []
    streak = sum(1 for at in sent if not acted or at > acted) + 1
    steps = [Step("overdue", reminder_no=len(sent) + 1, streak=streak)]
    already_escalated = any(stage == "escalated" and (not acted or at > acted) for stage, at in t.alerts)
    if streak >= ESCALATE_AFTER and not already_escalated:
        steps.append(Step("escalated", reminder_no=len(sent) + 1, streak=streak))
    return steps


def span(delta: timedelta) -> str:
    """'45 minutes', '3 hours', '2 days' (rounded, never below a minute)."""
    minutes = max(1, round(abs(delta).total_seconds() / 60))
    if minutes < 60:
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    hours = round(minutes / 60)
    if hours < 48:
        return f"{hours} hour{'s' if hours != 1 else ''}"
    days = round(hours / 24)
    return f"{days} days"


def every(priority: str) -> str:
    hours = REPEAT_HOURS.get(priority, 4)
    return "hour" if hours == 1 else f"{hours} hours"


# ---------------------------------------------------------------------------------- database
_TICKETS_SQL = f"""
SELECT t.id, t.number, t.category, t.priority, t.summary, t.user_id, t.assignee_id,
       a.name AS assignee_name, a.is_active AS assignee_active, a.role AS assignee_role,
       {DUE_SQL} AS due,
       (SELECT max(e.created_at) FROM ticket_events e JOIN users su ON su.id = e.author_id
         WHERE e.ticket_id = t.id AND su.role IN ('it_support', 'hr', 'admin')
           AND e.author_id <> t.user_id) AS last_staff_action
  FROM tickets t
  LEFT JOIN users a ON a.id = t.assignee_id
 WHERE t.status NOT IN ({", ".join(f"'{s}'" for s in FINISHED)})
   AND t.waiting_on IS DISTINCT FROM 'employee'
"""


def _load(conn: Connection, ticket_ids: list[str] | None) -> list[Ticket]:
    sql, params = _TICKETS_SQL, {}
    if ticket_ids is not None:
        sql += " AND t.id = ANY(CAST(:ids AS uuid[]))"
        params["ids"] = ticket_ids
    rows = conn.execute(text(sql), params).mappings().all()
    if not rows:
        return []
    alerts: dict[str, list[tuple[str, datetime, datetime]]] = {}
    for a in conn.execute(
        text("""SELECT ticket_id, stage, due_at, created_at FROM ticket_sla_alerts
                 WHERE ticket_id = ANY(CAST(:ids AS uuid[]))"""),
        {"ids": [str(r["id"]) for r in rows]},
    ).mappings():
        alerts.setdefault(str(a["ticket_id"]), []).append((a["stage"], a["due_at"], a["created_at"]))

    tickets = []
    for r in rows:
        usable = r["assignee_id"] and r["assignee_active"] and r["assignee_role"] in STAFF_ROLES
        tickets.append(Ticket(
            id=str(r["id"]), number=r["number"], category=r["category"], priority=r["priority"],
            summary=r["summary"] or "", user_id=str(r["user_id"]), due=r["due"],
            last_staff_action=r["last_staff_action"],
            assignee_id=str(r["assignee_id"]) if usable else None,
            assignee_name=r["assignee_name"] if usable else None,
            alerts=[(stage, created) for stage, due_at, created in alerts.get(str(r["id"]), []) if due_at == r["due"]],
        ))
    return tickets


def _active_ids(conn: Connection, role: str) -> list[str]:
    return [str(x) for x in conn.execute(
        text("SELECT id FROM users WHERE role = :r AND is_active ORDER BY name"), {"r": role}).scalars()]


def _workers(conn: Connection, t: Ticket) -> tuple[list[str], str]:
    """Who gets the reminders, and how to name them on the ticket's history."""
    if t.assignee_id:
        return [t.assignee_id], t.assignee_name or "the assignee"
    team = team_for(t.category)
    ids = _active_ids(conn, team)
    if ids:
        return ids, f"the {TEAM_LABEL.get(team, team)} team"
    return _active_ids(conn, "admin"), "the admins"


def _history(conn: Connection, ticket_id: str, type_: str, note: str, internal: bool) -> None:
    conn.execute(
        text("""INSERT INTO ticket_events (ticket_id, actor, type, note, author_id, visibility)
                VALUES (:id, :actor, :type, :note, NULL, :vis)"""),
        {"id": ticket_id, "actor": ACTOR, "type": type_, "note": note, "vis": "internal" if internal else "public"},
    )


def _quote(summary: str) -> str:
    s = " ".join(summary.split())
    return f"“{s[:140]}{'…' if len(s) > 140 else ''}”"


def _plan(conn: Connection, t: Ticket, steps: list[Step], now: datetime) -> list[dict]:
    """Saves the steps (alert rows + ticket history + audit) and returns the notifications to send."""
    out: list[dict] = []
    link = f"/app/tickets?ticket={t.id}"
    workers, workers_name = _workers(conn, t)
    escalating = any(s.stage == "escalated" for s in steps)
    for step in steps:
        conn.execute(
            text("INSERT INTO ticket_sla_alerts (ticket_id, stage, due_at, created_at) VALUES (:id, :s, :d, :at)"),
            {"id": t.id, "s": step.stage, "d": t.due, "at": now},
        )
        if step.stage == "halfway":
            left = span(t.due - now)
            _history(conn, t.id, "sla_reminder",
                     f"Reminder sent to {workers_name}: due in {left} and nobody has worked on it yet.", internal=True)
            for uid in workers:
                out.append(dict(user_id=uid, kind="ticket_due_soon", title=f"{t.number} is due in {left}",
                                body=f"Nobody has worked on this {t.priority} ticket yet: {_quote(t.summary)}. "
                                     "Reply, update it or extend the deadline on the Tickets page.",
                                link=link, important=False, email=False))
        elif step.stage == "overdue":
            late = span(now - t.due)
            _history(conn, t.id, "sla_overdue",
                     f"Overdue reminder {step.reminder_no} sent to {workers_name}: {late} past the deadline.",
                     internal=True)
            if step.reminder_no == 1:
                title = f"{t.number} is overdue"
                body = (f"This {t.priority} ticket passed its deadline {late} ago: {_quote(t.summary)}. "
                        "Please reply, solve it or extend the deadline with a reason. "
                        f"You'll be reminded every {every(t.priority)} until someone acts.")
            else:
                title = f"Reminder {step.reminder_no}: {t.number} is still overdue"
                body = f"{_quote(t.summary)} is {late} past its deadline and nobody has acted since the last reminder."
            if escalating:
                body += " The admins have now been told."
            elif step.streak == ESCALATE_AFTER - 1:
                body += " If nobody acts before the next reminder, the admins will be told."
            for uid in workers:
                out.append(dict(user_id=uid, kind="ticket_overdue", title=title, body=body, link=link,
                                important=step.reminder_no == 1, email=step.reminder_no == 1))
        elif step.stage == "escalated":
            late = span(now - t.due)
            who = t.assignee_name or workers_name
            _history(conn, t.id, "sla_escalated", "Flagged to the admins so it gets picked up.", internal=False)
            record_audit(conn, None, "ticket_escalated", "ticket", t.id,
                         {"note": f"Overdue by {late}; {step.streak} reminders to {who} with no update."},
                         actor_name=ACTOR)
            for uid in _active_ids(conn, "admin"):
                out.append(dict(user_id=uid, kind="ticket_escalated", title=f"Escalated: {t.number} is overdue by {late}",
                                body=f"Working on it: {who}. {step.streak} reminders since the deadline with no reply, "
                                     f"update or extension. Ticket: {_quote(t.summary)}.",
                                link=link, important=True, email=True))
            out.append(dict(user_id=t.user_id, kind="ticket_flagged", title=f"We've flagged {t.number} for attention",
                            body="Your ticket is taking longer than it should, so we've asked the admins to make sure "
                                 "it gets picked up. You'll see updates on the ticket.",
                            link=link, important=False, email=True))
    return out


def run_once(now: datetime | None = None, ticket_ids: list[str] | None = None) -> dict:
    """One check. `ticket_ids` limits it to those tickets (tests). Returns what was sent."""
    from app.notify import notify

    now = now or datetime.now(timezone.utc)
    counts = {"halfway": 0, "overdue": 0, "escalated": 0, "notifications": 0, "skipped_locked": False}
    to_send: list[dict] = []
    with get_engine().begin() as conn:
        if not conn.execute(text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": _LOCK_KEY}).scalar():
            counts["skipped_locked"] = True
            return counts
        for t in _load(conn, ticket_ids):
            steps = decide(t, now)
            if not steps:
                continue
            for s in steps:
                counts[s.stage] += 1
            to_send += _plan(conn, t, steps, now)
    seen: set[tuple[str, str]] = set()
    for n in to_send:  # after saving, so a failed email never undoes or repeats a reminder
        key = (n["user_id"], n["title"])
        if key in seen:
            continue
        seen.add(key)
        notify(n["user_id"], n["kind"], n["title"], n["body"], n["link"], important=n["important"], email=n["email"])
        counts["notifications"] += 1
    return counts


def mark_overdue_as_seen(conn: Connection) -> int:
    """Tickets overdue right now stay quiet for their current deadline (used after the demo data
    is reset, like migration 0024 did once for existing tickets)."""
    return conn.execute(
        text(f"""INSERT INTO ticket_sla_alerts (ticket_id, stage, due_at)
                 SELECT t.id, 'baseline', {DUE_SQL} FROM tickets t WHERE {OVERDUE_SQL}
                 ON CONFLICT DO NOTHING""")
    ).rowcount


async def watch_forever() -> None:
    """Runs the check every SLA_WATCH_INTERVAL_MINUTES until the app stops (app/main.py)."""
    interval = max(1, get_settings().SLA_WATCH_INTERVAL_MINUTES) * 60
    await asyncio.sleep(20)  # let the app finish starting first
    while True:
        try:
            result = await asyncio.to_thread(run_once)
            if result["notifications"]:
                log.info("Ticket follow-up: %s", result)
        except Exception:  # noqa: BLE001 - one failed check must never stop the next
            log.exception("Ticket follow-up check failed")
        await asyncio.sleep(interval)
