# 05 — Runbook

## Short way: `make` (from the top folder)
`make` alone lists every command. Each one just runs the normal commands below, which still work
on their own. Commands that wipe data ask first; add `YES=1` to skip the question.
| Command | What it does |
|---------|--------------|
| `make setup` | Install backend (Poetry) and frontend (npm) |
| `make migrate` | Back up the database to `backups/db-<date>.dump`, then apply new migrations |
| `make dev` | Start backend + frontend together; Ctrl+C stops both. Stops early if a port is busy |
| `make backend` / `make frontend` | Start only one of them |
| `make db-backup` | Back up the database only |
| `make reset-demo` | Put the demo data back (asks first) |
| `make check` | Types + production build + backend loads (changes no data) |
| `make test` | Every backend test; ends by resetting the demo data (asks first) |
| `make eval` | The 70-question accuracy check |
| `make backup` | Back up the whole project (`scripts/backup.sh`) |

Ports default to 8000 (backend) and 5173 (frontend); change them with e.g.
`make dev API_PORT=8010 WEB_PORT=5180`.

## Setup (first time, no sudo required)
```bash
# Backend
cd backend
poetry config virtualenvs.in-project true --local   # already done in this repo
poetry install

# Fill in your own .env at the repo root (copy from .env.example if you need a fresh one).
# DATABASE_URL must point at a Postgres database you control. This machine runs Postgres 17
# locally on port 5433 (not the default 5432) — confirm with `pg_lsclusters`.

poetry run migrate     # creates the pgvector extension + all tables (migrations 0001-0024)
poetry run seed          # generates + embeds all seed data (idempotent, ~10-15s after models
                          # are already downloaded once)
poetry run dev          # backend on http://localhost:8000

# Frontend (separate terminal)
cd frontend
npm install
npm run dev              # frontend on http://localhost:5173, proxies /api to :8000
```

Retrieval sanity check (Phase 2):
```bash
poetry run search "VPN error 619" --strategy hybrid_rerank
poetry run search "VPN error 619" --strategy lexical_heavy
poetry run search "my laptop is super slow" --strategy semantic_heavy
poetry run search "parental leave policy" --strategy hybrid_rerank --dept HR
```

Later phases add:
```bash
poetry run simulate-feedback --n 500      # Phase 4+: synthetic bandit feedback
poetry run eval                           # run the golden-set evaluation (also triggerable live
                                           # from the Evaluation page as admin, or
                                           # POST /api/eval/run)
poetry run reset-demo                     # restore the small hand-written demo data set
poetry run refresh-kb                     # after editing help articles in
                                           # seed/generators/knowledge.py: re-chunks and
                                           # re-embeds only the articles whose text changed
                                           # (skips policies changed on the Company Policies
                                           # page; HR / IT support normally use that page)
```

## Verifying everything is working
```bash
cd backend && poetry run pytest -q        # 540 tests (540 passed 2026-11-30); resets the demo data when done
# Read-only check of just the reports, without the demo-data reset:
cd backend && poetry run pytest tests/test_reports.py -q --noconftest
cd frontend && npx tsc -b --noEmit && npm run build
```
Then log in at `http://localhost:5173` as each of the five demo roles below and confirm each
role's nav items load. `docs/08_TESTING_AND_EVAL.md` has the current golden-set pass rate and
known failing cases; `docs/09_DEMO_SCRIPT.md` has the full live walkthrough.

## Demo accounts (all password `Demo@1234`)
Every role lands on Overview after signing in.
| Role | Email |
|------|-------|
| employee | `emma.employee@acme.test` (also `priya.sharma@` and `aiden.ramirez@acme.test`) |
| manager | `maya.manager@acme.test` (manages Emma, Priya and Aiden) |
| it_support | `ivan.it@acme.test` |
| hr | `hannah.hr@acme.test` |
| admin | `alex.admin@acme.test` |

## Resetting demo data
**Before every demo:** `make reset-demo YES=1` (or `cd backend && poetry run reset-demo`; about a second). It puts back the
small hand-written demo set — 7 people (Emma Employee is the main one; Priya Sharma and Aiden
Ramirez; Maya Manager, who manages those three; Ivan IT, Hannah HR, Alex Admin), ~27 past conversations, 11 tickets, 4 leave requests, 4
access requests and 1 private HR case — and removes anything created while clicking around. The
knowledge base and golden questions are kept. Running the backend tests also ends with this reset.
Start the backend with `poetry run dev` (not plain `uvicorn --reload`): it limits how long a
code-reload waits for open chat streams, so the server can't hang on a reload.

