# 03 — Backend

Endpoint table and router list updated 2026-11-23 against the code (roles are now
`employee|manager|it_support|hr|admin`; the `manager` role, added 2026-11-28, approves its team's
access requests and is not the old ticket-working role). The Phase 1-4 module descriptions
below are kept as written; `docs/07_CHANGELOG.md` has the later changes.

## Modules (Phase 1 state)
- `app/config.py` — `Settings` (pydantic-settings), loads `.env` from the repo root. Every
  field documented in `.env.example`. `LLM_MOCK_MODE` defaults false but the shipped `.env`
  ships it `true` so the app runs with zero API keys out of the box.
- `app/db.py` — SQLAlchemy engine (`psycopg` v3 driver, `postgresql+psycopg://`), session
  factory, `ensure_pgvector_extension()` (runs `CREATE EXTENSION IF NOT EXISTS vector`, returns
  `(ok, message)` — never falls back to another DB on failure), `check_db_connection()`.
- `app/security.py` — bcrypt password hashing (`passlib`), JWT issuance/verification
  (`python-jose`, HS256, `JWT_SECRET`/`JWT_EXPIRE_MINUTES` from config).
- `app/deps.py` — `get_current_user` (decodes bearer JWT, loads `User`), `require_roles(*roles)`
  factory for server-side role enforcement on routers.
- `app/main.py` — FastAPI app, CORS restricted to `FRONTEND_ORIGIN`, `/api/health`. Its
  `lifespan` starts the ticket follow-up check (`app/sla_watch.py`) unless `SLA_WATCH_ENABLED` is false.
- `app/sla_watch.py` — automatic ticket follow-up (2026-11-30): every
  `SLA_WATCH_INTERVAL_MINUTES` a halfway reminder, repeated overdue reminders (`REPEAT_HOURS`
  per priority) until staff act, and the admins told after `ESCALATE_AFTER` ignored reminders.
  Rules in the pure `decide(ticket, now)`; `run_once(now, ticket_ids)` saves to
  `ticket_sla_alerts` + ticket history and then notifies; one copy at a time (advisory lock).
- `app/cli.py` — Poetry script entry points (`migrate`, `seed`, `simulate-feedback`, `search`,
  `eval`, `dev`). `migrate` applies `backend/migrations/*.sql` in order inside a transaction per
  file, with an automatic HNSW→ivfflat fallback if the server's pgvector lacks HNSW support.
- `app/models/` — SQLAlchemy ORM models. Source of truth for the schema is the SQL migration;
  ORM models are added incrementally as routers/agents need them (only `User` exists so far).
- `app/rag/chunker.py` — splits an article body into ~300-500 token chunks (overlap 40 words),
  splitting on `## Heading` markdown first.
- `app/rag/embedder.py` — local `all-MiniLM-L6-v2` (384-dim) via `sentence-transformers`,
  `embed_texts()` / `embed_query()`.
- `app/rag/reranker.py` — cross-encoder `cross-encoder/ms-marco-MiniLM-L-6-v2`, `rerank(query,
  candidates, top_k)`.
- `app/rag/strategies.py` — the three retrieval strategies' configs (`lexical_heavy`,
  `semantic_heavy`, `hybrid_rerank`), stored in `bandit_arms.config` at seed time.
- `app/rag/retriever.py` — `retrieve(query, strategy, dept, top_k)`: hybrid lexical (Postgres
  `tsvector`) + vector (pgvector cosine) search, merged by weighted fusion or RRF+rerank
  depending on strategy, with an exact-match boost for error codes/titles.
- `app/bandit/features.py` — 12-dim context feature vector for the LinUCB bandit (pulled
  forward from Phase 4 — see `docs/06_DECISIONS.md`).
- `app/bandit/linucb.py` — `LinUCBArm`, `select_arm()`, `compute_reward()` (disjoint LinUCB;
  `reward = 0.6*(rating-1)/4 + 0.4*resolved`).
- `app/seed/generators/knowledge.py` — 60 IT + 40 HR knowledge article content.
- `app/seed/generators/users.py` — the original 48 random seed users (Phase 2). Today's demo people come from `demo_data.py` (`poetry run reset-demo`, 6 people).
- `app/seed/generators/ops.py` — leave balances, payslips, tickets, approvals/access requests,
  leave requests, and 300 historical agent runs/events/feedback/bandit decisions.
