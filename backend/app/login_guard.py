"""Sign-in throttling, used by POST /api/auth/login (app/routers/auth.py).

Too many wrong passwords within LOGIN_WINDOW_MINUTES block further tries (HTTP 429, with a
Retry-After header) until the window has passed:
  * per account (LOGIN_MAX_FAILURES_PER_ACCOUNT, default 5): stops guessing one person's password;
  * per computer (LOGIN_MAX_FAILURES_PER_IP, default 20): stops one machine trying many accounts.
An email address that has no account counts exactly like a real one, so the answer never reveals
which accounts exist. A successful sign-in clears that account's failures. Failures live in the
`login_attempts` table (migration 0014), so the limits survive a restart.

Behind a proxy or load balancer, uvicorn must run with --proxy-headers (and
--forwarded-allow-ips) so the visitor's real address is used; otherwise every visitor shares the
proxy's address and one person's mistakes would block everyone (docs/05_RUNBOOK.md).
"""
import math

from fastapi import HTTPException, Request, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.mock_apis import log_action

# The seconds until the given account / computer may try again, or no row while it isn't blocked.
# The block lifts when the oldest of its latest `limit` failures leaves the window. Uses the
# database clock throughout, the same one that stamped the failures.
_BLOCKED_FOR = """
    SELECT CEIL(EXTRACT(EPOCH FROM min(created_at) + make_interval(mins => :window) - now()))
    FROM (SELECT created_at FROM login_attempts
          WHERE {column} = :value AND created_at > now() - make_interval(mins => :window)
          ORDER BY created_at DESC LIMIT :limit) latest
    HAVING count(*) >= :limit
"""


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _limits() -> tuple[tuple[str, int, str], ...]:
    s = get_settings()
    return (("email", s.LOGIN_MAX_FAILURES_PER_ACCOUNT, "account"), ("ip", s.LOGIN_MAX_FAILURES_PER_IP, "device"))


def _wait_text(seconds: int) -> str:
    minutes = max(1, math.ceil(seconds / 60))
    return "1 minute" if minutes == 1 else f"{minutes} minutes"


def ensure_not_blocked(db: Session, email: str, ip: str) -> None:
    """Raises 429 while this account or this computer has too many recent failed sign-ins."""
    window = get_settings().LOGIN_WINDOW_MINUTES
    for column, limit, kind in _limits():
        value = email if column == "email" else ip
        seconds = db.execute(text(_BLOCKED_FOR.format(column=column)),
                             {"value": value, "window": window, "limit": limit}).scalar()
        if seconds is not None and seconds > 0:
            wait = _wait_text(int(seconds))
            message = (f"Too many failed sign-in attempts for this account. Please wait {wait} and try again, "
                       "or ask IT support to reset your password." if kind == "account" else
                       f"Too many failed sign-in attempts from this device. Please wait {wait} and try again.")
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, message, headers={"Retry-After": str(int(seconds))})


def record_failure(db: Session, email: str, ip: str) -> None:
    """Stores one failed sign-in; the one that reaches a limit is written to the audit log."""
    window = get_settings().LOGIN_WINDOW_MINUTES
    db.execute(text("INSERT INTO login_attempts (email, ip) VALUES (:email, :ip)"), {"email": email, "ip": ip})
    db.execute(text("DELETE FROM login_attempts WHERE created_at < now() - interval '1 day'"))
    counts = db.execute(
        text("""SELECT count(*) FILTER (WHERE email = :email), count(*) FILTER (WHERE ip = :ip)
                FROM login_attempts WHERE created_at > now() - make_interval(mins => :window)"""),
        {"email": email, "ip": ip, "window": window},
    ).one()
    db.commit()
    for (column, limit, kind), count in zip(_limits(), counts, strict=True):
        if count == limit:
            log_action(None, "login_locked", "login", None,
                       {"blocked": kind, "email": email, "ip": ip, "failures": count, "minutes": window})


def clear_failures(db: Session, email: str) -> None:
    db.execute(text("DELETE FROM login_attempts WHERE email = :email"), {"email": email})
    db.commit()
