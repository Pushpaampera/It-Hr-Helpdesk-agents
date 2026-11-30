# 00 — Project Overview

## Goal
A runnable demo of an enterprise IT/HR helpdesk run by a team of cooperating AI agents, built
to impress a non-technical HR audience in a live demo. Real RAG over pgvector, real LangGraph
agent orchestration, real SSE event stream — the cinematic frontend animation is driven only by
genuine backend events, never fake timers.

## Users and roles
(Updated 2026-11-30. The original `manager` role was replaced by `it_support` on 2026-11-19, and
the manager-only Team page was removed on 2026-11-20 — see `docs/07_CHANGELOG.md`.)
- **employee** — asks the AI Assistant questions (answers, leave requests, password help,
  payslips, access requests), raises IT / HR tickets themselves with the "Raise a ticket" form
  (no AI) or lets the assistant raise one, follows their own tickets, Talk to HR for private
  matters. Sees only their own data.
- **manager** (since 2026-11-28; a new, narrower role) — everything an employee does for
  themselves, plus Approvals for access requests from the people who report to them, and an
  Overview of who in their team is away (approved leave: type and dates only). No HR records,
  payslips, other people's tickets or reports.
- **it_support** — works IT / General tickets the AI couldn't solve (including forgotten passwords:
  they reset those in each system's own tools, and issue a temporary HelpDesk password from a
  "can't sign in" ticket), raises IT tickets for employees who phone or walk up, gets repeated
  reminders for tickets nearing or past their deadline, and uses the assistant and Talk to HR for
  their own needs.
- **hr** — HR Dashboard (leave approvals, who's away), HR tickets (and raising them for
  employees), Private Cases (HR only, not even admin), Company Policies.
- **admin** — decides access requests from people with no manager, and can step in on any (Approvals), People (including who
  reports to which manager: "Reports to"), Company Policies, Control
  Room, Reinforcement Lab, Evaluation, Costs, Audit Log; answers IT/HR questions on tickets; is
  told when an overdue ticket has been ignored after 3 reminders (escalation).

**Every role also has:**
- **My profile** (click your name in the sidebar): own details, read-only (role, department,
  title, manager, previous sign-in; a manager's team size), change password, email and desktop
  notification settings.
- **My requests**: one tracker for everything you asked for (tickets, access requests, leave),
  each with simple steps and a dated timeline.
- **Desktop pop-ups** (opt-in): a short system notification when something new arrives while
  the HelpDesk tab is in the background. Title only, never the details.
- **Back arrow**: returns to the page you came from, and an open chat is kept.

**Several managers:** there is one Manager role. Each employee's "Reports to" (`users.manager_id`)
says whose approvals their access requests go to. Every manager sees the same screens, but only
their own team, and can decide only requests addressed to them.

The sidebar per role is `frontend/src/layouts/navItems.ts`.

Role checks are enforced in the backend (`app/deps.py` dependencies on every router), not just
hidden in the UI.

## Demo accounts (password `Demo@1234` for all; restored by `poetry run reset-demo`)
Every role lands on Overview after signing in; each role has its own Overview.
| Role | Email |
|------|-------|
| employee | emma.employee@acme.test (main demo employee; also priya.sharma@ and aiden.ramirez@acme.test) |
| manager | maya.manager@acme.test (manages Emma, Priya and Aiden) |
| it_support | ivan.it@acme.test |
| hr | hannah.hr@acme.test |
| admin | alex.admin@acme.test |

## Agent list (internal name → friendly name shown to the audience, model)
| Internal | Friendly name / job | Model |
|----------|---------------------|-------|
| Supervisor | **Front Desk Agent** | Groq `llama-3.1-8b-instant` |
| Guard | **Privacy Agent** | rules engine, no LLM |
| IT Support | **IT Support Agent** | Gemini Flash-Lite |
| HR Policy | **HR Support Agent** | Gemini Flash-Lite |
| Action Agent | **Task Action Agent** (also step-by-step leave requests, password help (an IT ticket), payslips: `leave_request.py`, `password_help.py`, `payslip.py`) | Groq `openai/gpt-oss-20b` (tool calling) |
| Ticketing | **Ticket Agent** | Groq `openai/gpt-oss-20b` |
| Feedback | **Feedback Agent** | rules + bandit update, no LLM call |

All LLM calls route through `backend/app/agents/llm.py`: retries, fallback between providers,
token/latency accounting, and `LLM_MOCK_MODE` support for deterministic offline demos.

## Full tech stack
**Backend**: Python 3.11+, FastAPI, Uvicorn, SQLAlchemy 2 (+ plain SQL migration files instead
of Alembic — see `docs/06_DECISIONS.md`), psycopg 3, pgvector, LangGraph, langchain-core, groq
SDK, google-genai SDK, sentence-transformers (local `all-MiniLM-L6-v2`, 384 dims — no embedding
API key needed), cross-encoder `cross-encoder/ms-marco-MiniLM-L-6-v2`, Postgres full-text search
for BM25 (no `rank-bm25` package), pydantic v2, python-jose, passlib[bcrypt], sse-starlette,
numpy, pytest, tenacity, prometheus-client. Optional langfuse (off unless keys present).

**Frontend**: Vite + React 18 + TypeScript, react-router-dom, three, @react-three/fiber,
@react-three/drei, @react-three/postprocessing, framer-motion, gsap (+ ScrollTrigger), zustand,
recharts, lucide-react, react-markdown + remark-gfm, @fontsource (Montserrat is the UI font;
OpenDyslexic for the "easy-to-read font" setting; installed locally). 3D (three / react-three)
is now used only for the landing page's hero orbit (`src/three/HeroOrbit.tsx`).

## Constraints
See `CLAUDE.md` for the authoritative, always-loaded list (no Docker/sudo/CI/Tailwind, secrets
only via `.env`, pgvector-only database, no placeholders, `LLM_MOCK_MODE` support, 60fps target).