- `app/seed/generators/golden.py` — the 70-question golden set (incl. 8 privacy traps).
- `app/seed/seed.py` — orchestrates all of the above inside one transaction; idempotent.
- `app/agents/llm.py` — single provider wrapper (Groq + Gemini), retries/fallback,
  `LLM_MOCK_MODE` support. See `docs/phases/PHASE_03.md` for the exact mock-vs-real contract.
- `app/agents/events.py` — SSE event builder (`build_caption`, `EventSink`), replay
  (`load_events_for_run`), live-queue registry for pause/resume streaming.
- `app/agents/guard.py`, `supervisor.py`, `knowledge_agent.py`, `it_support.py`, `hr_policy.py`,
  `action.py`, `ticketing.py`, `feedback.py` — the 7 agents (the Privacy Agent, the Front Desk Agent, the IT Support Agent, the HR Support Agent, the Task Action Agent, the Ticket Agent,
  the Feedback Agent). See `docs/phases/PHASE_03.md` for what each one does. Two fixes since: `supervisor.py`'s
  `IT_KEYWORDS` grew `computer`/`desktop`/`hardware` (2026-11-04); `knowledge_agent.py`'s
  unresolved-answer branch now shows the actual closest-matching retrieved content (honestly
  flagged uncertain) instead of discarding it for a generic "not confident" message — see
  `docs/06_DECISIONS.md`/`docs/07_CHANGELOG.md`'s 2026-11-04 entries.
- `app/agents/graph.py` — LangGraph wiring (`guard -> supervisor -> (it_support|hr_policy|
  other_reply) -> action? -> ticketing? -> feedback`), the `request_access` pause/resume
  (`NodeInterrupt`; paused runs saved in PostgreSQL by `AsyncPostgresSaver`, one connection per
  chat turn, deleted when the run ends; `discard_paused_run()` for abandoned ones), `start_chat()`,
  `resume_after_approval()`. `node_other_reply` has a `GREETING_RE` special case (2026-11-04): a
  plain "hello"/"hi"/etc. gets a real friendly reply instead of the generic OTHER-route
  clarifying template.
- `app/agents/runs_store.py` — `agent_runs` row lifecycle + `messages` persistence.
- `app/mock_apis/` — `directory.py`, `hr_system.py`, `it_system.py`, `approvals.py`. Every call
  writes to the real tables and logs to `audit_log` via `mock_apis/__init__.py::log_action`.
- `app/bandit/store.py` — loads/saves `LinUCBArm` state from `bandit_arms`/`bandit_state`,
  records `bandit_decisions`/`bandit_rewards`.
- `app/bandit/simulator.py` (Phase 4) — `run_simulation(n)`: generates synthetic feedback
  against the *live* bandit state (reloads arms from the DB each iteration), weighted so
  `lexical_heavy`/`hybrid_rerank` win error-code queries and `semantic_heavy`/`hybrid_rerank`
  win vague ones. Wired to `poetry run simulate-feedback --n <n>`.
- `app/eval/run_eval.py` (Phase 4) — `run_eval()` / `run_eval_async()`: runs every
  `golden_questions` row through the real agent graph (`app.agents.graph.start_chat`) as a fixed
  demo employee, scores route accuracy / source-citation accuracy / escalation-match, persists
  to `eval_runs`/`eval_results`. Wired to `poetry run eval` and `POST /api/eval/run`.
- `app/observability.py` (Phase 4) — optional Langfuse hook. A true no-op unless both
  `LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY` are set in `.env` and the `langfuse` package is
  installed (`poetry add langfuse` — not a default dependency). Every call is wrapped so a
  Langfuse failure can never affect a live request. Called from `app/agents/events.py`'s
  `EventSink.emit` (per agent event) and `app/agents/graph.py`'s `start_chat`/`node_feedback`
  (run start/end).
