"""GET /api/manager/overview: the manager's Overview (manager role only).

What a manager may see (operator's plan, 2026-11-28), and nothing more:
  * the people who report to them (active, users.manager_id = them): name, job title, department;
  * who of them is away: APPROVED leave from today up to AWAY_DAYS ahead, with its type and
    dates. Never the reason, balances, payslips, HR records, private HR cases or tickets;
  * the access requests waiting for their decision (addressed to them), with the reason the
    person gave, since that is what they decide on, and their own recent decisions.
Leave is still approved by HR. Deciding happens on the Approvals page (routers/approvals.py).
"""
from datetime import date, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import require_roles
from app.models.user import User

router = APIRouter(prefix="/api/manager", tags=["manager"])

AWAY_DAYS = 30
RECENT_DECISIONS = 5


@router.get("/overview")
def overview(current_user: User = Depends(require_roles("manager")), db: Session = Depends(get_db)):
    me = str(current_user.id)
    today = date.today()
    until = today + timedelta(days=AWAY_DAYS)

    team = db.execute(
        text("""SELECT id, name, title, department FROM users
                 WHERE manager_id = :me AND is_active AND id <> :me ORDER BY name"""),
        {"me": me},
    ).mappings().all()

    away = db.execute(
        text("""SELECT l.user_id, u.name, l.leave_type, l.start_date, l.end_date, l.days
                  FROM leave_requests l JOIN users u ON u.id = l.user_id
                 WHERE u.manager_id = :me AND u.is_active AND u.id <> :me AND l.status = 'approved'
                   AND l.end_date >= :today AND l.start_date <= :until
                 ORDER BY l.start_date, u.name"""),
        {"me": me, "today": today, "until": until},
    ).mappings().all()

    waiting = db.execute(
        text("""SELECT a.id, u.name AS requester_name, a.payload, a.created_at
                  FROM approvals a JOIN users u ON u.id = a.requester_id
                 WHERE a.approver_id = :me AND a.status = 'pending'
                 ORDER BY a.created_at"""),
        {"me": me},
    ).mappings().all()

    decided = db.execute(
        text("""SELECT a.id, u.name AS requester_name, a.payload, a.status, a.decided_at
                  FROM approvals a JOIN users u ON u.id = a.requester_id
                 WHERE a.approver_id = :me AND a.status IN ('approved', 'rejected') AND a.decided_at IS NOT NULL
                 ORDER BY a.decided_at DESC LIMIT :n"""),
        {"me": me, "n": RECENT_DECISIONS},
    ).mappings().all()

    away_today = {}
    for row in away:
        if row["start_date"] <= today <= row["end_date"]:
            away_today[str(row["user_id"])] = row["end_date"]

    def request(row) -> dict:
        payload = row["payload"] or {}
        return {"id": str(row["id"]), "requester_name": row["requester_name"],
                "system": payload.get("system"), "access_level": payload.get("access_level"),
                "justification": payload.get("justification")}

    return {
        "today": today.isoformat(),
        "away_days": AWAY_DAYS,
        "team": [
            {"id": str(p["id"]), "name": p["name"], "title": p["title"], "department": p["department"],
             "away_until": away_today[str(p["id"])].isoformat() if str(p["id"]) in away_today else None}
            for p in team
        ],
        "away": [
            {"name": r["name"], "leave_type": r["leave_type"], "start_date": r["start_date"].isoformat(),
             "end_date": r["end_date"].isoformat(), "days": float(r["days"])}
            for r in away
        ],
        "waiting": [{**request(r), "created_at": r["created_at"].isoformat()} for r in waiting],
        "recent_decisions": [
            {**request(r), "status": r["status"], "decided_at": r["decided_at"].isoformat()} for r in decided
        ],
    }
