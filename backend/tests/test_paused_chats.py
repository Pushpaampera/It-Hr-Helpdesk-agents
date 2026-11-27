"""Paused chats are saved in PostgreSQL (agents/graph.py, migration 0017), so they survive a
backend restart: an access request started in one process is finished, after the admin's
decision, by a completely separate process. Finished, failed and abandoned runs leave nothing
saved behind. Requires a migrated + seeded database; runs in mock mode with email off. Every run,
approval and notification made here is deleted again afterwards."""
import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text

from app.agents.events import new_run_id
from app.agents.graph import discard_paused_run, resume_after_approval, resume_after_user_reply, start_chat
from app.agents.runs_store import get_run
from app.db import check_db_connection, get_engine
from app.mock_apis import approvals as approvals_api

pytestmark = pytest.mark.skipif(not check_db_connection()[0], reason="requires a seeded database")

BACKEND = Path(__file__).resolve().parents[1]
# A child process gets the same "no real email, no real AI" settings as the tests.
CHILD_ENV = {**os.environ, "SMTP_HOST": "", "LLM_MOCK_MODE": "true"}
EMMA = "emma.employee@acme.test"


def _user(email: str) -> dict:
    with get_engine().connect() as conn:
        row = conn.execute(text("SELECT id, name, email, role, department FROM users WHERE email = :e"),
                           {"e": email}).mappings().first()
    return {k: str(v) for k, v in dict(row).items()}


