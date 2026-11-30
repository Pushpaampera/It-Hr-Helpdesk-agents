"""GET /api/approvals (list pending) and POST /api/approvals/{id}/decide — resumes a paused
agent run after the approver decides.

An access request is addressed to the requester's manager (manager role, their "reports to"), or
to an admin when they have none (directory.pick_access_approver). Who may decide comes from the
JWT, not a body field: the approval's own approver, or any admin. A manager only ever sees the
requests addressed to them. IT support doesn't handle approvals (they only work IT tickets).

Resubmitting (2026-11-27): GET /api/approvals/mine lists the person's own access requests; a
rejected one can be sent again (POST /api/approvals/{id}/resubmit) with more detail and optionally
another access level. That creates a new approval linked to the rejected one (resubmitted_from),
not tied to any chat: the decision reaches the person by bell / email. Once per rejection, up to
3 attempts in all. GET /api/approvals?scope=mine is the approver's "Waiting for me" list.
"""
import asyncio
import json
import uuid
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents.graph import resume_after_approval
from app.db import get_db
from app.deps import get_current_user
from app.mock_apis import approvals as approvals_api
from app.mock_apis import log_action
from app.mock_apis.directory import pick_access_approver
from app.models.user import User
from app.notify import notify, notify_after_undo_window

router = APIRouter(prefix="/api/approvals", tags=["approvals"])

MAX_ATTEMPTS = 3
ACCESS_LEVELS = ("read", "write", "admin")


def _can_decide(approval: dict, user: User) -> bool:
    return user.role == "admin" or str(approval["approver_id"]) == str(user.id)


def _attempts(db: Session) -> dict[str, int]:
    """Attempt number of every resubmitted approval (2 = sent once more, ...); absent = 1."""
    links = {str(a): str(b) for a, b in db.execute(
        text("SELECT id, resubmitted_from FROM approvals WHERE resubmitted_from IS NOT NULL")).all()}
    result = {}
    for start in links:
        n, current, seen = 1, start, set()
        while current in links and current not in seen:
            seen.add(current)
            current = links[current]
            n += 1
        result[start] = n
    return result


class DecideRequest(BaseModel):
    decision: str  # "approved" | "rejected"
    comment: str | None = None


