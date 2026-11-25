"""Sign-in throttling (app/login_guard.py), security headers and production-mode checks
(app/main.py, app/config.py). Requires a migrated + seeded database. Every failed sign-in these
tests record is deleted afterwards, so no demo account stays locked."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.main as main_module
from app.config import DEV_JWT_SECRET, get_settings, is_production, production_setting_problem
from app.db import check_db_connection, get_engine
from app.main import app

client = TestClient(app)  # every request comes from the address "testclient"
PASSWORD = "Demo@1234"
EMMA, IVAN = "emma.employee@acme.test", "ivan.it@acme.test"
UNKNOWN = "nobody@throttle.test"


def _db_available() -> bool:
    ok, _ = check_db_connection()
    return ok


pytestmark = pytest.mark.skipif(not _db_available(), reason="requires a seeded database")


def _forget_attempts() -> None:
    with get_engine().begin() as conn:
        conn.execute(text("DELETE FROM login_attempts WHERE ip = 'testclient' OR email LIKE '%@throttle.test'"))
        conn.execute(text("DELETE FROM audit_log WHERE action = 'login_locked' AND detail->>'ip' = 'testclient'"))


@pytest.fixture(autouse=True)
def _clean_slate():
    settings = get_settings()
    saved = (settings.LOGIN_MAX_FAILURES_PER_ACCOUNT, settings.LOGIN_MAX_FAILURES_PER_IP, settings.LOGIN_WINDOW_MINUTES)
    settings.LOGIN_MAX_FAILURES_PER_ACCOUNT, settings.LOGIN_MAX_FAILURES_PER_IP, settings.LOGIN_WINDOW_MINUTES = 5, 20, 15
    _forget_attempts()
    yield
    settings.LOGIN_MAX_FAILURES_PER_ACCOUNT, settings.LOGIN_MAX_FAILURES_PER_IP, settings.LOGIN_WINDOW_MINUTES = saved
    _forget_attempts()


def _login(email: str, password: str):
    return client.post("/api/auth/login", json={"email": email, "password": password})


# ---------------------------------------------------------------------------------- throttling

def test_five_wrong_passwords_lock_the_account():
    for _ in range(5):
        assert _login(EMMA, "wrong-password").status_code == 401
    res = _login(EMMA, PASSWORD)  # even the right password is refused while locked
    assert res.status_code == 429
    assert res.json()["detail"].startswith("Too many failed sign-in attempts for this account. Please wait 15 minutes")
    assert 1 <= int(res.headers["Retry-After"]) <= 15 * 60
    # Other people are not affected.
    assert _login(IVAN, PASSWORD).status_code == 200


def test_an_unknown_email_is_treated_exactly_like_a_real_one():
    for _ in range(5):
        res = _login(UNKNOWN, "wrong-password")
        assert (res.status_code, res.json()["detail"]) == (401, "Invalid email or password")
    res = _login(UNKNOWN, "wrong-password")
    assert res.status_code == 429
    assert "for this account" in res.json()["detail"]


def test_a_successful_sign_in_clears_the_count():
    for _ in range(4):
        _login(EMMA, "wrong-password")
    assert _login(EMMA, PASSWORD).status_code == 200
    for _ in range(4):
        assert _login(EMMA, "wrong-password").status_code == 401
    assert _login(EMMA, PASSWORD).status_code == 200


def test_changing_the_letter_case_does_not_get_round_the_lock():
    for email in ("Emma.Employee@acme.test", "EMMA.EMPLOYEE@ACME.TEST", EMMA, " emma.employee@acme.test ", EMMA):
        _login(email, "wrong-password")
    assert _login(EMMA, PASSWORD).status_code == 429


def test_one_computer_trying_many_accounts_is_blocked():
    get_settings().LOGIN_MAX_FAILURES_PER_IP = 3
    for n in range(3):
        assert _login(f"person{n}@throttle.test", "wrong-password").status_code == 401
    res = _login(IVAN, PASSWORD)
    assert res.status_code == 429
    assert res.json()["detail"].startswith("Too many failed sign-in attempts from this device.")


def test_the_lock_lifts_once_the_failures_are_older_than_the_window():
    with get_engine().begin() as conn:
        for _ in range(5):
            conn.execute(text("""INSERT INTO login_attempts (email, ip, created_at)
                                 VALUES (:e, 'testclient', now() - interval '16 minutes')"""), {"e": EMMA})
    assert _login(EMMA, PASSWORD).status_code == 200


def test_a_lock_is_written_to_the_audit_log_once():
    for _ in range(7):
        _login(UNKNOWN, "wrong-password")
    with get_engine().connect() as conn:
        rows = conn.execute(text("""SELECT detail FROM audit_log
                                    WHERE action = 'login_locked' AND detail->>'email' = :e"""), {"e": UNKNOWN}).scalars().all()
    assert len(rows) == 1
    assert rows[0]["blocked"] == "account" and rows[0]["failures"] == 5


# ---------------------------------------------------------------------------------- headers

def test_every_api_response_has_the_security_headers():
    res = client.get("/api/health")
    assert res.headers["X-Content-Type-Options"] == "nosniff"
    assert res.headers["X-Frame-Options"] == "DENY"
    assert res.headers["Referrer-Policy"] == "no-referrer"
    assert res.headers["Content-Security-Policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert res.headers["Cache-Control"] == "no-store"
    assert "Strict-Transport-Security" not in res.headers  # development: no HTTPS-only rule
    # Errors get them too.
    assert client.get("/api/auth/me").headers["X-Frame-Options"] == "DENY"


def test_api_docs_still_work_in_development():
    res = client.get("/docs")
    assert res.status_code == 200
    assert "Content-Security-Policy" not in res.headers


def test_production_adds_https_only(monkeypatch):
    monkeypatch.setattr(main_module, "PRODUCTION", True)
    assert client.get("/api/health").headers["Strict-Transport-Security"] == "max-age=31536000; includeSubDomains"


# ---------------------------------------------------------------------------------- production settings

def test_production_refuses_a_missing_default_or_short_secret():
    settings = get_settings().model_copy()
    for secret in ("", DEV_JWT_SECRET, "short-secret"):
        settings.JWT_SECRET = secret
        assert production_setting_problem(settings)
    settings.JWT_SECRET = "x" * 40
    assert production_setting_problem(settings) is None


def test_only_the_word_production_switches_production_on():
    settings = get_settings().model_copy()
    for value, expected in (("production", True), (" Production ", True), ("development", False), ("", False)):
        settings.APP_ENV = value
        assert is_production(settings) is expected
