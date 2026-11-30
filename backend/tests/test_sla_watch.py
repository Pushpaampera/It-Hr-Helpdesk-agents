"""Automatic ticket follow-up (app/sla_watch.py, migration 0024): a reminder halfway to the
deadline when nobody has touched the ticket, repeated reminders once it is overdue until staff
act, and the admins told after ESCALATE_AFTER ignored reminders. Never twice, never for finished
tickets or ones waiting on the employee, quiet for tickets already overdue at switch-on, and a new
deadline starts over.

The rules are tested on `decide` with a fixed clock; the database side with `run_once(now=...,
ticket_ids=[...])` on tickets made here, so no demo ticket is touched. Every ticket made here is
deleted afterwards with its notifications."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import sla_watch
from app.agents import ticketing
from app.db import check_db_connection, get_engine
from app.main import app
from app.sla_watch import ESCALATE_AFTER, REPEAT_HOURS, Ticket, decide

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
H = timedelta(hours=1)


def _t(priority: str = "medium", due_in: timedelta = 24 * H, acted: timedelta | None = None,
       alerts: list[tuple[str, timedelta]] | None = None) -> Ticket:
    """A ticket whose deadline is `due_in` from NOW (negative = overdue); `acted` and alert times are
    offsets from NOW (negative = in the past)."""
    return Ticket(id="t", number="TKT-1", category="IT", priority=priority, summary="Printer jam", user_id="u",
                  due=NOW + due_in, last_staff_action=NOW + acted if acted is not None else None,
                  alerts=[(stage, NOW + at) for stage, at in (alerts or [])])


def _stages(steps) -> list[str]:
    return [s.stage for s in steps]


# ------------------------------------------------------------------ the rules (no database)

def test_no_reminder_in_the_first_half():
    assert decide(_t(due_in=13 * H), NOW) == []


def test_halfway_reminder_when_nobody_has_touched_it():
    assert _stages(decide(_t(due_in=12 * H), NOW)) == ["halfway"]
    assert _stages(decide(_t(due_in=1 * H), NOW)) == ["halfway"]


def test_no_halfway_reminder_when_staff_acted_recently():
    assert decide(_t(due_in=10 * H, acted=-2 * H), NOW) == []
    # ...but if they then go quiet for half the time, it comes
    assert _stages(decide(_t(due_in=1 * H, acted=-13 * H), NOW)) == ["halfway"]


def test_halfway_reminder_only_once():
    assert decide(_t(due_in=10 * H, alerts=[("halfway", -2 * H)]), NOW) == []


def test_first_overdue_reminder_at_the_deadline_even_if_staff_acted():
    steps = decide(_t(due_in=-1 * H, acted=-2 * H), NOW)
    assert _stages(steps) == ["overdue"] and steps[0].reminder_no == 1


def test_overdue_reminders_repeat_on_the_priority_interval():
    every = timedelta(hours=REPEAT_HOURS["medium"])
    sent = [("overdue", -every + timedelta(minutes=1))]
    assert decide(_t(due_in=-5 * H, alerts=sent), NOW) == []  # not yet
    steps = decide(_t(due_in=-5 * H, alerts=[("overdue", -every)]), NOW)
    assert _stages(steps) == ["overdue"] and steps[0].reminder_no == 2
    assert REPEAT_HOURS["urgent"] < REPEAT_HOURS["high"] < REPEAT_HOURS["medium"] < REPEAT_HOURS["low"]


def test_staff_action_after_a_reminder_restarts_the_wait():
    every = timedelta(hours=REPEAT_HOURS["medium"])
    t = _t(due_in=-10 * H, acted=-1 * H, alerts=[("overdue", -6 * H)])
    assert decide(t, NOW) == []  # acted 1 h ago: next reminder is `every` after that
    t = _t(due_in=-10 * H, acted=-every, alerts=[("overdue", -6 * H)])
    steps = decide(t, NOW)
    assert _stages(steps) == ["overdue"] and steps[0].streak == 1  # the ignored run starts over


def test_escalates_after_enough_ignored_reminders_and_only_once():
    ignored = [("overdue", -(i + 1) * 4 * H) for i in range(ESCALATE_AFTER - 1)]
    steps = decide(_t(due_in=-12 * H, alerts=ignored), NOW)
    assert _stages(steps) == ["overdue", "escalated"] and steps[0].streak == ESCALATE_AFTER
    more = ignored + [("overdue", -4 * H), ("escalated", -4 * H)]
    assert _stages(decide(_t(due_in=-20 * H, alerts=more), NOW)) == ["overdue"]  # reminders go on, no second escalation


def test_escalation_can_happen_again_after_staff_act_and_go_quiet():
    history = [("overdue", -30 * H), ("overdue", -26 * H), ("overdue", -22 * H), ("escalated", -22 * H),
               ("overdue", -12 * H), ("overdue", -8 * H), ("overdue", -4 * H)]
    # staff acted 20 h ago, after the first escalation; 3 more reminders ignored since then
    steps = decide(_t(due_in=-34 * H, acted=-20 * H, alerts=history[:4] + history[4:6]), NOW)
    assert _stages(steps) == ["overdue", "escalated"]


def test_tickets_overdue_at_switch_on_stay_quiet():
    assert decide(_t(due_in=-50 * H, alerts=[("baseline", -1 * H)]), NOW) == []


def test_span_reads_naturally():
    assert sla_watch.span(timedelta(minutes=45)) == "45 minutes"
    assert sla_watch.span(timedelta(hours=1)) == "1 hour"
    assert sla_watch.span(timedelta(hours=30)) == "30 hours"
    assert sla_watch.span(timedelta(days=3)) == "3 days"


# ------------------------------------------------------------------ against the database

db = pytest.mark.skipif(not check_db_connection()[0], reason="requires a seeded database")
client = TestClient(app)
PASSWORD = "Demo@1234"
EMMA, IVAN = "emma.employee@acme.test", "ivan.it@acme.test"


def _user_id(email: str) -> str:
    with get_engine().connect() as conn:
        return str(conn.execute(text("SELECT id FROM users WHERE email = :e"), {"e": email}).scalar_one())


def _login(email: str) -> dict:
    res = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest.fixture
def ticket():
    created: list[str] = []

    def _make(priority: str = "medium", age_hours: float = 0, **changes) -> dict:
        t = ticketing.create_ticket(_user_id(EMMA), None, "IT", "Test ticket: follow-up check", {"original_question": "x"},
                                    priority=priority)
        created.append(t["ticket_id"])
        with get_engine().begin() as conn:
            conn.execute(text("UPDATE tickets SET created_at = :at WHERE id = :id"),
                         {"at": datetime.now(timezone.utc) - timedelta(hours=age_hours), "id": t["ticket_id"]})
            for column, value in changes.items():
                conn.execute(text(f"UPDATE tickets SET {column} = :v WHERE id = :id"), {"v": value, "id": t["ticket_id"]})
        return t

    yield _make
    with get_engine().begin() as conn:
        for tid in created:
            conn.execute(text("DELETE FROM notifications WHERE link LIKE :l"), {"l": f"%{tid}%"})
            conn.execute(text("DELETE FROM tickets WHERE id = :id"), {"id": tid})


def _run(tid: str, later: timedelta = timedelta(0)) -> dict:
    return sla_watch.run_once(now=datetime.now(timezone.utc) + later, ticket_ids=[tid])


def _notes(tid: str) -> list[dict]:
    with get_engine().connect() as conn:
        return [dict(r) for r in conn.execute(
            text("""SELECT n.kind, n.title, n.email_status, u.email FROM notifications n JOIN users u ON u.id = n.user_id
                     WHERE n.link LIKE :l AND n.kind LIKE 'ticket_%' AND n.kind <> 'ticket_assigned'
                     ORDER BY n.created_at"""),
            {"l": f"%{tid}%"},
        ).mappings()]


def _history(tid: str) -> list[tuple[str, str]]:
    with get_engine().connect() as conn:
        return [(r[0], r[1]) for r in conn.execute(
            text("SELECT type, visibility FROM ticket_events WHERE ticket_id = :id AND type LIKE 'sla_%' ORDER BY created_at"),
            {"id": tid})]


@db
def test_halfway_reminder_reaches_the_assignee_once(ticket):
    t = ticket(age_hours=13)
    assert _run(t["ticket_id"])["halfway"] == 1
    assert _run(t["ticket_id"])["halfway"] == 0  # never twice
    notes = _notes(t["ticket_id"])
    assert [(n["kind"], n["email"]) for n in notes] == [("ticket_due_soon", IVAN)]
    assert notes[0]["email_status"] == "not_requested"  # bell and pop-up only
    assert _history(t["ticket_id"]) == [("sla_reminder", "internal")]


@db
def test_overdue_reminders_repeat_then_the_admins_are_told(ticket):
    t = ticket(age_hours=25)
    tid = t["ticket_id"]
    every = timedelta(hours=REPEAT_HOURS["medium"], minutes=1)
    assert _run(tid)["overdue"] == 1
    assert _run(tid, every)["overdue"] == 1
    assert _run(tid, every)["overdue"] == 0  # same moment again: nothing new
    third = _run(tid, 2 * every)
    assert third["overdue"] == 1 and third["escalated"] == 1
    kinds = [(n["kind"], n["email"]) for n in _notes(tid)]
    assert kinds.count(("ticket_overdue", IVAN)) == 3
    assert ("ticket_escalated", "alex.admin@acme.test") in kinds
    assert ("ticket_flagged", EMMA) in kinds
    assert _history(tid)[-1] == ("sla_escalated", "public")  # the employee sees it was flagged
    with get_engine().connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM audit_log WHERE action = 'ticket_escalated' AND target_id = :id"),
                            {"id": tid}).scalar() == 1
    assert _run(tid, 3 * every)["escalated"] == 0  # still overdue, still reminded, not escalated twice


@db
def test_a_staff_reply_restarts_the_wait(ticket):
    t = ticket(age_hours=25)
    tid = t["ticket_id"]
    assert _run(tid)["overdue"] == 1
    res = client.post(f"/api/tickets/{tid}/messages", headers=_login(IVAN), json={"body": "Looking at it now."})
    assert res.status_code == 200, res.text
    assert _run(tid, timedelta(hours=REPEAT_HOURS["medium"]) - timedelta(minutes=5))["overdue"] == 0


@db
def test_extending_the_deadline_stops_the_reminders(ticket):
    t = ticket(age_hours=25)
    tid = t["ticket_id"]
    assert _run(tid)["overdue"] == 1
    res = client.post(f"/api/tickets/{tid}/extend", headers=_login(IVAN), json={"hours": 48, "reason": "Waiting for a part"})
    assert res.status_code == 200, res.text
    assert _run(tid, timedelta(hours=5)) == {"halfway": 0, "overdue": 0, "escalated": 0, "notifications": 0,
                                             "skipped_locked": False}


@db
def test_no_reminders_for_finished_or_waiting_on_employee(ticket):
    done = ticket(age_hours=30, status="resolved")
    waiting = ticket(age_hours=30, status="waiting", waiting_on="employee")
    assert _run(done["ticket_id"])["overdue"] == 0
    assert _run(waiting["ticket_id"])["overdue"] == 0


@db
def test_already_overdue_tickets_stay_quiet(ticket):
    t = ticket(age_hours=40)
    with get_engine().begin() as conn:
        sla_watch.mark_overdue_as_seen(conn)
    assert _run(t["ticket_id"], timedelta(hours=10))["overdue"] == 0


@db
def test_unassigned_ticket_reminds_the_whole_team(ticket):
    t = ticket(age_hours=25)
    with get_engine().begin() as conn:
        conn.execute(text("UPDATE tickets SET assignee_id = NULL WHERE id = :id"), {"id": t["ticket_id"]})
        team = {r[0] for r in conn.execute(text("SELECT email FROM users WHERE role = 'it_support' AND is_active"))}
    assert _run(t["ticket_id"])["overdue"] == 1
    assert {n["email"] for n in _notes(t["ticket_id"]) if n["kind"] == "ticket_overdue"} == team


@db
def test_only_one_copy_runs_the_check_at_a_time(ticket):
    t = ticket(age_hours=25)
    with get_engine().connect() as other:
        with other.begin():
            other.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": sla_watch._LOCK_KEY})
            assert _run(t["ticket_id"])["skipped_locked"] is True
    assert _run(t["ticket_id"])["overdue"] == 1