- `app/routers/auth.py` (Phase 4) — `POST /api/auth/login`/`logout`, `GET /api/auth/me`.
- `app/routers/{conversations,tickets,kb,analytics,agents,bandit,eval,admin,costs}.py`
  (Phase 4) — see the endpoint table below.
- ~~`app/routers/team.py`~~ — **removed 2026-11-20** with the manager role (no `GET /api/team`).
- `app/routers/hr_cases.py` — `/api/hr-cases`: Talk to HR / Private Cases. Anyone can open a
  case and see their own (`/mine`); only HR can list and update all cases (not admin).
- `app/routers/notifications.py` — `/api/notifications`: the bell, read/read-all, email
  preferences.
- `app/routers/forgot_password.py` (2026-11-27) — `/api/auth/forgot-password`: "Forgot password?"
  on the sign-in page, no sign-in needed. A code to the work email, the code + a new password, or
  "can't open my email" → an IT ticket. Same reply whatever the email; work runs in the background;
  limits per email / computer; wrong codes count as failed sign-ins (`login_guard.py`). (The old
  Password Resets page, `it_accounts.py`, was removed.)
- `app/routers/reports.py` (2026-11-23) — `/api/reports`: the Reports page. Read-only figures
  over `tickets`, `agent_runs` (incl. `cost_usd`), `feedback` and `leave_requests`; CSV and Excel
  (openpyxl) exports. HR/admin only; the `report_scope` dependency forces HR to `team=hr` (403
  for `all`/`it`) and limits `days` to 30/90/180/365. `hr_cases` are never included (HR-only,
  admins may not see them). Export cells starting with `= + - @` (or tab/CR) get a leading `'`
  (`safe_cell`) against formula injection. Definitions (solved by AI, overdue, teams) are in the
  module docstring and `docs/06_DECISIONS.md`.
- Agents added since Phase 3 (`app/agents/`): `clarify.py` (clarifying questions for vague
  messages), `spelling.py` (typo fixes before routing), `leave_request.py` (step-by-step leave),
  `password_help.py` (a forgotten password → an IT ticket), `payslip.py` (own payslip in chat),
  `hr_confidential.py`, `general_chat.py`.
- `app/routers/hr_insights.py` (Phase 10) — `GET /api/hr/overview`,
  `GET`/`PATCH /api/hr/leave-requests` — company-wide headcount/leave posture and the real
  pending leave requests HR has to act on. HR/admin only.
- `app/routers/agents.py` grew `GET /api/agents/runs` (Phase 11) — recent runs across every
  user, backing Control Room's recent-activity table and Replay control. Admin only.
- `app/routers/eval.py` grew `GET /api/eval/runs/{id}` (Phase 11) — one eval run's full
  per-question breakdown. Admin only.
- `app/routers/admin.py` grew `GET /api/admin/audit-log` + `.../audit-log/actions` (Phase 11) —
  the first read-back of the `audit_log` table, populated since Phase 1 by every
  `mock_apis/__init__.py::log_action` call. Admin only.

## API endpoints (checked against the routers 2026-11-23)
Every endpoint below (except `/api/health` and `/metrics`) requires a bearer JWT
(`Authorization: Bearer <token>` from `POST /api/auth/login`). "Roles" lists who may call it
beyond the default (any authenticated user); "Ownership" notes self-vs-staff access rules
enforced via `app/deps.py::ensure_self_or_roles`.

