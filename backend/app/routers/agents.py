"""GET /api/agents/status (per-agent activity summary) and GET /api/agents/live — the always-
on, aggregated SSE stream of every user's agent_events mentioned in docs/01_ARCHITECTURE.md.
Non-admin viewers get an anonymised feed (no requester name/user_id)."""
import asyncio
import json

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from app.agents.events import AGENT_JOBS, FRIENDLY_NAMES
from app.db import get_db, get_engine
from app.deps import get_current_user, require_roles
from app.models.user import User

router = APIRouter(prefix="/api/agents", tags=["agents"])

POLL_INTERVAL_SECONDS = 1.0


@router.get("/runs", dependencies=[Depends(require_roles("admin"))])
def recent_runs(limit: int = 50, db: Session = Depends(get_db)):
    """Recent agent_runs across every user, for the Control Room's recent-activity table and
    its "Replay" control (which opens GET /api/runs/{id}/events for the selected row)."""
    rows = db.execute(
        text(
            """SELECT r.id, r.user_id, u.name AS user_name, r.query, r.route, r.status,
                   r.total_latency_ms, r.cost_usd, r.created_at
               FROM agent_runs r JOIN users u ON u.id = r.user_id
               ORDER BY r.created_at DESC LIMIT :limit"""
        ),
        {"limit": limit},
    ).mappings().all()
    # For the Control Room's "Live activity": which agents handled each question, in the order they
    # first acted (the Feedback Agent only acts on a later rating, so it isn't part of the answer),
    # and when the last step happened (a "running" question with no step for a while has stopped).
    chains: dict[str, dict] = {}
    if rows:
        for c in db.execute(
            text("""SELECT run_id, array_agg(agent ORDER BY first_seq) AS agents, max(last_ts) AS last_event_at
                      FROM (SELECT run_id, agent, min(seq) AS first_seq, max(ts) AS last_ts
                              FROM agent_events WHERE run_id = ANY(CAST(:ids AS uuid[])) AND agent <> 'feedback'
                             GROUP BY run_id, agent) per_agent
                     GROUP BY run_id"""),
            {"ids": [str(r["id"]) for r in rows]},
        ).mappings():
            chains[str(c["run_id"])] = {"agents": list(c["agents"]), "last_event_at": c["last_event_at"].isoformat()}
    return [
        {
            "id": str(r["id"]), "user_id": str(r["user_id"]), "user_name": r["user_name"],
            "query": r["query"], "route": r["route"], "status": r["status"],
            "total_latency_ms": r["total_latency_ms"], "cost_usd": r["cost_usd"],
            "created_at": r["created_at"].isoformat(),
            "agents": chains.get(str(r["id"]), {}).get("agents", []),
            "last_event_at": chains.get(str(r["id"]), {}).get("last_event_at"),
        }
        for r in rows
    ]


@router.get("/status")
def status(db: Session = Depends(get_db)):
    rows = db.execute(
        text(
            """SELECT agent, count(*) AS events_24h, avg(latency_ms) AS avg_latency_ms,
                   count(*) FILTER (WHERE status = 'error') AS errors_24h
               FROM agent_events WHERE ts >= now() - interval '24 hours'
               GROUP BY agent"""
        )
    ).mappings().all()
    by_agent = {r["agent"]: r for r in rows}
    return [
        {
            "agent": agent, "name": FRIENDLY_NAMES[agent], "job": AGENT_JOBS[agent],
            "events_24h": int(by_agent.get(agent, {}).get("events_24h", 0) or 0),
            "avg_latency_ms": round(by_agent.get(agent, {}).get("avg_latency_ms") or 0, 1),
            "errors_24h": int(by_agent.get(agent, {}).get("errors_24h", 0) or 0),
        }
        for agent in FRIENDLY_NAMES
    ]


@router.get("/live")
async def live(current_user: User = Depends(get_current_user)):
    is_admin = current_user.role == "admin"

    async def event_generator():
        engine = get_engine()
        with engine.connect() as conn:
            row = conn.execute(text("SELECT COALESCE(max(ts), now()) AS m FROM agent_events")).mappings().first()
        last_ts = row["m"]
        while True:
            await asyncio.sleep(POLL_INTERVAL_SECONDS)
            with engine.connect() as conn:
                if is_admin:
                    rows = conn.execute(
                        text(
                            """SELECT e.run_id, e.seq, e.agent, e.status, e.action, e.caption, e.detail,
                                   e.model, e.latency_ms, e.ts, r.user_id, u.name AS user_name
                               FROM agent_events e
                               JOIN agent_runs r ON r.id = e.run_id
                               JOIN users u ON u.id = r.user_id
                               WHERE e.ts > :last_ts ORDER BY e.ts"""
                        ),
                        {"last_ts": last_ts},
                    ).mappings().all()
                else:
                    rows = conn.execute(
                        text(
                            """SELECT e.run_id, e.seq, e.agent, e.status, e.action, e.caption, e.detail,
                                   e.model, e.latency_ms, e.ts
                               FROM agent_events e WHERE e.ts > :last_ts ORDER BY e.ts"""
                        ),
                        {"last_ts": last_ts},
                    ).mappings().all()
            for r in rows:
                last_ts = r["ts"]
                payload = {
                    "run_id": str(r["run_id"]), "seq": r["seq"], "agent": r["agent"], "status": r["status"],
                    "action": r["action"], "caption": r["caption"], "detail": r["detail"], "model": r["model"],
                    "latency_ms": r["latency_ms"], "ts": r["ts"].isoformat(),
                }
                if is_admin:
                    payload["user_id"] = str(r["user_id"])
                    payload["user_name"] = r["user_name"]
                yield {"event": "agent_event", "data": json.dumps(payload)}

    return EventSourceResponse(event_generator())
