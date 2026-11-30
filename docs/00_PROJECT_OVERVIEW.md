# 00 — Project Overview

## Goal
A runnable demo of an enterprise IT/HR helpdesk run by a team of cooperating AI agents, built
to impress a non-technical HR audience in a live demo. Real RAG over pgvector, real LangGraph
agent orchestration, real SSE event stream — the cinematic frontend animation is driven only by
genuine backend events, never fake timers.

## Users and roles
(Updated 2026-11-23. The original `manager` role was replaced by `it_support` on 2026-11-19, and
the manager-only Team page was removed on 2026-11-20 — see `docs/07_CHANGELOG.md`.)
- **employee** — asks the AI Assistant questions (answers, leave requests, password help,
  payslips, access requests), follows their own tickets, Talk to HR for private matters. Sees
  only their own data.
- **manager** (since 2026-11-28; a new, narrower role) — everything an employee does for
  themselves, plus Approvals for access requests from the people who report to them, and an
  Overview of who in their team is away (approved leave: type and dates only). No HR records,
  payslips, other people's tickets or reports.
- **it_support** — works IT / General tickets the AI couldn't solve (including forgotten passwords:
  they reset those in each system's own tools, and issue a temporary HelpDesk password from a
  "can't sign in" ticket), and uses the assistant and Talk to HR for their own needs.
- **hr** — HR Dashboard (leave approvals, who's away), HR tickets, Private Cases (HR only, not
  even admin), Company Policies.
- **admin** — decides access requests from people with no manager, and can step in on any (Approvals), People, Company Policies, Control
  Room, Reinforcement Lab, Evaluation, Costs, Audit Log; answers IT/HR questions on tickets.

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
