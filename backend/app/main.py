import asyncio
import contextlib
import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from starlette.responses import Response

from app.config import get_settings, is_production, production_setting_problem
from app.db import check_db_connection
from app.routers import (
    admin,
    agents,
    analytics,
    approvals,
    auth,
    bandit,
    chat,
    conversations,
    costs,
    eval as eval_router,
    feedback,
    forgot_password,
    hr_cases,
    hr_insights,
    kb,
    manager,
    notifications,
    policies,
    profile,
    reports,
    staff_assistant,
    track,
    tickets,
    users,
)

settings = get_settings()
PRODUCTION = is_production(settings)

if PRODUCTION and (problem := production_setting_problem(settings)):
    raise RuntimeError(f"Not starting in production: {problem}")

@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI):
    """Background work that runs while the server is up: the ticket follow-up check
    (app/sla_watch.py), unless SLA_WATCH_ENABLED is false."""
    from app import sla_watch

    task = asyncio.create_task(sla_watch.watch_forever()) if settings.SLA_WATCH_ENABLED else None
    yield
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


# In production the interactive API docs are switched off: they map every endpoint for anyone.
app = FastAPI(
    title="Ampera Helpdesk API", version="0.1.0", lifespan=lifespan,
    docs_url=None if PRODUCTION else "/docs",
    redoc_url=None if PRODUCTION else "/redoc",
    openapi_url=None if PRODUCTION else "/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_ORIGIN] if settings.FRONTEND_ORIGIN else ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

REQUEST_COUNT = Counter(
    "helpdesk_http_requests_total", "HTTP requests", ["method", "path", "status_code"]
)
REQUEST_LATENCY = Histogram(
    "helpdesk_http_request_latency_seconds", "HTTP request latency", ["method", "path"]
)


@app.middleware("http")
async def prometheus_middleware(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    path = request.scope.get("route").path if request.scope.get("route") else request.url.path
    REQUEST_COUNT.labels(request.method, path, response.status_code).inc()
    REQUEST_LATENCY.labels(request.method, path).observe(time.perf_counter() - start)
    return response


# The API docs pages load their own scripts, so they can't have the strict content policy.
API_DOCS_PATHS = ("/docs", "/docs/oauth2-redirect", "/redoc")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Browser safety headers on every response: no embedding in other sites, no guessing of
    file types, no referrer, no camera/microphone/location from API pages, nothing loaded by an
    API response, and nothing private kept in caches. HTTPS-only (HSTS) in production. A header
    a route sets itself (e.g. the live event stream's Cache-Control) is left as it is."""
    response = await call_next(request)
    headers = response.headers
    headers.setdefault("X-Content-Type-Options", "nosniff")
    headers.setdefault("X-Frame-Options", "DENY")
    headers.setdefault("Referrer-Policy", "no-referrer")
    headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.url.path not in API_DOCS_PATHS:
        headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
    if request.url.path.startswith("/api/"):
        headers.setdefault("Cache-Control", "no-store")
    if PRODUCTION:
        headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


app.include_router(auth.router)
app.include_router(chat.router)
app.include_router(approvals.router)
app.include_router(feedback.router)
app.include_router(conversations.router)
app.include_router(tickets.router)
app.include_router(kb.router)
app.include_router(policies.router)
app.include_router(analytics.router)
app.include_router(agents.router)
app.include_router(bandit.router)
app.include_router(eval_router.router)
app.include_router(admin.router)
app.include_router(costs.router)
app.include_router(hr_insights.router)
app.include_router(hr_cases.router)
app.include_router(notifications.router)
app.include_router(forgot_password.router)
app.include_router(reports.router)
app.include_router(users.router)
app.include_router(staff_assistant.router)
app.include_router(manager.router)
app.include_router(profile.router)
app.include_router(track.router)


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/api/health")
def health() -> dict:
    db_ok, db_msg = (False, "DATABASE_URL not set")
    if settings.DATABASE_URL:
        db_ok, db_msg = check_db_connection()

    pgvector_ok = False
    pgvector_msg = "not checked"
    if db_ok:
        try:
            from sqlalchemy import text

            from app.db import get_engine

            with get_engine().connect() as conn:
                row = conn.execute(
                    text("SELECT extname FROM pg_extension WHERE extname = 'vector'")
                ).fetchone()
                pgvector_ok = row is not None
                pgvector_msg = "enabled" if pgvector_ok else "extension not found"
        except Exception as exc:  # noqa: BLE001
            pgvector_msg = str(exc)

    return {
        "status": "ok" if db_ok else "degraded",
        "service": "helpdesk-ai-agents-backend",
        "mock_mode": settings.LLM_MOCK_MODE,
        "database": {"connected": db_ok, "detail": db_msg},
        "pgvector": {"enabled": pgvector_ok, "detail": pgvector_msg},
    }