`POST /api/admin/reset-demo` (admin JWT required) truncates and re-seeds every table to the
pristine state `poetry run seed` produces — useful before a fresh demo run after live clicking
has changed ticket/approval/leave state. No frontend button exists for this (its UI was Phase
10B scope, which was explicitly skipped); call it directly:
```bash
TOKEN=$(curl -s -X POST localhost:8000/api/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"alex.admin@acme.test","password":"Demo@1234"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
curl -s -X POST localhost:8000/api/admin/reset-demo -H "Authorization: Bearer $TOKEN"
```
This is a genuine, irreversible wipe of every seeded table — only run it against a local/demo
database, never anything containing real data.

## `.env` variables (names only — see `.env.example`; never put real values in this file)
`GROQ_API_KEY`, `GEMINI_API_KEY`, `DATABASE_URL`, `JWT_SECRET`, `JWT_EXPIRE_MINUTES`,
`FRONTEND_ORIGIN`, `LLM_MOCK_MODE`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `APP_ENV`,
`LOGIN_MAX_FAILURES_PER_ACCOUNT`, `LOGIN_MAX_FAILURES_PER_IP`, `LOGIN_WINDOW_MINUTES`,
`SLA_WATCH_ENABLED` (ticket follow-up reminders, default on), `SLA_WATCH_INTERVAL_MINUTES`
(how often it checks, default 5).

## Running on the company server (production)
- Set `APP_ENV=production` and a `JWT_SECRET` of at least 32 random characters in `.env`
  (for example the output of `python -c "import secrets; print(secrets.token_urlsafe(48))"`).
  The backend refuses to start otherwise, with a message saying why.
- Production turns off `/docs`, `/redoc` and `/openapi.json` and sends HSTS (HTTPS only), so
  serve the site over HTTPS.
- **Behind a proxy or load balancer**, start uvicorn with `--proxy-headers
  --forwarded-allow-ips=<the proxy's address>`. Without it every visitor appears to come from
  the proxy, and the per-computer sign-in limit (20 failures) would block everyone at once.
- The frontend's own security headers are set by the web server that serves the built frontend
  (`npm run build` output), not by the backend.
- Someone locked out by wrong passwords: wait `LOGIN_WINDOW_MINUTES` (15), or clear their rows:
  `DELETE FROM login_attempts WHERE email = '<their email, lower-case>'`. `reset-demo` clears all.
- Before company use, hide the sign-in page's "Quick sign-in" demo buttons and demo password.
- **Paused chats** (migration `0017`) are kept in the database, so restarting the backend (an
  update, maintenance) no longer loses a chat waiting for an approval or a reply, and several
  backend processes can share the work. Each chat turn opens one extra short-lived database
  connection. The live stream to an open chat window is still per process (see `HANDOFF.md`).
- **Ticket files** (migration `0015`) are kept in the database, so the normal database backup
  includes them. The app accepts up to 5 files of 10 MB in one message; set the proxy / web
  server's request size limit to about 60 MB (e.g. nginx `client_max_body_size 60m;`) so bigger
  uploads are refused before they reach the backend.

## Troubleshooting
- **`DATABASE_URL is not set`** when running `migrate`/`dev`/`seed`: `.env` is missing or empty
  at the repo root. Copy `.env.example` to `.env` and fill in your Postgres connection string.
- **pgvector extension creation fails with a permissions error**: the connected role lacks
  CREATEDB/superuser. Ask whoever administers the Postgres server to run
  `CREATE EXTENSION vector;` once on the target database, then retry `poetry run migrate`. The
  app deliberately stops instead of silently using a different database.
- **Port 5173/8000 already in use**: a previous `npm run dev`/`poetry run dev` is still running;
  `pkill -f vite` / `pkill -f uvicorn` or let Vite auto-pick the next free port (5174, ...).
  `make dev` checks both ports first and says which one is busy.
- **`poetry run seed` is slow or needs internet the first time**: `sentence-transformers`
  (`all-MiniLM-L6-v2`) and the cross-encoder (`cross-encoder/ms-marco-MiniLM-L-6-v2`) download
  their weights from Hugging Face on first use and cache them locally afterward (under
  `~/.cache/huggingface`) — this needs internet once, not on every run.
- **`poetry run seed` says "users table is not empty — seed already applied, skipping"**: this
  is expected, intentional idempotency, not an error — the seed only runs once per empty
  database.
- **HNSW index creation fails**: the installed pgvector extension predates HNSW support (added
  in pgvector 0.5.0). `poetry run migrate` detects this and automatically creates an `ivfflat`
  index instead — no action needed.
- **GPU/WebGL problems in the browser** (added from Phase 5 onward): use the "Reduce motion"
  toggle; the 3D scenes fall back to a simplified static rendering path.

## Backups
`scripts/backup.sh` creates `backups/helpdesk-<timestamp>.tar.gz` of the whole project minus
`node_modules/`, `.venv/`, `backups/`, and `.env`. Run it at the end of every phase.
