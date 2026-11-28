""""Forgot password?" on the sign-in page: the HelpDesk's own password, reset without signing in.

  POST /api/auth/forgot-password          {email}                     a 6-digit code to the WORK email
  POST /api/auth/forgot-password/reset    {email, code, new_password} the code + a new password
  POST /api/auth/forgot-password/it-help  {email}                     "I can't open my email": an IT ticket

Passwords for anything else (Microsoft 365 / Outlook / Teams, Windows, Git...) aren't reset here:
the assistant raises an IT ticket for those (app/agents/password_help.py).

Rules:
  * The answer never says whether an email has an account: the same reply every time, and the
    email / ticket work happens in the background, so it doesn't take longer when one exists.
  * Codes go only to the work email on the account (never a personal one). A code works for
    CODE_MINUTES, once; a new code replaces the old one; MAX_WRONG_CODES wrong tries end it.
    Only a keyed hash of it is stored (sign_in_codes).
  * Limits (password_help_requests): MAX_CODES_PER_EMAIL codes and MAX_IT_HELP_PER_EMAIL IT
    requests per email, and MAX_REQUESTS_PER_IP per computer, every LIMIT_WINDOW_MINUTES. A wrong
    code counts as a failed sign-in (app/login_guard.py), so guessing is blocked like guessing a
    password.
  * Changing the password clears the sign-in lockout and tells the person (bell + email). Every
    step is in the audit log ("Passwords" area).
"""
import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.agents import ticketing
from app.config import get_settings
from app.db import get_db, get_engine
from app.login_guard import clear_failures, client_ip, ensure_not_blocked, record_failure
from app.mock_apis import log_action
from app.notify import notify, send_email
from app.security import hash_password, password_problem

router = APIRouter(prefix="/api/auth/forgot-password", tags=["auth"])

CODE_MINUTES = 10
MAX_WRONG_CODES = 5
LIMIT_WINDOW_MINUTES = 15
MAX_CODES_PER_EMAIL = 3
MAX_IT_HELP_PER_EMAIL = 2
MAX_REQUESTS_PER_IP = 20

CODE_SENT_REPLY = (
    f"If that email has a HelpDesk account, we've sent a 6-digit code to it. It works for {CODE_MINUTES} minutes."
)
IT_HELP_REPLY = (
    "If that email has a HelpDesk account, we've asked IT support to help you. They'll check it's really you "
    "(for example by phone or in person) and then help you sign in."
)
WRONG_CODE = "That code isn't right, or it has expired. Check the latest email, or ask for a new code."
IT_HELP_QUESTION = "I forgot my HelpDesk password and can't open my work email to get the code."
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class EmailRequest(BaseModel):
    email: str = ""


class ResetRequest(BaseModel):
    email: str = ""
    code: str = ""
    new_password: str = ""


def _clean_email(raw: str) -> str:
    email = (raw or "").strip().lower()
    if len(email) > 254 or not _EMAIL.match(email):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Please type your work email address.")
    return email


def _active_user(conn, email: str) -> dict | None:
    row = conn.execute(text("SELECT id, name, email FROM users WHERE lower(email) = :e AND is_active"),
                       {"e": email}).mappings().first()
    return dict(row) if row else None


def _hash(code_id: str, code: str) -> str:
    key = get_settings().JWT_SECRET.encode()
    return hmac.new(key, f"sign-in:{code_id}:{code}".encode(), hashlib.sha256).hexdigest()


