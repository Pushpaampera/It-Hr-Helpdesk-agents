"""Phase 4: JWT login/logout/me. Role checks are enforced server-side (app/deps.py), never
only in the UI.

Temporary passwords (issued by IT support from a ticket, see app/mock_apis/it_system.py, or
for a new person) work for a limited time and only to choose a new password: signing in with
one returns `must_change_password: true` and a token that is good for nothing but
POST /api/auth/change-password (enforced in app/deps.py).

Sign-in is throttled (app/login_guard.py): too many wrong passwords for one account or from one
computer block further tries for a while, and an unknown email takes as long to refuse as a wrong
password, so the answer never reveals which accounts exist."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.login_guard import clear_failures, client_ip, ensure_not_blocked, record_failure
from app.mock_apis import log_action
from app.models.user import User
from app.security import create_access_token, hash_password, password_problem, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    email: str
    password: str


class UserOut(BaseModel):
    id: str
    name: str
    email: str
    role: str
    department: str
    title: str
    manager_id: str | None = None
    # True only for a session signed in with a temporary password: the app shows nothing but
    # the "choose a new password" screen.
    must_change_password: bool = False


def _user_out(user: User) -> UserOut:
    return UserOut(
        id=str(user.id), name=user.name, email=user.email, role=user.role,
        department=user.department, title=user.title,
        manager_id=str(user.manager_id) if user.manager_id else None,
        must_change_password=bool(getattr(user, "password_change_required", False)),
    )


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# Checked against when the email has no account, so that answer takes as long as a wrong password.
_DUMMY_HASH = hash_password("no-such-account")


@router.post("/login", response_model=LoginResponse)
def login(req: LoginRequest, request: Request, db: Session = Depends(get_db)):
    email = req.email.strip()
    throttle_key, ip = email.lower(), client_ip(request)
    ensure_not_blocked(db, throttle_key, ip)
    user = db.execute(text("SELECT * FROM users WHERE email = :email"), {"email": email}).mappings().first()
    password_ok = verify_password(req.password, user["password_hash"] if user else _DUMMY_HASH)
    if user is None or not password_ok:
        record_failure(db, throttle_key, ip)
        _sign_in_failed(user, throttle_key, ip, "unknown_account" if user is None else "wrong_password")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    clear_failures(db, throttle_key)
    if not user["is_active"]:
        _sign_in_failed(user, throttle_key, ip, "deactivated")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This account is deactivated")

    must_change = bool(user["must_change_password"])
    expires = user["temp_password_expires_at"]
    if must_change and expires and datetime.now(timezone.utc) > expires:
        _sign_in_failed(user, throttle_key, ip, "temporary_password_expired")
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "This temporary password has expired. Choose Forgot password? to reset it with a code sent to "
            "your work email, or ask IT support for a new one.",
        )

    token = create_access_token(subject=str(user["id"]), role=user["role"], name=user["name"],
                                password_change_only=must_change)
    log_action(str(user["id"]), "signed_in", "user", str(user["id"]),
               {"with_temporary_password": True} if must_change else {}, ip=ip)
    return LoginResponse(
        access_token=token,
        user=UserOut(
            id=str(user["id"]), name=user["name"], email=user["email"], role=user["role"],
            department=user["department"], title=user["title"],
            manager_id=str(user["manager_id"]) if user["manager_id"] else None,
            must_change_password=must_change,
        ),
    )


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


@router.post("/change-password", response_model=LoginResponse)
def change_password(req: ChangePasswordRequest, current_user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    """Chooses a new password: required after signing in with a temporary one, and open to
    anyone from My profile. Returns a normal, full session token."""
    if not verify_password(req.current_password, current_user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Your current (temporary) password isn't right." if current_user.must_change_password
                            else "Your current password isn't right.")
    if current_user.must_change_password and current_user.temp_password_expires_at \
            and datetime.now(timezone.utc) > current_user.temp_password_expires_at:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "This temporary password has expired. Choose Forgot password? on the sign-in page, "
                            "or ask IT support for a new one.")
    if problem := password_problem(req.new_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, problem)
    if req.new_password == req.current_password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Please choose a password different from the temporary one." if current_user.must_change_password
                            else "Please choose a new password, different from your current one.")

    current_user.password_hash = hash_password(req.new_password)
    current_user.must_change_password = False
    current_user.temp_password_expires_at = None
    current_user.password_change_required = False
    db.commit()
    log_action(str(current_user.id), "change_password", "user", str(current_user.id), {})

    token = create_access_token(subject=str(current_user.id), role=current_user.role, name=current_user.name)
    return LoginResponse(access_token=token, user=_user_out(current_user))


@router.post("/logout")
def logout(request: Request, current_user: User = Depends(get_current_user)):
    # JWTs are stateless and not server-tracked (no deny-list): the frontend drops the token.
    # This only records the sign-out in the audit log.
    log_action(str(current_user.id), "signed_out", "user", str(current_user.id), {}, ip=client_ip(request))
    return {"success": True}


def _sign_in_failed(user, email: str, ip: str, reason: str) -> None:
    """Audit entry for a refused sign-in. Attempts while blocked aren't written (the block itself
    is, once: login_guard's `login_locked`), so wrong passwords can't flood the log."""
    log_action(str(user["id"]) if user else None, "sign_in_failed", "user", str(user["id"]) if user else None,
               {"email": email, "reason": reason}, ip=ip)


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)):
    return _user_out(current_user)
