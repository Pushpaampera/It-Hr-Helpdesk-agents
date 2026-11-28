"""POST /api/admin/reset-demo, and the Audit Log (admin only).

GET /api/admin/audit-log/paged: who did what, and when, 25 at a time, newest first, filterable by
area, name and period. Each entry comes as a plain sentence (app/audit_text.py). GET
.../audit-log/new tells the page whether anything newer arrived, so it can stay live cheaply.
GET /api/admin/audit-log: the newest few, for the admin Overview. Entries are written by
mock_apis.log_action / record_audit (sign-ins, tickets, leave, access, passwords, people,
policies); migration 0021 fills in who / area / target name on every insert.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.audit_text import CATEGORIES, ROLE_LABEL, changes, changes_missing, describe, more_facts, where, why
from app.db import get_db
from app.deps import require_roles
from app.seed.seed import reset_and_reseed

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_roles("admin"))])


@router.post("/reset-demo")
def reset_demo():
    reset_and_reseed()
    return {"success": True, "message": "Demo data has been reset and reseeded."}


AUDIT_PAGE_SIZE = 25

# Time periods for the Audit Log page. "all" is the default so the API still returns the whole log.
AUDIT_PERIODS = {
    "today": "a.ts >= date_trunc('day', now())",
    "7d": "a.ts >= now() - interval '7 days'",
    "30d": "a.ts >= now() - interval '30 days'",
    "90d": "a.ts >= now() - interval '90 days'",
    "all": None,
}


def _audit_filter(action: str | None = None, actor_id: str | None = None, category: str | None = None,
                  q: str | None = None, period: str | None = None, since: datetime | None = None) -> tuple[str, dict]:
    where = []
    params: dict = {}
    if action:
        where.append("a.action = :action")
        params["action"] = action
    if actor_id:
        where.append("a.actor_id = CAST(:actor_id AS uuid)")
        params["actor_id"] = actor_id
    if category:
        if category not in CATEGORIES:
            raise HTTPException(400, f"Unknown area. Choose one of: {', '.join(CATEGORIES)}")
        where.append("a.category = :category")
        params["category"] = category
    if q and q.strip():
        # Who did it, or who / what it was done to. LIKE wildcards in the text are taken literally.
        term = q.strip()[:100].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where.append("(a.actor_name ILIKE :q OR a.target_label ILIKE :q)")
        params["q"] = f"%{term}%"
    if period:
        if period not in AUDIT_PERIODS:
            raise HTTPException(400, f"Unknown period. Choose one of: {', '.join(AUDIT_PERIODS)}")
        if AUDIT_PERIODS[period]:
            where.append(AUDIT_PERIODS[period])
    if since:
        where.append("a.ts > :since")
        params["since"] = since
    return (f"WHERE {' AND '.join(where)}" if where else ""), params


def _actor_name(r) -> str:
    if r["actor_name"]:
        return r["actor_name"]
    if r["action"] in ("sign_in_failed", "login_locked"):
        return "Someone signing in"
    return "HelpDesk (automatic)"


def _audit_entry(r) -> dict:
    """One entry, ready to show: who, what (a plain sentence + an optional second line), when,
    where and why (the last two for the Details view)."""
    actor_id = str(r["actor_id"]) if r["actor_id"] else None
    said = describe(r["action"], r["actor_name"], r["target_label"], r["detail"])
    category = r["category"] or "other"
    return {
        "id": str(r["id"]), "ts": r["ts"].isoformat(),
        "actor_id": actor_id, "actor_name": _actor_name(r),
        "actor_role": ROLE_LABEL.get(r["actor_role"]) if r["actor_role"] else None,
        "actor_email": r["actor_email"],
        "action": r["action"], "category": category, "category_label": CATEGORIES.get(category, "Other"),
        "target_type": r["target_type"], "target_id": r["target_id"], "target_label": r["target_label"],
        "text": said["text"], "note": said["note"], "tone": said["tone"],
        "where": where(r["action"], r["actor_name"], actor_id, r["target_label"], r["detail"]),
        "why": why(r["action"], r["detail"]),
        "changes": changes(r["action"], r["detail"]),
        "changes_missing": changes_missing(r["action"], r["detail"]),
        "facts": more_facts(r["detail"]), "ip": r["ip"],
    }


_AUDIT_SELECT = """SELECT a.id, a.actor_id, a.actor_name, a.actor_role, a.action, a.category, a.target_type,
                          a.target_id, a.target_label, a.detail, a.ip, a.ts, u.email AS actor_email
                     FROM audit_log a LEFT JOIN users u ON u.id = a.actor_id"""


@router.get("/audit-log")
def list_audit_log(
    action: str | None = None, actor_id: str | None = None, limit: int = Query(100, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """The newest `limit` entries (the admin Overview shows the latest few from here)."""
    clause, params = _audit_filter(action, actor_id)
    rows = db.execute(
        text(f"{_AUDIT_SELECT} {clause} ORDER BY a.ts DESC, a.id DESC LIMIT :limit"), {**params, "limit": limit},
    ).mappings().all()
    return [_audit_entry(r) for r in rows]


@router.get("/audit-log/paged")
def list_audit_log_paged(
    page: int = Query(1, ge=1), action: str | None = None, actor_id: str | None = None,
    category: str | None = None, q: str | None = None, period: str | None = None,
    db: Session = Depends(get_db),
):
    """The audit log, 25 entries at a time, newest first: `{items, total, page, page_size}`.
    Filters: `category` (area), `q` (a name: who did it, or who / what it was done to), `period`
    (today, 7d, 30d, 90d, all). Without filters it is the whole log."""
    clause, params = _audit_filter(action, actor_id, category, q, period)
    total = db.execute(text(f"SELECT count(*) FROM audit_log a {clause}"), params).scalar_one()
    rows = db.execute(
        text(f"{_AUDIT_SELECT} {clause} ORDER BY a.ts DESC, a.id DESC LIMIT :limit OFFSET :offset"),
        {**params, "limit": AUDIT_PAGE_SIZE, "offset": (page - 1) * AUDIT_PAGE_SIZE},
    ).mappings().all()
    return {"items": [_audit_entry(r) for r in rows], "total": int(total), "page": page, "page_size": AUDIT_PAGE_SIZE}


@router.get("/audit-log/new")
def count_new_audit_entries(
    since: datetime, action: str | None = None, category: str | None = None, q: str | None = None,
    period: str | None = None, db: Session = Depends(get_db),
):
    """How many entries matching the same filters were added after `since` (the newest one the
    page shows). The page asks every 15 seconds and reloads only when this is above 0, so keeping
    it live costs one small indexed count."""
    clause, params = _audit_filter(action, None, category, q, period, since)
    return {"count": int(db.execute(text(f"SELECT count(*) FROM audit_log a {clause}"), params).scalar_one())}


@router.get("/audit-log/categories")
def list_audit_categories():
    """The areas the Audit Log can be filtered by: [{key, label}]."""
    return [{"key": k, "label": v} for k, v in CATEGORIES.items()]


@router.get("/audit-log/actions")
def list_audit_log_actions(db: Session = Depends(get_db)):
    """Distinct action names seen so far, to populate the Audit Log page's filter dropdown
    without hardcoding a list that would drift from what log_action() callers actually use."""
    rows = db.execute(text("SELECT DISTINCT action FROM audit_log ORDER BY action")).all()
    return [r[0] for r in rows]