def _count_and_check(db: Session, email: str, ip: str, kind: str) -> None:
    """Records this press and refuses it (429) once the email or the computer is over its limit.
    Counted the same for every email typed, with or without an account."""
    per_email = MAX_CODES_PER_EMAIL if kind == "code" else MAX_IT_HELP_PER_EMAIL
    by_email, by_ip = db.execute(
        text("""SELECT count(*) FILTER (WHERE email = :e AND kind = :k), count(*) FILTER (WHERE ip = :ip)
                FROM password_help_requests WHERE created_at > now() - make_interval(mins => :w)"""),
        {"e": email, "k": kind, "ip": ip, "w": LIMIT_WINDOW_MINUTES},
    ).one()
    if by_email >= per_email or by_ip >= MAX_REQUESTS_PER_IP:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"That's been asked a few times already. Please wait {LIMIT_WINDOW_MINUTES} minutes and try again, "
            "or use the latest code you were sent.",
            headers={"Retry-After": str(LIMIT_WINDOW_MINUTES * 60)},
        )
    db.execute(text("INSERT INTO password_help_requests (email, ip, kind) VALUES (:e, :ip, :k)"),
               {"e": email, "ip": ip, "k": kind})
    db.execute(text("DELETE FROM password_help_requests WHERE created_at < now() - interval '1 day'"))
    db.commit()


# ---------------------------------------------------------------- 1. email a code

def _send_code(email: str) -> None:
    """Background: if the email has an active account, a fresh code (earlier ones stop working)
    goes to that work email. Nothing happens for an unknown email."""
    with get_engine().begin() as conn:
        user = _active_user(conn, email)
        if not user:
            return
        code = f"{secrets.randbelow(10 ** 6):06d}"
        conn.execute(text("UPDATE sign_in_codes SET code_hash = NULL WHERE user_id = :u AND code_hash IS NOT NULL"),
                     {"u": user["id"]})
        code_id = conn.execute(
            text("INSERT INTO sign_in_codes (user_id, expires_at) VALUES (:u, :exp) RETURNING id"),
            {"u": user["id"], "exp": datetime.now(timezone.utc) + timedelta(minutes=CODE_MINUTES)},
        ).scalar_one()
        conn.execute(text("UPDATE sign_in_codes SET code_hash = :h WHERE id = :id"),
                     {"h": _hash(str(code_id), code), "id": code_id})
    first_name = (user["name"] or "there").split(" ")[0]
    body = (
        f"Your code to reset your HelpDesk password is: {code}\n"
        f"Type it on the HelpDesk sign-in page, with your new password. It works for {CODE_MINUTES} minutes and only once.\n"
        "Never share this code with anyone, IT support included.\n"
        "If you didn't ask for it, you can ignore this email: your password hasn't changed."
    )
    sent, _ = send_code_email(user["email"], first_name, body)
    uid = str(user["id"])
    if sent == "sent":
        log_action(uid, "password_reset_code_sent", "user", uid,
                   {"sent_to": "work email", "valid_minutes": CODE_MINUTES, "page": "sign-in page"})
    else:
        log_action(uid, "password_reset_email_failed", "user", uid, {"page": "sign-in page", "status": sent})


def send_code_email(address: str, name: str, body: str) -> tuple[str, str | None]:
    """Sends the code email. Replaced in tests (they never send real email)."""
    return send_email(address, name, "Your HelpDesk password reset code", body)


