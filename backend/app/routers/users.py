"""People (user administration), admin only: add a person, edit their details and role, and
deactivate or reactivate them. Nobody is ever deleted, so their history stays intact.

Rules (enforced here, on the server):
  * admin only;
  * a new person gets a temporary password that is shown once, works for NEW_USER_PASSWORD_DAYS
    and must be changed at first sign-in (the existing /change-password flow), plus the standard
    leave balances from the HR policy;
  * work emails are unique, whatever the letter case;
  * an admin can't deactivate themselves or change their own role, and there is always at least
    one active admin;
  * deactivating signs the person out everywhere at once (app/deps.py refuses inactive users) and
    puts their open tickets and HR cases back in their team's queue, so nothing waits on someone
    who has left; so does moving IT support or HR to another role;
  * "Reports to" (manager_id) must be an active manager, never the person themselves or someone
    who reports to them. Access requests waiting on a manager who is deactivated or moved to
    another role, and an employee's waiting requests when their manager changes, go to whoever
    now approves them (their manager, else an admin), who is told;
  * every change is written to the audit log.
Forgotten passwords: the person resets their HelpDesk password from "Forgot password?" on the sign-in
page (routers/forgot_password.py), or IT support helps from a ticket.
"""
import re
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from pydantic import BaseModel, StringConstraints
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import get_db, get_engine
from app.deps import require_roles
from app.mock_apis import log_action
from app.mock_apis.directory import pick_access_approver
from app.mock_apis.it_system import generate_temporary_password
from app.models.user import User
from app.notify import notify, notify_role
from app.routers.hr_cases import _add_message as add_case_message
from app.routers.tickets import _event as add_ticket_event
from app.security import hash_password

router = APIRouter(prefix="/api/admin/users", tags=["users"])
_admin = require_roles("admin")

Role = Literal["employee", "manager", "it_support", "hr", "admin"]
ROLE_LABEL = {"employee": "Employee", "manager": "Manager", "it_support": "IT support", "hr": "HR", "admin": "Admin"}
NEW_USER_PASSWORD_DAYS = 7
# Yearly entitlements from the HR policy articles (annual, sick, casual; parental = 16 weeks).
STANDARD_LEAVE = (("annual", 24), ("sick", 12), ("casual", 7), ("parental", 112))
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
Email = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=5, max_length=200)]
Department = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]


class PersonCreate(BaseModel):
    name: Name
    email: Email
    role: Role
    department: Department
    title: Title = ""
    manager_id: str | None = None  # "Reports to": an active manager


class PersonUpdate(BaseModel):
    name: Name | None = None
    email: Email | None = None
    role: Role | None = None
    department: Department | None = None
    title: Title | None = None
    manager_id: str | None = None  # send null to clear it


_SELECT = """SELECT id, name, email, role, department, title, is_active,
                    must_change_password, temp_password_expires_at, created_at, manager_id,
                    (SELECT m.name FROM users m WHERE m.id = users.manager_id) AS manager_name
             FROM users"""


def _shape(row: dict) -> dict:
    person = dict(row)
    person["id"] = str(person["id"])
    person["manager_id"] = str(person["manager_id"]) if person.get("manager_id") else None
    # Still on the first password from the People page (or a reset): hasn't chosen their own yet.
    person["first_sign_in_pending"] = bool(person.pop("must_change_password"))
    return person


def _load(db: Session, user_id: str) -> dict:
    try:
        row = db.execute(text(_SELECT + " WHERE id = :id"), {"id": user_id}).mappings().first()
    except Exception:  # noqa: BLE001 - a malformed id is just "not found"
        db.rollback()
        row = None
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Person not found")
    return dict(row)


def _check_work_email(db: Session, email: str, except_id: str | None = None) -> None:
    if not EMAIL_RE.match(email):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The work email doesn't look like an email address.")
    taken = db.execute(
        text("""SELECT 1 FROM users WHERE lower(email) = :e
                  AND (CAST(:me AS uuid) IS NULL OR id <> CAST(:me AS uuid))"""),
        {"e": email.lower(), "me": except_id},
    ).first()
    if taken:
        raise HTTPException(status.HTTP_409_CONFLICT, "Someone already has this work email.")