def _saved_rows(run_id: str) -> int:
    with get_engine().connect() as conn:
        return sum(conn.execute(text(f"SELECT count(*) FROM {t} WHERE thread_id = :r"), {"r": run_id}).scalar_one()
                   for t in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"))


def _in_new_process(code: str) -> str:
    """Runs Python code in a brand-new process (= a restarted backend) and returns its output."""
    done = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=CHILD_ENV,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
    return done.stdout.strip().splitlines()[-1]


@pytest.fixture
def cleanup():
    run_ids: list[str] = []
    with get_engine().connect() as conn:
        started = conn.execute(text("SELECT now()")).scalar_one()
    yield run_ids
    with get_engine().begin() as conn:
        for rid in run_ids:
            approvals = conn.execute(text("SELECT id FROM approvals WHERE run_id = :r"), {"r": rid}).scalars().all()
            for aid in approvals:
                # Only notifications this test made: the demo data has its own Jira request.
                conn.execute(text("DELETE FROM notifications WHERE created_at >= :t AND (link LIKE :l OR body LIKE :b)"),
                             {"t": started, "l": f"%{aid}%", "b": "%Jira%"})
                conn.execute(text("DELETE FROM audit_log WHERE target_id = :a"), {"a": str(aid)})
            conn.execute(text("DELETE FROM access_requests WHERE approval_id = ANY(CAST(:a AS uuid[]))"),
                         {"a": [str(a) for a in approvals]})
            conn.execute(text("DELETE FROM approvals WHERE run_id = :r"), {"r": rid})
            conn.execute(text("DELETE FROM bandit_decisions WHERE run_id = :r"), {"r": rid})
            conn.execute(text("DELETE FROM agent_events WHERE run_id = :r"), {"r": rid})
            conn.execute(text("DELETE FROM agent_runs WHERE id = :r"), {"r": rid})
            for t in ("checkpoint_writes", "checkpoint_blobs", "checkpoints"):
                conn.execute(text(f"DELETE FROM {t} WHERE thread_id = :r"), {"r": rid})


async def _drain(queue: asyncio.Queue) -> list[dict]:
    events = []
    while True:
        item = await asyncio.wait_for(queue.get(), timeout=30)
        if item is None:
            return events
        events.append(item)


# ---------- the point of it: a restart in the middle ----------

START_ACCESS_REQUEST = """
import asyncio, json
from app.agents.events import new_run_id
from app.agents.graph import start_chat

async def main():
    user = json.loads({user!r})
    run_id, queue = new_run_id(), asyncio.Queue()
    task = asyncio.create_task(start_chat(user, "I need access to Jira", None, run_id, queue))
    approval = None
    while approval is None:
        item = await asyncio.wait_for(queue.get(), timeout=60)
        assert item is not None, "the chat ended without asking for approval"
        if item["type"] == "approval_required":
            approval = item["approval_id"]
    await asyncio.wait_for(task, timeout=30)
    print(json.dumps({{"run_id": run_id, "approval_id": approval}}))

asyncio.run(main())
"""

FINISH_AFTER_APPROVAL = """
import asyncio
from app.agents.graph import resume_after_approval
asyncio.run(resume_after_approval({run_id!r}, True))
print("resumed")
"""


def test_an_access_request_survives_a_backend_restart(cleanup):
    emma = _user(EMMA)
    started = json.loads(_in_new_process(START_ACCESS_REQUEST.format(user=json.dumps(emma))))
    run_id, approval_id = started["run_id"], started["approval_id"]
    cleanup.append(run_id)

    # That process has exited: the chat's place is in the database, not in any memory.
    assert get_run(run_id)["status"] == "awaiting_approval"
    assert _saved_rows(run_id) > 0

    approval = approvals_api.get(approval_id)
    approvals_api.decide(approval_id, "approved", "Approved for project work.", str(approval["approver_id"]))
    assert _in_new_process(FINISH_AFTER_APPROVAL.format(run_id=run_id)) == "resumed"

    run = get_run(run_id)
    assert run["status"] == "resolved"
    with get_engine().connect() as conn:
        done = conn.execute(text("""SELECT detail FROM agent_events WHERE run_id = :r AND agent = 'action'
                                    AND status = 'completed' ORDER BY seq DESC LIMIT 1"""), {"r": run_id}).scalar_one()
    assert done.get("approved") is True, "the resumed run finished the access request"
    assert _saved_rows(run_id) == 0, "a finished run leaves nothing saved"


# ---------- housekeeping ----------

@pytest.mark.asyncio
async def test_a_finished_chat_leaves_nothing_saved(cleanup):
    run_id, queue = new_run_id(), asyncio.Queue()
    cleanup.append(run_id)
    task = asyncio.create_task(start_chat(_user(EMMA), "hello", None, run_id, queue))
    await _drain(queue)
    await task
    assert get_run(run_id)["status"] == "resolved"
    assert _saved_rows(run_id) == 0


@pytest.mark.asyncio
async def test_a_chat_waiting_for_yes_or_no_is_saved_until_answered(cleanup):
    run_id, queue = new_run_id(), asyncio.Queue()
    cleanup.append(run_id)
    task = asyncio.create_task(start_chat(_user(EMMA), "How do I fix VPN error 619?", None, run_id, queue))
    await _drain(queue)
    await task
    assert get_run(run_id)["status"] == "awaiting_user_confirmation"
    assert _saved_rows(run_id) > 0

    queue = asyncio.Queue()
    task = asyncio.create_task(resume_after_user_reply(run_id, "yes, that worked", queue=queue))
    events = await _drain(queue)
    await task
    assert any(e["type"] == "final" for e in events)
    assert get_run(run_id)["status"] == "resolved"
    assert _saved_rows(run_id) == 0


@pytest.mark.asyncio
async def test_moving_on_deletes_the_saved_chat(cleanup):
    run_id, queue = new_run_id(), asyncio.Queue()
    cleanup.append(run_id)
    task = asyncio.create_task(start_chat(_user(EMMA), "How do I fix VPN error 619?", None, run_id, queue))
    await _drain(queue)
    await task
    assert _saved_rows(run_id) > 0
    await discard_paused_run(run_id)
    assert _saved_rows(run_id) == 0


@pytest.mark.asyncio
async def test_a_decision_with_nothing_saved_closes_the_run_quietly(cleanup):
    """A run that paused before saved chats existed (or whose rows are gone) mustn't hang."""
    emma = _user(EMMA)
    run_id = new_run_id()
    cleanup.append(run_id)
    with get_engine().begin() as conn:
        conn.execute(text("""INSERT INTO agent_runs (id, user_id, query, status)
                             VALUES (:id, :u, 'I need access to Jira', 'awaiting_approval')"""),
                     {"id": run_id, "u": emma["id"]})
    await resume_after_approval(run_id, True)
    run = get_run(run_id)
    assert run["status"] == "resolved" and run["outcome"] == "moved_on"