@router.get("")
def list_approvals(
    status: str | None = None,
    scope: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Admins see every approval; anyone else only what is addressed to them. `scope=mine`:
    only the ones addressed to me ("Waiting for me"). A resubmitted request carries its attempt
    number and the earlier attempt's reason for rejecting and details, for context."""
    params: dict = {}
    where = []
    if current_user.role != "admin" or scope == "mine":
        where.append("a.approver_id = :approver_id")
        params["approver_id"] = str(current_user.id)
    if status:
        where.append("a.status = :status")
        params["status"] = status
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    rows = db.execute(
        text(
            f"""SELECT a.id, a.run_id, a.requester_id, r.name AS requester_name, a.approver_id,
                   ap.name AS approver_name, ap.role AS approver_role, a.type, a.payload, a.status, a.comment, a.decided_at, a.created_at, a.resubmitted_from,
                   p.comment AS previous_reason, p.payload AS previous_payload
               FROM approvals a JOIN users r ON r.id = a.requester_id
               LEFT JOIN users ap ON ap.id = a.approver_id
               LEFT JOIN approvals p ON p.id = a.resubmitted_from
               {clause} ORDER BY a.created_at DESC"""
        ),
        params,
    ).mappings().all()
    attempts = _attempts(db)
    return [{**dict(row), "attempt": attempts.get(str(row["id"]), 1)} for row in rows]


@router.get("/mine")
def my_requests(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The access requests I asked for, newest first, with who decides them, the reason if
    rejected, the attempt number, and whether I can still resubmit."""
    rows = db.execute(
        text("""SELECT a.id, a.type, a.payload, a.status, a.comment, a.decided_at, a.created_at, a.resubmitted_from,
                       u.name AS approver_name,
                       EXISTS (SELECT 1 FROM approvals n WHERE n.resubmitted_from = a.id) AS resubmitted
                  FROM approvals a LEFT JOIN users u ON u.id = a.approver_id
                 WHERE a.requester_id = :me AND a.type = 'access_request'
                 ORDER BY a.created_at DESC"""),
        {"me": str(current_user.id)},
    ).mappings().all()
    attempts = _attempts(db)
    result = []
    for row in rows:
        attempt = attempts.get(str(row["id"]), 1)
        result.append({**dict(row), "attempt": attempt, "can_resubmit":
                       row["status"] == "rejected" and not row["resubmitted"] and attempt < MAX_ATTEMPTS})
    return result


class ResubmitRequest(BaseModel):
    justification: str
    access_level: str | None = None


@router.post("/{approval_id}/resubmit")
def resubmit(
    approval_id: UUID, req: ResubmitRequest, background: BackgroundTasks,
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """Sends a rejected access request again, as a new approval linked to the rejected one: more
    detail is required, the access level may change. It goes to the person's manager if they have
    one; else to the same admin if they're still active (else the admin with the fewest pending).
    Returns my requests."""
    approval_id = str(approval_id)
    old = approvals_api.get(approval_id)
    if not old or str(old["requester_id"]) != str(current_user.id) or old["type"] != "access_request":
        raise HTTPException(404, "Request not found")
    if old["status"] != "rejected":
        raise HTTPException(409, "Only a rejected request can be sent again.")
    if db.execute(text("SELECT 1 FROM approvals WHERE resubmitted_from = :id"), {"id": approval_id}).first():
        raise HTTPException(409, "You've already sent this request again.")
    attempt = _attempts(db).get(approval_id, 1) + 1
    if attempt > MAX_ATTEMPTS:
        raise HTTPException(409, f"This request has been tried {MAX_ATTEMPTS} times. Please talk to IT support about it.")
    detail = (req.justification or "").strip()
    if not 10 <= len(detail) <= 1000:
        raise HTTPException(400, "Please explain in a sentence or two (10 to 1000 characters) why you need it.")
    payload = dict(old["payload"] or {})
    level = req.access_level or payload.get("access_level") or "read"
    if level not in ACCESS_LEVELS:
        raise HTTPException(400, f"Access level must be one of: {', '.join(ACCESS_LEVELS)}")

    approver = pick_access_approver(str(current_user.id))
    if approver and approver["role"] != "manager" and old["approver_id"]:
        # No manager: the same admin as last time, if they're still an active admin.
        same = db.execute(text("SELECT id, name, email, role FROM users WHERE id = :id AND is_active AND role = 'admin'"),
                          {"id": str(old["approver_id"])}).mappings().first()
        approver = dict(same) if same else approver
    if not approver:
        raise HTTPException(409, "There's no one to approve this request right now. Please try again later.")

    new_id = str(uuid.uuid4())
    new_payload = {**payload, "access_level": level, "justification": detail}
    try:
        db.execute(
            text("""INSERT INTO approvals (id, run_id, requester_id, approver_id, type, payload, status, resubmitted_from)
                    VALUES (:id, NULL, :req, :appr, 'access_request', :payload, 'pending', :prev)"""),
            {"id": new_id, "req": str(current_user.id), "appr": str(approver["id"]),
             "payload": json.dumps(new_payload), "prev": approval_id},
        )
        db.execute(
            text("""INSERT INTO access_requests (user_id, system, access_level, justification, status, approval_id)
                    VALUES (:uid, :system, :level, :detail, 'pending', :aid)"""),
            {"uid": str(current_user.id), "system": payload.get("system", "the system"), "level": level,
             "detail": detail, "aid": new_id},
        )
        db.commit()
    except IntegrityError as exc:  # two tabs resubmitting the same rejection at once
        db.rollback()
        raise HTTPException(409, "You've already sent this request again.") from exc
    log_action(str(current_user.id), "request_access_resubmitted", "approval", new_id,
               {"system": payload.get("system"), "access_level": level, "previous": approval_id, "attempt": attempt,
                "justification": detail})
    system = payload.get("system", "the system")
    background.add_task(
        notify, str(approver["id"]), "approval_pending", f"{current_user.name} asked again for {system} access",
        f"{current_user.name} sent their request for {level} access to {system} again (attempt {attempt}).\n"
        f"Earlier it was rejected: {old.get('comment') or 'no reason given'}\nTheir new details: {detail}"[:600],
        "/app/approvals",
    )
    return my_requests(current_user, db)


@router.post("/{approval_id}/decide")
async def decide_approval(
    approval_id: str, req: DecideRequest, background: BackgroundTasks, current_user: User = Depends(get_current_user)
):
    if req.decision not in ("approved", "rejected"):
        raise HTTPException(400, "decision must be 'approved' or 'rejected'")
    if req.decision == "rejected" and not (req.comment or "").strip():
        raise HTTPException(400, "A reason is required to reject a request")

    approval = approvals_api.get(approval_id)
    if not approval:
        raise HTTPException(404, "Approval not found")
    if approval["status"] != "pending":
        raise HTTPException(409, f"Approval already {approval['status']}")
    if not _can_decide(approval, current_user):
        raise HTTPException(403, "Only the person it's addressed to, or an admin, can decide this")

    result = approvals_api.decide(approval_id, req.decision, req.comment, str(current_user.id))

    run_id = approval.get("run_id")
    if run_id:
        asyncio.create_task(resume_after_approval(str(run_id), req.decision == "approved"))

    decided_at = (approvals_api.get(approval_id) or {}).get("decided_at")
    background.add_task(
        notify_after_undo_window,
        lambda: _still_decided(approval_id, req.decision, decided_at),
        lambda: _tell_requester(approval, req.decision, (req.comment or "").strip() or None, current_user.name, decided_at,
                                current_user.role),
    )
    return result


def _still_decided(approval_id: str, decision: str, decided_at) -> bool:
    row = approvals_api.get(approval_id)
    return bool(row) and row["status"] == decision and row["decided_at"] == decided_at


def _tell_requester(approval: dict, decision: str, comment: str | None, approver_name: str, decided_at=None,
                    approver_role: str = "admin") -> None:
    payload = approval.get("payload") or {}
    what = f"{payload.get('access_level', '')} access to {payload['system']}".strip() if payload.get("system") else "your request"
    if decision == "approved":
        title = "Your request has been approved"
        body = f"{approver_name} approved {what}."
        if comment:
            body += f"\nNote: {comment}"
    else:
        title = "Your request was not approved"
        body = f"{approver_name} rejected {what}.\nReason: {comment}\nYou can send it again with more detail from My requests."

    # The email: a short note, signed by the person who decided (their manager, or IT administration).
    system = payload.get("system", "the system")
    level = payload.get("access_level")
    asked_for = f"{level} access to {system}" if level else f"access to {system}"
    if decision == "approved":
        email = f"Your request for {asked_for} has been approved. You can start using it now."
        if comment:
            email += f"\n\nNote: {comment}"
    else:
        email = (f"Your request for {asked_for} has been declined.\n\nReason: {comment}\n\n"
                 "If you still need it for your work, you can send it again with a little more detail from "
                 "My requests in the HelpDesk.")
    signature = f"{approver_name}\n{'Manager' if approver_role == 'manager' else 'IT Administration'}, Ampera"
    notify(str(approval["requester_id"]), f"approval_{decision}", title, body, link="/app/my-requests",
           important=True, email_body=email, signature=signature)


@router.post("/{approval_id}/undo")
async def undo_approval(approval_id: str, current_user: User = Depends(get_current_user)):
    """Reverts a just-decided approval back to pending, within a 5-second window. Does not
    re-pause the LangGraph run that already resumed off this decision — see
    app/mock_apis/approvals.py::undo for the scope boundary."""
    approval = approvals_api.get(approval_id)
    if not approval:
        raise HTTPException(404, "Approval not found")
    if approval["status"] not in ("approved", "rejected"):
        raise HTTPException(409, "This approval hasn't been decided yet")
    if not _can_decide(approval, current_user):
        raise HTTPException(403, "Only the person who decided it, or an admin, can undo this")

    decided_at = approval.get("decided_at")
    if decided_at is None:
        raise HTTPException(409, "No decision timestamp on record")
    decided_at_aware = decided_at if decided_at.tzinfo else decided_at.replace(tzinfo=timezone.utc)
    if (datetime.now(timezone.utc) - decided_at_aware).total_seconds() > 5:
        raise HTTPException(409, "The undo window has expired")

    return approvals_api.undo(approval_id)