def _other_active_admins(db: Session, user_id: str) -> int:
    return db.execute(
        text("SELECT count(*) FROM users WHERE role = 'admin' AND is_active AND id <> :id"), {"id": user_id}
    ).scalar_one()


NOTHING_RELEASED = {"tickets": [], "hr_cases": [], "ticket_teams": {}}


def _check_reports_to(db: Session, manager_id: str | None, person_id: str | None) -> str | None:
    """A valid "Reports to": an active manager who isn't the person and doesn't report to them."""
    if not manager_id:
        return None
    try:
        row = db.execute(text("SELECT id, role, is_active, manager_id FROM users WHERE id = CAST(:id AS uuid)"),
                         {"id": manager_id}).mappings().first()
    except Exception:  # noqa: BLE001 - a malformed id is just "not found"
        db.rollback()
        row = None
    if not row or row["role"] != "manager" or not row["is_active"]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "\"Reports to\" must be an active manager.")
    if person_id and str(row["id"]) == str(person_id):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Someone can't report to themselves.")
    if person_id and row["manager_id"] and str(row["manager_id"]) == str(person_id):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "That manager reports to this person.")
    return str(row["id"])


def _reroute_waiting_requests(approver_id: str | None = None, requester_id: str | None = None) -> list[dict]:
    """Access requests still waiting (on this approver, or from this requester) go to whoever now
    approves them: the requester's manager, else an admin. Run after the change is committed.
    Returns what moved, for the audit log; the new approvers are told."""
    if not approver_id and not requester_id:
        return []
    with get_engine().connect() as conn:
        rows = conn.execute(
            text("""SELECT a.id, a.requester_id, a.approver_id, a.payload, u.name AS requester_name
                      FROM approvals a JOIN users u ON u.id = a.requester_id
                     WHERE a.status = 'pending'
                       AND (a.approver_id = CAST(:a AS uuid) OR a.requester_id = CAST(:r AS uuid))"""),
            {"a": approver_id, "r": requester_id},
        ).mappings().all()
    moved = []
    for row in rows:
        new = pick_access_approver(str(row["requester_id"]))
        if not new or str(new["id"]) == str(row["approver_id"]):
            continue
        with get_engine().begin() as conn:
            conn.execute(text("UPDATE approvals SET approver_id = :n WHERE id = :id AND status = 'pending'"),
                         {"n": str(new["id"]), "id": str(row["id"])})
        payload = row["payload"] or {}
        what = f"{payload.get('access_level', '')} access to {payload.get('system', 'a system')}".strip()
        notify(str(new["id"]), "approval_pending", f"{row['requester_name']} needs your approval",
               f"{row['requester_name']} has asked for {what}. It now comes to you. Please approve or reject it in Approvals.",
               link="/app/approvals")
        moved.append({"approval": str(row["id"]), "to": new["name"]})
    return moved


def _release_work(db: Session, person: dict, reason: str, tickets: bool = True, hr_cases: bool = True) -> dict:
    """Puts the person's open tickets and/or HR cases back in their team's queue, with an internal
    note saying why. Returns what was released (ticket numbers per team, for the notification)."""
    released = {"tickets": [], "hr_cases": [], "ticket_teams": {}}
    if tickets:
        rows = db.execute(
            text("""UPDATE tickets SET assignee_id = NULL,
                           status = CASE WHEN status = 'in_progress' THEN 'open' ELSE status END
                    WHERE assignee_id = :id AND status NOT IN ('resolved', 'closed')
                    RETURNING id, number, category"""),
            {"id": person["id"]},
        ).all()
        for ticket_id, number, category in rows:
            add_ticket_event(db, str(ticket_id), "HelpDesk", "assigned",
                             f"Returned to the team queue: {person['name']} {reason}.", internal=True)
            released["tickets"].append(number)
            released["ticket_teams"].setdefault("hr" if category == "HR" else "it_support", []).append(number)
    if hr_cases:
        rows = db.execute(
            text("""UPDATE hr_cases SET assigned_hr_id = NULL, updated_at = now()
                    WHERE assigned_hr_id = :id AND status NOT IN ('resolved', 'closed')
                    RETURNING id, number"""),
            {"id": person["id"]},
        ).all()
        for case_id, number in rows:
            add_case_message(db, str(case_id), None, "system",
                             "This case is waiting for an HR person to pick it up again.")
            released["hr_cases"].append(number)
    return released


