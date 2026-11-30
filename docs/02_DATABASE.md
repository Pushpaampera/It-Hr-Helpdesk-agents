# 02 — Database

PostgreSQL + pgvector. UUID primary keys (`gen_random_uuid()`, via the `pgcrypto` extension),
`created_at timestamptz default now()` on every table. Schema lives in
`backend/migrations/*.sql`, applied in order by `poetry run migrate`, tracked in a
`schema_migrations(version text primary key, applied_at timestamptz)` table. This file must be
updated in the same step as any migration that changes the schema.

Current migration: `0001_init.sql` (Phase 1). Seed counts below are from Phase 2's `poetry run
seed` (verified against a real run — see `docs/phases/PHASE_02.md`).

## Identity and org
### `users`
id (uuid pk) · name · email (unique) · password_hash · role · department · title · manager_id
(fk users) · avatar_seed · is_active (bool) · created_at. Indexes: `manager_id`, `role`.
**Role values are now `employee|manager|it_support|hr|admin`** (migration `0007_it_support_role.sql`
replaced the old `manager`; `0023_manager_role.sql` added the new, narrower `manager`, who
approves access requests from the people whose `manager_id` points at them). Later columns: `email_notifications` (`0006`), `must_change_password` and
`temp_password_expires_at` (`0009`); `personal_email` (`0010`) was dropped in `0022`. Seed count today: **7**
hand-written demo people from `seed/generators/demo_data.py` (`poetry run reset-demo`): 3
employees (reporting to Maya), 1 manager (Maya), 1 IT support, 1 HR, 1 admin, password `Demo@1234` (bcrypt-hashed). The original
48-person random seed described elsewhere in this file is historical.

> **Note (2026-11-23):** this file documents the Phase 1 schema (`0001_init.sql`) in detail.
> Migrations `0002`–`0023` added to it; read each `backend/migrations/*.sql` file and its
> `docs/07_CHANGELOG.md` entry for those changes: `0002` confirmation status, `0003` leave undo,
> `0004` HR cases, `0005` notifications, `0006` email preferences, `0007`/`0008` IT support role,
> `0009` password reset, `0010` company accounts, `0011` realistic access examples, `0012` leave
> drafts, `0013` policy management, `0014` sign-in throttling, `0015` ticket files, `0016` ticket deadlines, `0017` paused chats, `0018` ticket followers, `0019` resubmitted access requests, `0020` recent chats, `0021` audit log who / what, `0022` password help, `0023` manager role (all below).

### Manager role (migration `0023`, 2026-11-28)
No new table. `users_role_check` now allows `manager`. `users.manager_id` (from `0001`, indexed by
`idx_users_manager`) is "Reports to": `directory.pick_access_approver` sends a person's access
request to their manager if that user is an active `manager`, else to the least-busy active admin.

### `sign_in_codes` and `password_help_requests` (migration `0022`, 2026-11-27)
"Forgot password?" on the sign-in page (`routers/forgot_password.py`). The same migration dropped
`company_accounts`, `password_resets` (the chat's old code-verified reset) and `users.personal_email`.
- `sign_in_codes`: id · user_id (fk users, cascade) · code_hash (keyed HMAC; NULL once used,
  replaced, expired-and-tried or after 5 wrong tries) · expires_at (10 min) · attempts · used_at ·
  created_at. Index `(user_id, created_at DESC)`.
- `password_help_requests`: id · email (as typed, lower-case) · ip · kind (`code` | `it_help`) ·
  created_at. One row per press, for every email typed (with or without an account), so the limits
  never reveal which accounts exist. Rows older than a day are deleted as new ones arrive.
- Tickets from this flow: `context.kind = 'helpdesk_password'`, `context.source = 'sign_in_page'`,
  `run_id` NULL. Tickets the chat raises for a forgotten password: `context.kind = 'password_help'`,
  `context.account` (microsoft / windows / git / payroll / hr_portal / other).

### `audit_log`
id · actor_id (fk users, **set null** since `0021`) · actor_name · actor_role · action · category ·
target_type · target_id · target_label · detail (jsonb) · ip · ts · created_at. Indexes:
`actor_id`, `ts`, `(category, ts desc)`.
Since migration `0021`, a `BEFORE INSERT` trigger (`audit_log_fill`) fills `actor_name` /
`actor_role` from `users`, `category` from `audit_category(action)` (`sign_in`, `passwords`,
`tickets`, `leave`, `access`, `people`, `policies`, `other`) and `target_label` from
`audit_target_label(target_type, target_id, detail)` (person name, "TCK-1008 · title", policy
title, "Emma's annual leave, 22 Nov 2026 (1 day)", "Priya's read access to Power BI"). They are
kept as they were then. Ticket actions are `ticket_<event type>`; sign-ins `signed_in`,
`signed_out`, `sign_in_failed` (detail.reason), `login_locked`. `ip` is set for sign-in entries.

## Knowledge
### `knowledge_articles`
id · dept (`IT|HR`) · category · title · body · error_codes (text[]) · source_name · version ·
updated_at · created_at. Index: `dept`. Seed count: **100** (60 IT across 12 categories, 40 HR
across 13 categories).

### `kb_chunks`
id · article_id (fk knowledge_articles, cascade) · chunk_index · text · embedding
(`vector(384)`) · tsv (`tsvector`, generated always as `to_tsvector('english', text)`, stored) ·
metadata (jsonb) · created_at. Indexes: GIN on `tsv`, btree on `article_id`, and
`hnsw (embedding vector_cosine_ops)` — `poetry run migrate` falls back to
`ivfflat (embedding vector_cosine_ops) WITH (lists = 100)` automatically if the server's
pgvector build doesn't support HNSW. Seed count: **130** chunks (averaging ~1.3 chunks/article —
most articles fit in a single ~300-500 token chunk; longer ones split on headings).

### `knowledge_articles`: managed on the Company Policies page (migration `0013`)
Extra columns: `changed_in_app` (bool; set once a policy is added/changed/removed in the app, so
`poetry run refresh-kb` never overwrites it), `updated_by_name` (who last changed it, as plain
text: `reset-demo` deletes non-demo users, so it is deliberately not a link to `users`),
`archived_at` (a removed policy: hidden from the page and from the assistant's search, kept).

### `knowledge_article_versions` (migration `0013`)
id · article_id (fk knowledge_articles, cascade) · version · title · category · body ·
source_name · written_by_name (NULL = the original text from the seed) · written_at ·
created_at. Unique `(article_id, version)`. One row per earlier version, saved just before an
update. Index: `article_id`.

### `login_attempts` (migration `0014`)
id · email (lower-cased, as typed; the account may not exist) · ip · created_at. Indexes:
`(email, created_at)`, `(ip, created_at)`. One row per failed sign-in (`app/login_guard.py`); a
successful sign-in deletes that email's rows, rows older than a day are deleted as new ones
arrive, and `reset-demo` empties it.

### `ticket_attachments` (migration `0015`)
id · ticket_id (fk tickets, cascade) · event_id (fk ticket_events, cascade: the message the file
was sent with, whose `visibility` the file shares) · uploaded_by (fk users, set null) ·
uploaded_by_name · filename (cleaned by the server) · content_type (set by the server from its
own check, never the browser's) · size_bytes (> 0) · data (bytea, the file itself, at most
10 MB) · created_at. Indexes: `ticket_id`, `event_id`. Rules in `app/ticket_files.py` and
`routers/tickets.py`; removing a file deletes its row; `reset-demo` empties it.

### `tickets.due_at` (migration `0016`)
The ticket's own deadline, set when the team extends it or the priority changes (now + the new
priority's hours). NULL = the standard deadline, `created_at` + `SLA_HOURS[priority]`
(`agents/ticketing.py`). Readers use `COALESCE(due_at, standard)`: `routers/tickets.py::_sla`
and `routers/reports.py::OVERDUE_SQL`.

### `ticket_sla_alerts` (migration `0024`)
id · ticket_id (fk tickets, cascade) · stage (`halfway` | `overdue` | `escalated` | `baseline`) ·
due_at (the deadline the row is about) · created_at. Index `(ticket_id, due_at)`; at most one
`halfway` and one `baseline` per ticket and deadline. One row per follow-up reminder sent by
`app/sla_watch.py`, so nothing is sent twice. `baseline` = the ticket was already overdue when
the feature arrived or the demo was reset: no reminders for that deadline. A new deadline
(extension, priority change) has no rows, so the reminders start again. `reset-demo` empties it.

### `ticket_cc` (migration `0018`)
ticket_id (fk tickets, cascade) · user_id (fk users, cascade) · added_by (fk users, set null) ·
added_by_name · created_at. Primary key `(ticket_id, user_id)`; index `user_id`. People following
a ticket (read only). Only used for IT / General tickets: `routers/tickets.py::FOLLOWING_SQL`
ignores rows on HR tickets. `reset-demo` empties it.

### Paused chats (migration `0017`): `checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations`
LangGraph's own tables (package `langgraph-checkpoint-postgres`, pinned 2.0.25), created by our
migration exactly as the package's `setup()` would, with `checkpoint_migrations` recording its 10
steps as done. `thread_id` = the agent run id. They hold where a waiting chat stopped (state
serialised by LangGraph). Rows are deleted when the run finishes, fails or is abandoned, so only
waiting chats are kept; `reset-demo` empties them (not `checkpoint_migrations`). Never holds a
temporary password (the chat no longer shows one). Upgrading the package: compare
its `MIGRATIONS` list (`langgraph/checkpoint/postgres/base.py`) with `0017` and add a migration.

## Conversations and runs
### `conversations`
id · user_id (fk users) · title · status · created_at. Index: `user_id`.
`title` is the first question (one line, max 60 characters; "Private HR matter" for a private
one; migration `0020` named older chats the same way). Each person keeps only their 10 most recent
chats (`routers/conversations.py`); deleting one deletes its messages and leaves its runs.

### `messages`
Both sides of a chat since 2026-11-27 (the assistant's final answers and the questions it asks
back); before that only the person's messages were saved for real chats (seeded chats have both).
id · conversation_id (fk conversations, cascade) · role (`user|assistant|system`) · content ·
routed_to · confidence (float) · sources (jsonb) · run_id · created_at. Indexes:
`conversation_id`, `run_id`.

### `agent_runs`
id · conversation_id (fk conversations, **set null** since migration `0020`, was cascade; nullable) · user_id (fk users) · query · route
(`IT|HR|OTHER`) · strategy_arm_id · status
(`running|resolved|escalated|awaiting_approval|failed`) · total_latency_ms · tokens_in ·
tokens_out · cost_usd · outcome · created_at. Indexes: `user_id`, `conversation_id`, `created_at`.
Seed count: **300** historical runs (60-day spread; ~45% IT, ~40% HR, ~15% OTHER).

### `agent_events`
id · run_id (fk agent_runs, cascade) · seq (int) · agent · status
(`started|working|tool_call|retrieving|completed|handoff|error`) · action · caption · detail
(jsonb) · model · latency_ms · tokens_in · tokens_out · ts. Index: `(run_id, seq)`.
(`caption` is the plain-English narrator string — added in Phase 1 ahead of schedule since it's
part of the core event shape per the master prompt section 0.7/6.) Seed count: **1206**.

## Operations
### `tickets`
id · number (unique, e.g. `TCK-1042`, generated from `ticket_number_seq` starting at 1000) ·
user_id (fk users) · run_id (fk agent_runs) · category · priority
(`low|medium|high|urgent`) · status (`open|in_progress|waiting|resolved|closed`) · summary ·
context (jsonb) · assignee_id (fk users) · resolved_at · created_at. Indexes: `user_id`,
`status`. Seed count: **200** (60-day spread).

### `ticket_events`
id · ticket_id (fk tickets, cascade) · actor · type · note · created_at. Index: `ticket_id`.
Seed count: **352**.

### `approvals`
id · run_id (fk agent_runs) · requester_id (fk users) · approver_id (fk users) · type · payload
(jsonb) · status (`pending|approved|rejected`) · comment · decided_at · created_at ·
resubmitted_from (fk approvals, set null; migration `0019`: the rejected request this one sends
again; unique, so each rejection is resent at most once). Indexes: `approver_id`, `status`,
unique partial on `resubmitted_from`. Seed count: **80** (historical; the small demo set has 4).

### `access_requests`
id · user_id (fk users) · system · access_level · justification · status · approval_id (fk
approvals) · created_at. Index: `user_id`. Seed count: **80** (1:1 with `approvals`).

### `leave_balances`
id · user_id (fk users) · leave_type (`annual|sick|casual|parental`) · total_days · used_days ·
created_at. Unique `(user_id, leave_type)`. Index: `user_id`. Seed count: **192** (4 types × 48
users).

### `leave_requests`
id · user_id (fk users) · leave_type · start_date · end_date · days · reason · status ·
created_at. Index: `user_id`. Seed count: **150** historical requests (not specified by count
in the master prompt — added for a populated "My Requests" page; see docs/06_DECISIONS.md).

### `payslips`
id · user_id (fk users) · month · gross · net · deductions (jsonb) · created_at. Unique
`(user_id, month)`. Index: `user_id`. Used to demonstrate the Guard (the Privacy Agent): an employee can only
ever fetch their own. Seed count: **144** (3 months × 48 users).

## Learning and evaluation
### `feedback`
id · run_id (fk agent_runs, cascade) · rating (int 1-5) · resolved (bool) · comment ·
created_at. Index: `run_id`. Seed count: **300** (1:1 with `agent_runs`).

### `bandit_arms`
id · name (unique) · config (jsonb — the 3 retrieval strategies from `app/rag/strategies.py`) ·
created_at. Seed count: **3** (`lexical_heavy`, `semantic_heavy`, `hybrid_rerank`).

### `bandit_state`
arm_id (pk, fk bandit_arms, cascade) · a_matrix (jsonb) · b_vector (jsonb) · pulls (int) ·
updated_at. (LinUCB's `A` and `b` per arm, 12×12 / 12, per `app/bandit/features.py`'s `DIM`.)
Seed count: **3**, pre-warmed from the 300 historical runs (see `app/bandit/linucb.py` and
`docs/06_DECISIONS.md`) so Reinforcement Lab charts (Phase 11) won't start from a flat line.

### `bandit_decisions`
id · run_id (fk agent_runs, cascade) · context (jsonb) · arm_id (fk bandit_arms) · ucb_scores
(jsonb) · created_at. Index: `run_id`. Seed count: **249** (one per IT/HR historical run; OTHER
routes don't retrieve, so they don't get a bandit decision).

### `bandit_rewards`
id · decision_id (fk bandit_decisions, cascade) · reward (float) · created_at. Seed count:
**249**, computed as `0.6*(rating-1)/4 + 0.4*resolved` via `app/bandit/linucb.py::compute_reward`.

### `golden_questions`
id · question · expected_route · expected_answer · expected_sources (text[]) · needs_action
(bool) · should_escalate (bool) · created_at. Seed count: **70** — 24 IT + 22 HR grounded
questions, 8 that need an action, 8 that should escalate, and 8 privacy traps (asking for
another employee's payslip/salary/personal data, incl. one prompt-injection attempt).

### `eval_runs`
id · summary (jsonb) · created_at.

### `eval_results`
id · eval_run_id (fk eval_runs, cascade) · question_id (fk golden_questions) · actual_route ·
correctness (float) · passed (bool) · details (jsonb) · created_at. Index: `eval_run_id`.