@router.post("")
def request_code(req: EmailRequest, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    email = _clean_email(req.email)
    _count_and_check(db, email, client_ip(request), "code")
    background.add_task(_send_code, email)
    return {"message": CODE_SENT_REPLY}


# ---------------------------------------------------------------- 2. the code + a new password

@router.post("/reset")
def reset_with_code(req: ResetRequest, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    email = _clean_email(req.email)
    ip = client_ip(request)
    ensure_not_blocked(db, email, ip)
    if problem := password_problem(req.new_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, problem)
    code = re.sub(r"\D", "", req.code or "")

    user = _active_user(db, email)
    row = db.execute(
        text("""SELECT id, code_hash, expires_at, attempts FROM sign_in_codes
                WHERE user_id = :u AND code_hash IS NOT NULL AND used_at IS NULL
                ORDER BY created_at DESC LIMIT 1"""), {"u": user["id"]},
    ).mappings().first() if user else None
    right = bool(row and len(code) == 6 and row["expires_at"] > datetime.now(timezone.utc)
                 and hmac.compare_digest(row["code_hash"], _hash(str(row["id"]), code)))

    if not right:
        if row:
            attempts = row["attempts"] + 1
            # Too many wrong tries: this code stops working (a new one can be asked for).
            spent = ", code_hash = NULL" if attempts >= MAX_WRONG_CODES else ""
            db.execute(text(f"UPDATE sign_in_codes SET attempts = :a{spent} WHERE id = :id"),
                       {"a": attempts, "id": row["id"]})
            db.commit()
        record_failure(db, email, ip)
        if user:
            log_action(str(user["id"]), "password_reset_wrong_code", "user", str(user["id"]),
                       {"page": "sign-in page", "ip": ip})
        raise HTTPException(status.HTTP_400_BAD_REQUEST, WRONG_CODE)

    uid = str(user["id"])
    db.execute(text("""UPDATE users SET password_hash = :h, must_change_password = false,
                       temp_password_expires_at = NULL WHERE id = :u"""),
               {"h": hash_password(req.new_password), "u": uid})
    db.execute(text("UPDATE sign_in_codes SET code_hash = NULL, used_at = now() WHERE id = :id"), {"id": row["id"]})
    db.execute(text("UPDATE sign_in_codes SET code_hash = NULL WHERE user_id = :u AND code_hash IS NOT NULL"), {"u": uid})
    db.commit()
    clear_failures(db, email)
    log_action(uid, "password_reset_done", "user", uid, {"page": "sign-in page", "with": "code sent to work email"}, ip=ip)
    background.add_task(
        notify, uid, "password_reset", "Your HelpDesk password was changed",
        "Your HelpDesk password was changed on the sign-in page, using a code sent to your work email. "
        "If this wasn't you, contact IT support right away.",
        "/app", True,
    )
    return {"success": True}


# ---------------------------------------------------------------- 3. can't open the email: IT support

def _ask_it_support(email: str) -> None:
    """Background: an IT ticket for an active account, unless one is already open."""
    with get_engine().connect() as conn:
        user = _active_user(conn, email)
        if not user:
            return
        open_one = conn.execute(
            text("""SELECT number FROM tickets WHERE user_id = :u AND context->>'kind' = 'helpdesk_password'
                    AND status NOT IN ('resolved', 'closed') LIMIT 1"""), {"u": user["id"]},
        ).scalar()
    uid = str(user["id"])
    if open_one:
        return
    context = {
        "original_question": IT_HELP_QUESTION, "route": "IT", "sources": [], "kind": "helpdesk_password",
        "source": "sign_in_page",
        "summary_note": (
            "Asked from the HelpDesk sign-in page, without signing in, so it may not really be them. Please confirm "
            "who they are (for example by phone or in person), then use \"Issue temporary password\" on this ticket "
            "and give it to them yourself. Never send it by email or write it on the ticket."
        ),
    }
    result = ticketing.create_ticket(uid, None, "IT", IT_HELP_QUESTION, context, priority="high", source="sign_in_page")
    ticketing.announce_new_ticket(
        result, IT_HELP_QUESTION,
        body=(f"{user['name']} can't sign in to the HelpDesk and can't open their work email to get a reset code. "
              "Please confirm it's really them, then issue a temporary password from the ticket."),
    )
    notify(uid, "password_help", "IT support will help you sign in",
           f"Someone asked IT support, from the HelpDesk sign-in page, to help you sign in (ticket {result['number']}). "
           "They'll check it's really you first. If this wasn't you, tell IT support.",
           link=f"/app/tickets?ticket={result['ticket_id']}", important=True)
    log_action(uid, "password_reset_it_help", "ticket", result["ticket_id"],
               {"page": "sign-in page", "ticket": result["number"], "reason": "can't open their work email"})


@router.post("/it-help")
def ask_it_support(req: EmailRequest, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    email = _clean_email(req.email)
    _count_and_check(db, email, client_ip(request), "it_help")
    background.add_task(_ask_it_support, email)
    return {"message": IT_HELP_REPLY}