def _tell_team(person: dict, released: dict) -> None:
    """Background task: tells the team that owns the work that it is back in their queue."""
    for team, numbers in released["ticket_teams"].items():
        count = len(numbers)
        notify_role(team, "ticket", f"{count} ticket{'s' if count > 1 else ''} back in your queue",
                    f"{', '.join(numbers)} {'were' if count > 1 else 'was'} assigned to {person['name']} "
                    "and now need someone to take them.", link="/app/tickets")
    if released["hr_cases"]:
        count = len(released["hr_cases"])
        notify_role("hr", "hr_case", f"{count} private case{'s' if count > 1 else ''} need an HR person",
                    f"{', '.join(released['hr_cases'])} {'were' if count > 1 else 'was'} handled by {person['name']} "
                    "and now need someone to pick them up.", link="/app/hr-cases")


# ---------------------------------------------------------------------------------- endpoints

@router.get("")
def list_people(q: str = "", role: Role | None = None,
                state: Literal["active", "deactivated", "all"] = "all",
                current_user: User = Depends(_admin), db: Session = Depends(get_db)):
    where, params = [], {}
    if q.strip():
        where.append("(name ILIKE :like OR email ILIKE :like)")
        params["like"] = f"%{q.strip()}%"
    if role:
        where.append("role = :role")
        params["role"] = role
    if state != "all":
        where.append("is_active" if state == "active" else "NOT is_active")
    clause = f" WHERE {' AND '.join(where)}" if where else ""
    rows = db.execute(text(_SELECT + clause + " ORDER BY is_active DESC, name"), params).mappings().all()
    departments = db.execute(text("SELECT DISTINCT department FROM users ORDER BY department")).scalars().all()
    managers = db.execute(text("SELECT id, name FROM users WHERE role = 'manager' AND is_active ORDER BY name")).mappings().all()
    return {"people": [_shape(dict(r)) for r in rows], "departments": departments,
            "managers": [{"id": str(m["id"]), "name": m["name"]} for m in managers]}


@router.post("", status_code=201)
def add_person(body: PersonCreate, current_user: User = Depends(_admin), db: Session = Depends(get_db)):
    _check_work_email(db, body.email)
    manager_id = _check_reports_to(db, body.manager_id, None)
    password = generate_temporary_password()
    expires_at = datetime.now(timezone.utc) + timedelta(days=NEW_USER_PASSWORD_DAYS)
    user_id = str(db.execute(
        text("""INSERT INTO users (name, email, password_hash, role, department, title, avatar_seed,
                                   must_change_password, temp_password_expires_at, manager_id)
                VALUES (:name, :email, :hash, :role, :dept, :title, :seed, true, :expires, :manager)
                RETURNING id"""),
        {"name": body.name, "email": body.email, "hash": hash_password(password), "role": body.role,
         "dept": body.department, "title": body.title, "seed": body.email.split("@")[0],
         "expires": expires_at, "manager": manager_id},
    ).scalar_one())
    for leave_type, days in STANDARD_LEAVE:
        db.execute(
            text("""INSERT INTO leave_balances (user_id, leave_type, total_days, used_days)
                    VALUES (:u, :t, :d, 0)"""),
            {"u": user_id, "t": leave_type, "d": days},
        )
    db.commit()
    log_action(str(current_user.id), "user_created", "user", user_id,
               {"name": body.name, "email": body.email, "role": body.role, "department": body.department,
                **({"reports_to": _load(db, user_id)["manager_name"]} if manager_id else {})})
    return {"person": _shape(_load(db, user_id)), "temporary_password": password, "expires_at": expires_at.isoformat()}


