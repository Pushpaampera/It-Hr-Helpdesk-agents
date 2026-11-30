"""GET /api/profile: the signed-in person's own details for the My profile page (every role).

Read-only (operator, 2026-11-28): details are kept by admins on the People page, like Request
Hub's profile. Only the person's own record is ever returned, so there is nothing to check
beyond being signed in. Changing the password is POST /api/auth/change-password; the email
setting is /api/notifications/preferences.
"""
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models.user import User

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("")
def my_profile(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    me = str(current_user.id)
    row = db.execute(
        text("""SELECT u.name, u.email, u.role, u.department, u.title, u.created_at,
                       m.name AS manager_name, m.is_active AND m.role = 'manager' AS manager_approves
                  FROM users u LEFT JOIN users m ON m.id = u.manager_id
                 WHERE u.id = :me"""),
        {"me": me},
    ).mappings().one()
    # The sign-in before this one (the latest is the current session), so people can spot one
    # that wasn't them.
    previous = db.execute(
        text("""SELECT ts FROM audit_log WHERE actor_id = :me AND action = 'signed_in'
                 ORDER BY ts DESC OFFSET 1 LIMIT 1"""),
        {"me": me},
    ).scalar()
    team_size = None
    if row["role"] == "manager":
        team_size = db.execute(
            text("SELECT count(*) FROM users WHERE manager_id = :me AND is_active AND id <> :me"), {"me": me}
        ).scalar_one()
    return {
        "name": row["name"],
        "email": row["email"],
        "role": row["role"],
        "department": row["department"],
        "title": row["title"],
        "joined_at": row["created_at"].isoformat(),
        "manager_name": row["manager_name"],
        # False when the person they report to is no longer an active manager (an admin decides).
        "manager_approves": bool(row["manager_approves"]),
        "previous_sign_in": previous.isoformat() if previous else None,
        "team_size": team_size,
    }
