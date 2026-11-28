"""In-process mock APIs behind what would be /api/mock/... in a real deployment. Every call
writes to the real tables (so the dashboard reflects every action) and logs to audit_log."""
from sqlalchemy import text

from app.db import get_engine


def record_audit(executor, actor_id: str | None, action: str, target_type: str, target_id: str | None,
                 detail: dict, ip: str | None = None, actor_name: str | None = None) -> None:
    """Writes one audit entry with the caller's own connection / session, so it is saved (or rolled
    back) together with the change it records. Who / area / target name are filled in by the
    database (migration 0021's trigger); `actor_name` names a non-person actor ("HelpDesk")."""
    import json

    executor.execute(
        text(
            """INSERT INTO audit_log (actor_id, actor_name, action, target_type, target_id, detail, ip)
               VALUES (:actor_id, :actor_name, :action, :target_type, :target_id, :detail, :ip)"""
        ),
        {"actor_id": actor_id, "actor_name": actor_name, "action": action, "target_type": target_type,
         "target_id": target_id, "detail": json.dumps(detail, default=str), "ip": ip},
    )


def log_action(actor_id: str | None, action: str, target_type: str, target_id: str | None, detail: dict,
               ip: str | None = None) -> None:
    """Writes one audit entry in its own transaction."""
    engine = get_engine()
    with engine.begin() as conn:
        record_audit(conn, actor_id, action, target_type, target_id, detail, ip=ip)