| Method | Path | Roles / ownership | Request | Response |
|--------|------|--------------------|---------|----------|
| GET | `/api/health` | public | — | `{status, service, mock_mode, database, pgvector}` |
| GET | `/metrics` | public (Prometheus) | — | text exposition format |
| POST | `/api/auth/login` | public; throttled (`app/login_guard.py`) | `{email, password}` | `{access_token, token_type, user}`; 401 wrong email or password (same answer and timing either way); 429 + `Retry-After` after too many failures for the account (5 / 15 min) or the computer (20 / 15 min) |
| GET | `/api/auth/me` | any | — | `{id, name, email, role, department, title, manager_id}` |
| POST | `/api/staff-assistant/ask` | it_support, hr, admin | `{question, auto?, conversation_id?, follow_up?, ticket_id?, dept? (admin, no ticket), history?: [{q, a}] (max 6)}` | With `auto` (the chat page): `{route: "own"}` when the message is about the person themselves (nothing saved; the page then uses `/api/chat/stream`), else work help: `{route: "work", answer (Markdown, labelled steps with quotes), sources [{label, kind: guide\|solved_ticket, title, id}], grounded, found, dropped, used, model, dept, ticket}`, saved to the chat (`routed_to` `STAFF_IT`/`STAFF_HR`). A ticket (attached or a `TCK-…` number in the message) is used only if they can manage it; otherwise a polite refusal. Answers only from guides, same-problem solved tickets, the ticket and the person's records; audited as `ticket_ai_help` / `staff_assistant_used` without the question |
| POST | `/api/auth/logout` | any | — | `{success}`; records `signed_out` in the audit log (the token itself is dropped by the browser). `POST /api/auth/login` records `signed_in` / `sign_in_failed` (with the reason and IP) |
| POST | `/api/chat/stream` | any | `{message, conversation_id?}` | SSE event stream (`docs/01_ARCHITECTURE.md`). `conversation_id` must be the caller's own existing chat, else 404 "This chat is no longer available…". The person's message and the assistant's final answer / questions back are saved to the chat (a temporary password never is: the final event's internal `history_answer` is saved instead and stripped before sending). |
| GET | `/api/runs/{id}/events` | own run, or hr/admin, or it_support for runs linked to a ticket they can see | — | `{run_id, status, events}` |
| GET | `/api/approvals` | own (as approver: a manager sees only their team's), admin sees all | `?status=&scope=mine` (`mine` = addressed to me) | list of approvals, each with `approver_name`, `approver_role`, `attempt`, `resubmitted_from`, `previous_reason`, `previous_payload` |
| GET | `/api/approvals/mine` | anyone (own) | — | my access requests: status, `approver_name`, `comment` (reason), `attempt`, `resubmitted`, `can_resubmit` |
| POST | `/api/approvals/{id}/resubmit` | the requester, on a rejected access request not resent yet, under 3 attempts | `{justification (10-1000 chars), access_level? (read/write/admin)}` | my requests; a new pending approval linked by `resubmitted_from`, to the requester's manager (else the same admin if active); bell to the approver |
| POST | `/api/approvals/{id}/decide` | must be the approval's `approver_id`, or admin | `{decision, comment?}` | `{approval_id, status}` |
| POST | `/api/feedback` | own run, or admin | `{run_id, rating, resolved, comment?}` | `{reward, updated_bandit}` |
| POST | `/api/conversations` | any | `{title?}` | created conversation row; then removes the caller's chats beyond the 10 most recent (never one still waiting on something; runs are kept) |
| GET | `/api/conversations` | own | — | own chats, most recently active first, max 10: `id, title, status, created_at, last_activity_at, last_message, last_reply, message_count, has_ticket, work_help` |
| GET | `/api/conversations/{id}` | own, or hr/admin | — | `{conversation, messages}` |
| GET | `/api/tickets` | employee: own; it_support: IT/General + assigned + own; hr: HR + assigned + own; admin: all | `?status=&category=&scope=` (`mine`/`own`/`unassigned`/`asked`/`overdue`) | list of tickets |
| GET | `/api/tickets/{id}` | same visibility as the list | — | `{ticket, events}`; each event lists its `attachments` (name, type, size, `can_remove`; never the contents) |
| PATCH | `/api/tickets/{id}` | it_support/hr for their own team's tickets (or assigned to them); admin any | `{status?, priority?, assignee_id?, note?}` | updated `{ticket, events}` |
| GET | `/api/kb/search` | any; HR and IT support only their own dept (other dept → 403) | `?q=&dept=&strategy=&top_k=` | `{query, strategy, results}` |
| GET | `/api/kb/compare` | any; same dept rule as search | `?q=&dept=` | `{query, strategies: {name: results}}` |
| GET | `/api/kb/articles/{id}` | any; HR only HR policies, IT support only IT | — | `{article, chunks}`; `article.updated_by_name`; 404 for a removed policy or the other team's |
| GET | `/api/kb/articles` | hr/it_support/admin | — | `{policies: [...], manage_departments}` the policies you may see (HR: HR, IT support: IT, admin: all; not removed), newest change first; `manage_departments`: HR → `["HR"]`, IT support → `["IT"]`, admin → both |
| POST | `/api/kb/articles` | hr (HR), it_support (IT), admin (both) | `{dept, title, category, body, source_name?, notify_everyone}` | new policy (201); chunked + embedded straight away; 409 if the title exists in that dept |
| PUT | `/api/kb/articles/{id}` | the policy's team, or admin | `{mode: "append"\|"replace", text, title?, category?, source_name?, notify_everyone}` | updated policy; `append` adds the text under "## Update (date)"; the old version is saved |
| DELETE | `/api/kb/articles/{id}` | the policy's team, or admin | — | `{id, removed}`: hidden from the page and the assistant, kept in the DB |
| GET | `/api/kb/articles/{id}/versions` | hr (HR) / it_support (IT) / admin | — | `{versions: [...]}` earlier versions, newest first |
| POST | `/api/kb/extract-text` | hr/it_support/admin | multipart `file` (PDF, .docx, .txt, .md; ≤ 10 MB) | `{text, file_name, suggested_title}`; nothing is stored (413 too big, 415 wrong type, 422 no readable text) |
| GET | `/api/analytics/kpis` | hr/admin | — | run/feedback/ticket/approval KPIs |
| GET | `/api/analytics/timeseries` | hr/admin | `?days=` | daily run/rating series |
| GET | `/api/analytics/departments` | hr/admin | — | per-route (IT/HR) breakdown |
| GET | `/api/agents/status` | any | — | per-agent 24h event/latency/error counts |
| GET | `/api/agents/live` | any (anonymised unless admin) | — | always-on aggregated SSE of all `agent_events` |
| GET | `/api/bandit/stats` | hr/admin | — | arm pulls, avg reward, regret, context win rates |
| POST | `/api/eval/run` | admin | — | `{eval_run_id, summary}` |
| GET | `/api/eval/runs` | admin | — | list of past `eval_runs` |
| GET | `/api/eval/runs/{id}` | admin | — | one eval run's summary + full per-question `eval_results` breakdown |
| POST | `/api/admin/reset-demo` | admin | — | `{success, message}` (wipes + reseeds all data) |
| GET | `/api/costs` | hr/admin | `?days=` | token/$ breakdown by day/route/model |
| GET | `/api/reports/summary` | hr/admin (HR: HR data only) | `?days=30\|90\|180\|365&team=all\|it\|hr` | conversations, solved by AI, escalated, AI-solved rate (null when nothing to measure), tickets total/open/overdue/resolved by staff, avg rating, AI cost, leave counts (null for IT) |
| GET | `/api/reports/monthly` | hr/admin (HR: HR data only) | same | `{team, days, months: [...]}` one row per month: same measures per month, empty months included |
| GET | `/api/reports/breakdown` | hr/admin (HR: HR data only) | same | tickets by team (IT/HR), status, priority, category |
| GET | `/api/reports/export.csv` | hr/admin (HR: HR data only) | same | CSV download: Summary, Monthly, Breakdown, Tickets sections; formula-injection safe |
| GET | `/api/reports/export.xlsx` | hr/admin (HR: HR data only) | same | Excel download, one sheet per section; formula-injection safe |
| GET | `/api/hr/overview` | hr/admin | — | headcount by dept, leave-request counts, leave-balance utilization, upcoming approved leave |
| GET | `/api/hr/leave-requests` | hr/admin | `?status=` | list of leave requests |
| PATCH | `/api/hr/leave-requests/{id}/decide` | hr/admin | `{decision}` | `{id, status}` — approving increments the matching `leave_balances.used_days` |
| GET | `/api/agents/runs` | admin | `?limit=` | recent `agent_runs` across every user, with requester name |
| GET | `/api/admin/audit-log` | admin | `?action=&actor_id=&limit=` (max 100)`&routine=` | newest entries (the admin Overview's latest few), same shape as below |
| GET | `/api/admin/audit-log/paged` | admin | `?page=&category=&q=&period=24h\|today\|7d\|30d\|90d\|all&start=&end=&action=&actor_id=&routine=` | `{items, total, page, page_size: 25}`, newest first. Each item: `id, ts, actor_id, actor_name, actor_role, actor_email, action, event, category, category_label, target_type, target_type_label, target_id, target_label, text, note, tone (success\|danger\|info\|neutral), where, why, changes [{field, before, after}], changes_missing, facts [[label, value]], ip` (`text` is the plain sentence from `app/audit_text.py`, `event` the short badge name; a blocked message's words and ticket note text are never included). `q` matches who, the target or its id. Routine sign-ins / sign-outs / failed sign-ins (`ROUTINE_ACTIONS`) are recorded but left out unless `routine=true` (since 2026-11-29); with `routine=true` and no filters it is the whole log |
| GET | `/api/admin/audit-log/new` | admin | `?since=<iso>` + the same filters | `{count}` of matching entries after `since`: the page's 15-second live check |
| GET | `/api/admin/audit-log/overview` | admin | — | `{summary: {total, last_24h, people, changes}, actors [{id, name, role}], events [{action, label, category, category_label}]}`: the Audit Log's cards and filter choices, routine sign-ins left out |
| GET | `/api/admin/audit-log/export.csv` | admin | the same filters | CSV (UTF-8 with BOM, newest first, at most 10,000): When, Who, Role, Event, What happened, Area, Target type, Target, Where, Why; text cells starting with = + - @ are prefixed with an apostrophe |
| GET | `/api/admin/audit-log/categories` | admin | — | `[{key, label}]` areas for the filter |
| GET | `/api/admin/users` | admin | `?q=&role=&state=active\|deactivated\|all` | `{people: [...], departments, managers}`; each person has `first_sign_in_pending` (still on a temporary password), `manager_id`, `manager_name`; `managers` = active managers for "Reports to" |
| POST | `/api/admin/users` | admin | `{name, email, role, department, title?, manager_id?}` | `{person, temporary_password, expires_at}` (201): password shown once, works 7 days, must be changed at first sign-in; standard leave balances created; 409 email taken |
| PATCH | `/api/admin/users/{id}` | admin (not your own role) | any of `{name, email, role, department, title, manager_id}` (`manager_id: null` = no manager) | `{person, released, requests_moved}`; a role change puts open tickets / HR cases the new role can't work back in the queue; "Reports to" must be an active manager, not themselves, not someone who reports to them (422); waiting access requests move to the new approver (a demoted manager's go to an admin), who is told |
| POST | `/api/admin/users/{id}/deactivate` | admin (not yourself; never the last active admin) | — | `{person, released, requests_moved}`: signed out at once, open tickets and HR cases back in the team queue, access requests waiting on them re-routed |
| GET | `/api/manager/overview` | manager | — | `{today, away_days, team, away, waiting, recent_decisions}`: their direct reports (name, title, department, `away_until`), approved leave of those reports from today to +30 days (type and dates, never the reason), access requests waiting on them, their 5 latest decisions (`routers/manager.py`) |
| GET | `/api/profile` | any signed-in person (own record only) | — | My profile, read-only: `{name, email, role, department, title, joined_at, manager_name, manager_approves, previous_sign_in, team_size}`; `previous_sign_in` = the `signed_in` audit entry before the current one; `team_size` for managers only (`routers/profile.py`) |
| GET | `/api/track` | any signed-in person (own requests only) | — | My requests tracker: `{items, counts: {open, finished}}`; each item `{kind: ticket\|access\|leave, id, title, ref, created_at, updated_at, state: open\|done\|declined, status_label, steps [{label, state: done\|current\|todo\|failed}], timeline [{at, text}], link, access}`; in-progress first, then latest activity. Ticket timelines use only public events (never internal notes); repeated hand-overs collapse to the last; `access` is the `/api/approvals/mine` row for resubmitting (`routers/track.py`) |
| POST | `/api/admin/users/{id}/reactivate` | admin | — | `{person}` |
| GET | `/api/admin/audit-log/actions` | admin | — | distinct `action` values seen so far |
| POST | `/api/auth/change-password` | any (also the limited session after a temporary password; anyone from My profile) | `{current_password, new_password}` | new full `{access_token, token_type, user}`; error wording says "temporary" only for a temporary-password session; audit `change_password` |
| POST | `/api/auth/forgot-password` | anyone (no sign-in) | `{email}` | `{message}`: always the same; if the email has an active account, a 6-digit code (10 min, once) goes to that work email in the background. 400 for something that isn't an email; 429 after 3 per email / 20 per computer in 15 min |
| POST | `/api/auth/forgot-password/reset` | anyone (no sign-in) | `{email, code, new_password}` | `{success}`; sets the HelpDesk password (normal rules), clears the sign-in lockout, bell + email to the person. 400 "That code isn't right, or it has expired" for any wrong / old / used code (counts as a failed sign-in; 5 wrong tries end the code) |
| POST | `/api/auth/forgot-password/it-help` | anyone (no sign-in) | `{email}` | `{message}`: always the same; for an active account with no such ticket open, a high-priority IT ticket (`helpdesk_password`) and a bell + email to the person. 429 after 2 per email in 15 min |
| POST | `/api/approvals/{id}/undo` | the approver or admin, within 5 s of deciding | — | approval back to pending |
| POST | `/api/hr/leave-requests/{id}/undo` | hr/admin, within the undo window | — | leave request back to pending |
| POST | `/api/tickets` | anyone signed in | multipart: `team` (IT/HR), `topic` (from `FORM_TOPICS`), `subject` (3–120), `description` (≤4000), `priority` (low/medium/high; staff also urgent), optional `for_user_id` (staff: their team's area; admin: any), optional `files` (≤5) | 201, the new ticket `{ticket, events, …}`. "Raise a ticket" without the AI: same routing, deadline, follow-up and audit as an AI ticket; 10 per person per hour |
| GET | `/api/tickets/requesters` | it_support/hr/admin | `?q=` (2+ letters) | up to 8 active people `{id, name, department, title}`, to raise a ticket for |
| GET | `/api/tickets/staff` | it_support/hr/admin | — | staff people a ticket can be assigned to |
| GET | `/api/tickets/consults` | it_support/hr/admin (admin sees all) | — | questions asked to an admin about tickets |
| POST | `/api/tickets/{id}/claim` | the owning team, or admin | — | "Take it": assign to me + in progress |
| POST | `/api/tickets/{id}/messages` | anyone who can see the ticket | `{body, kind}`: `reply` / `question` (waits for the employee) / `internal` (staff only); employees can only `reply` | ticket with the new message |
| GET | `/api/tickets/paged` | same visibility and filters as `GET /api/tickets` | `?page=&status=&category=&scope=` | `{items, total, page, page_size: 25}`, newest first: the Tickets page. `GET /api/tickets` (every ticket) stays for the Overview pages and the side panel |
| GET | `/api/tickets/{id}/followers/candidates` | the requester or the team (not on HR tickets) | `?q=` (2+ letters) | up to 8 active people `{id, name, department, title}` (no emails), not the requester or current followers |
| POST | `/api/tickets/{id}/followers` | the requester or the team; IT / General tickets only | `{user_id}` | ticket; up to 10 followers; 409 if already following; bell to the person added |
| DELETE | `/api/tickets/{id}/followers/{user_id}` | the follower themselves, the requester or the team | — | ticket, or `{stopped_following: true}` if you can no longer see it |
| POST | `/api/tickets/{id}/extend` | the team working it (owning team, assignee) or admin; not on finished tickets | `{hours: 1-2160, reason}` | ticket; deadline moved later by `hours` (must end in the future), public history line with the reason, bell notification to the employee. A priority change via PATCH restarts the deadline from now instead |
| POST | `/api/tickets/{id}/attachments` | anyone who can post a message on it (same rules as `/messages`) | multipart: `files` (1-5, 10 MB each; PNG/JPG/GIF/WebP, PDF, .docx, .xlsx, .txt/.log/.csv; contents checked, `app/ticket_files.py`), `body?` (empty = "Shared a file."), `kind` | ticket with the new message and its files; one bad file refuses everything (400), nothing saved |
| GET | `/api/tickets/{id}/attachments/{attachment_id}` | anyone who can see the ticket; files on internal notes: staff only (404 for the employee) | — | the file, as a download (`Content-Disposition: attachment`, server-checked type) |
| DELETE | `/api/tickets/{id}/attachments/{attachment_id}` | the person who added it, or admin | — | ticket; the file is deleted and the history gets an `attachment_removed` line |
| POST | `/api/tickets/{id}/consult` | it_support/hr on their team's ticket | `{target_role: "admin", question}` | asks an admin; the employee doesn't see it |
| POST | `/api/tickets/{id}/consults/{cid}/answer` | admin | `{answer}` | answer added as an internal note |
| POST | `/api/tickets/{id}/temporary-password` | it_support/admin on the team's "can't sign in" ticket (`context.kind = helpdesk_password`, from the sign-in page); not your own | — | `{temporary_password, expires_at, ticket}`: a temporary HelpDesk password (15 min, must be changed at sign-in), shown once, never stored on the ticket. 400 on other tickets (other passwords are reset in their own systems) |
| GET | `/api/hr-cases/contact` | any | — | HR contact details |
| POST | `/api/hr-cases` | any | `{category, subject, description, people_involved?, incident_date?, urgency, anonymous, preferred_contact…}` | new case `HR-NNNN` (safety always urgent) |
| GET | `/api/hr-cases/mine` | any | — | own cases |
| GET | `/api/hr-cases` | **hr only** (not admin) | `?status_filter=` | all cases |
| GET | `/api/hr-cases/{id}` | the reporter, or hr | — | case + messages |
| POST | `/api/hr-cases/{id}/messages` | the reporter, or hr | `{body}` | added message |
| PATCH | `/api/hr-cases/{id}` | hr only | `{status?, assign_to_me?, resolution_note?}` | updated case |
| GET | `/api/notifications` | any (own) | — | own notifications |
| GET/PUT | `/api/notifications/preferences` | any (own) | `{email: "important"\|"all"\|"off"}` | email preference |
| POST | `/api/notifications/read-all`, `/api/notifications/{id}/read` | any (own) | — | marked read |

Phase 10 added `team`/`hr_insights` (above). Note `POST /api/approvals/{id}/decide` is a POST,
not PATCH, despite every Phase 10 decide/update action otherwise being a PATCH — a real bug
found during Phase 10 live verification came from assuming otherwise (see
`docs/phases/PHASE_10.md`). Phase 11 added `GET /api/agents/runs`, `GET /api/eval/runs/{id}`,
and the two `/api/admin/audit-log*` endpoints — see `docs/phases/PHASE_11.md`.

Phase 3 shipped `chat`/`approvals`/`feedback` without auth — `user_id`/`approver_id` were passed
directly in the request body. Phase 4 retrofitted all three onto the real JWT dependency
(`app/deps.py::get_current_user`/`require_roles`/`ensure_self_or_roles`) and removed those body
fields in favor of the authenticated identity.

## Agent prompts (verbatim system prompts, Phase 3)
- **the Front Desk Agent** (`app/agents/supervisor.py::SYSTEM_PROMPT`): routing classifier instructions, strict
  JSON output `{route, confidence, needs_action, intent}`, IT vs. HR vs. OTHER routing guide.
- **the IT Support Agent** (`app/agents/it_support.py::SYSTEM_PROMPT`) / **the HR Support Agent**
  (`app/agents/hr_policy.py::SYSTEM_PROMPT`): "answer using only the knowledge base excerpts
  provided", numbered steps where relevant, under 150 words, never invent unsupported info. The
  user prompt (built in `app/agents/knowledge_agent.py::answer_from_knowledge`) is the question
  plus the top 3 retrieved chunks, separated by `---`.
- **the Task Action Agent** (`app/agents/action.py::SYSTEM_PROMPT`): "call exactly one tool", resolve relative
  dates, always explain that `request_access` needs approval (their manager's, or an admin's). Tool schemas: `TOOLS` in
  the same file.
- **the Privacy Agent** and **the Ticket Agent** have no LLM prompts (rules-based / template-based respectively).
- **the Feedback Agent** has no LLM prompt (pure computation: `compute_reward` + LinUCB update).
