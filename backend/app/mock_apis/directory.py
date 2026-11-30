"""Mock directory API: user lookups and who approves access requests (the requester's manager, else an admin)."""
from sqlalchemy import text

from app.db import get_engine


def get_user(user_id: str) -> dict | None:
    engine = get_engine()
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT id, name, email, role, department, title, manager_id FROM users WHERE id = :id"),
            {"id": user_id},
        ).mappings().first()
    return dict(row) if row else None


def pick_access_approver(requester_id: str | None = None) -> dict | None:
    """Who approves a system-access request: the requester's manager (an active user with the
    manager role, set as their "reports to"); else the active admin with the fewest pending
    approvals (ties by name). Returns {id, name, email, role}."""
    engine = get_engine()
    with engine.connect() as conn:
        if requester_id:
            manager = conn.execute(
                text("""SELECT m.id, m.name, m.email, m.role
                          FROM users u JOIN users m ON m.id = u.manager_id
                         WHERE u.id = :uid AND m.is_active AND m.role = 'manager' AND m.id <> u.id"""),
                {"uid": requester_id},
            ).mappings().first()
            if manager:
                return dict(manager)
        row = conn.execute(
            text(
                """SELECT u.id, u.name, u.email, u.role,
                          (SELECT count(*) FROM approvals a WHERE a.approver_id = u.id AND a.status = 'pending') AS load
                     FROM users u
                    WHERE u.is_active AND u.role = 'admin'
                    ORDER BY load, u.name
                    LIMIT 1"""
            )
        ).mappings().first()
    return dict(row) if row else None


def all_user_first_names(exclude_user_id: str | None = None) -> list[tuple[str, str]]:
    """Returns [(full_name, user_id), ...] for cross-referencing a query against other people's names."""
    engine = get_engine()
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT id, name FROM users")).mappings().all()
    return [(r["name"], str(r["id"])) for r in rows if str(r["id"]) != str(exclude_user_id)]
