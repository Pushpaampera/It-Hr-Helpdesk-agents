-- Paused chats survive a restart (agents/graph.py). A chat that waits (for an admin's approval,
-- for the person's "yes / no", a reset code or the next leave detail) used to keep its place only
-- in the backend's memory, so a restart or a second backend process lost it. LangGraph now keeps
-- that place in these tables, through the langgraph-checkpoint-postgres package (pinned 2.0.25).
--
-- These are that package's own tables, exactly as its setup() would create them (its migrations
-- 0-9 in langgraph/checkpoint/postgres/base.py), written here so they are made by
-- `poetry run migrate` like every other table. The indexes are made without CONCURRENTLY because
-- the tables are new and empty, and each migration file runs in one transaction.
-- checkpoint_migrations records those 10 steps as done, so the package never re-runs them.
-- Upgrading the package: compare its MIGRATIONS list with this file and add a new migration.
--
-- thread_id = the agent run id. Rows are deleted when a run finishes, fails or is abandoned, so
-- only waiting chats are kept. `poetry run reset-demo` empties the tables.
CREATE TABLE IF NOT EXISTS checkpoint_migrations (
    v INTEGER PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS checkpoints (
    thread_id TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    checkpoint_id TEXT NOT NULL,
    parent_checkpoint_id TEXT,
    type TEXT,
    checkpoint JSONB NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}',
    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
);

CREATE TABLE IF NOT EXISTS checkpoint_blobs (
    thread_id TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    channel TEXT NOT NULL,
    version TEXT NOT NULL,
    type TEXT NOT NULL,
    blob BYTEA,
    PRIMARY KEY (thread_id, checkpoint_ns, channel, version)
);

CREATE TABLE IF NOT EXISTS checkpoint_writes (
    thread_id TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    checkpoint_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    channel TEXT NOT NULL,
    type TEXT,
    blob BYTEA NOT NULL,
    task_path TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
);

CREATE INDEX IF NOT EXISTS checkpoints_thread_id_idx ON checkpoints(thread_id);
CREATE INDEX IF NOT EXISTS checkpoint_blobs_thread_id_idx ON checkpoint_blobs(thread_id);
CREATE INDEX IF NOT EXISTS checkpoint_writes_thread_id_idx ON checkpoint_writes(thread_id);

INSERT INTO checkpoint_migrations (v) SELECT generate_series(0, 9) ON CONFLICT (v) DO NOTHING;