@router.patch("/{user_id}")
def edit_person(user_id: str, body: PersonUpdate, background: BackgroundTasks,
                current_user: User = Depends(_admin), db: Session = Depends(get_db)):
    old = _load(db, user_id)
    sent = body.model_dump(exclude_unset=True)
    changes = {k: v for k, v in sent.items() if v is not None or k == "manager_id"}
    if "manager_id" in changes:
        changes["manager_id"] = _check_reports_to(db, changes["manager_id"], user_id)
    old_manager = str(old["manager_id"]) if old.get("manager_id") else None
    changes = {k: v for k, v in changes.items() if v != (old_manager if k == "manager_id" else old[k])}
    if not changes:
        return {"person": _shape(old), "released": NOTHING_RELEASED}

    if "role" in changes:
        if user_id == str(current_user.id):
            raise HTTPException(status.HTTP_409_CONFLICT, "You can't change your own role. Ask another admin.")
        if old["role"] == "admin" and old["is_active"] and _other_active_admins(db, user_id) == 0:
            raise HTTPException(status.HTTP_409_CONFLICT, "This is the only active admin. Make someone else an admin first.")
    if "email" in changes:
        _check_work_email(db, changes["email"], except_id=user_id)

    db.execute(
        text(f"UPDATE users SET {', '.join(f'{k} = :{k}' for k in changes)} WHERE id = :id"),
        {**changes, "id": user_id},
    )
    released = NOTHING_RELEASED
    if "role" in changes:
        # Admins can work any ticket, so moving to admin keeps them; only HR can handle HR cases.
        released = _release_work(db, old, f"moved from {ROLE_LABEL[old['role']]} to {ROLE_LABEL[changes['role']]}",
                                 tickets=changes["role"] != "admin", hr_cases=old["role"] == "hr")
    db.commit()
    # Requests waiting on someone who is no longer a manager, or on this person's old manager.
    moved = []
    if "role" in changes and old["role"] == "manager":
        moved += _reroute_waiting_requests(approver_id=user_id)
    if "manager_id" in changes:
        moved += _reroute_waiting_requests(requester_id=user_id)
    # Before -> after for the audit log ("Reports to" by name, not id).
    before_after = {k: [old[k], v] for k, v in changes.items() if k != "manager_id"}
    if "manager_id" in changes:
        before_after["manager_id"] = [old.get("manager_name"), _load(db, user_id)["manager_name"]]
    log_action(str(current_user.id), "user_updated", "user", user_id,
               {"name": old["name"], "changed": sorted(changes), "changes": before_after,
                **({"role": f"{old['role']} -> {changes['role']}"} if "role" in changes else {}),
                "released_tickets": released["tickets"], "released_hr_cases": released["hr_cases"],
                **({"requests_moved": len(moved)} if moved else {})})
    background.add_task(_tell_team, old, released)
    return {"person": _shape(_load(db, user_id)), "released": released, "requests_moved": moved}


@router.post("/{user_id}/deactivate")
def deactivate_person(user_id: str, background: BackgroundTasks,
                      current_user: User = Depends(_admin), db: Session = Depends(get_db)):
    person = _load(db, user_id)
    if user_id == str(current_user.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "You can't deactivate your own account.")
    if not person["is_active"]:
        return {"person": _shape(person), "released": NOTHING_RELEASED}
    if person["role"] == "admin" and _other_active_admins(db, user_id) == 0:
        raise HTTPException(status.HTTP_409_CONFLICT, "This is the only active admin. Make someone else an admin first.")
    db.execute(text("UPDATE users SET is_active = false WHERE id = :id"), {"id": user_id})
    released = _release_work(db, person, "was deactivated")
    db.commit()
    moved = _reroute_waiting_requests(approver_id=user_id)  # nobody waits on someone who has left
    log_action(str(current_user.id), "user_deactivated", "user", user_id,
               {"name": person["name"], "email": person["email"],
                "released_tickets": released["tickets"], "released_hr_cases": released["hr_cases"],
                **({"requests_moved": len(moved)} if moved else {})})
    background.add_task(_tell_team, person, released)
    return {"person": _shape(_load(db, user_id)), "released": released, "requests_moved": moved}


@router.post("/{user_id}/reactivate")
def reactivate_person(user_id: str, current_user: User = Depends(_admin), db: Session = Depends(get_db)):
    person = _load(db, user_id)
    if not person["is_active"]:
        db.execute(text("UPDATE users SET is_active = true WHERE id = :id"), {"id": user_id})
        db.commit()
        log_action(str(current_user.id), "user_reactivated", "user", user_id,
                   {"name": person["name"], "email": person["email"]})
    return {"person": _shape(_load(db, user_id))}
