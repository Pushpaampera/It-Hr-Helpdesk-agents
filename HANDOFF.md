# HANDOFF.md — what the project is right now

**Last updated: 2026-11-27** (paused chats that survive a restart, CC on tickets, resubmitting rejected access requests and a working "Stop animations", not yet committed; files on tickets, ticket deadlines and page-by-page lists committed in `078fd9e`; see
`docs/07_CHANGELOG.md`. Everything before that is committed, up to `078fd9e`).

This file is the **current-state snapshot**: what exists today, who can do what, how to run it.
It is rewritten, not appended to, whenever something it describes changes.
- History of every change (what and why, newest first): `docs/07_CHANGELOG.md`.
- What's being worked on and what's next: `PROGRESS.md` (top "RESUME HERE" block).
- Why things were built the way they were: `docs/06_DECISIONS.md`.

If this file and the code disagree, the code wins: fix this file.

## What the project is
**Ampera HelpDesk**: an IT/HR helpdesk run by a team of cooperating AI agents, built as a live
demo for a non-technical HR audience. Employees ask questions in a chat; agents answer from the
company's help articles, carry out tasks (leave, password resets, payslips, access requests), and
raise tickets for people when the AI can't solve something.
- **Backend**: FastAPI (Python) + LangGraph agents + PostgreSQL with pgvector (search by meaning
  over the help articles). AI models: Groq and Gemini, each falling back to the other.
- **Frontend**: Vite + React + TypeScript, plain CSS, Ampera colours (navy + magenta, Montserrat).
- **`LLM_MOCK_MODE=true`** (or no API keys set) makes every agent use fixed, repeatable answers
  with no AI calls, so the demo can never fail because of an API or the internet.

## Roles (enforced in the backend, not only hidden in the UI)
There is **no manager role** any more (replaced by IT support on 2026-11-19, migration 0007).

| Role | Sidebar pages | What they do |
|------|---------------|--------------|
| employee | Overview, Ask the Assistant, Tickets, My requests, Talk to HR | Ask questions, request leave / access / payslips / password help, follow their tickets, raise private HR cases |
| it_support | Overview, Ask the Assistant, Tickets, My requests, Password Resets, Company Policies, Talk to HR | Work IT / General tickets the AI couldn't solve (take, reply, ask an admin, resolve); reset company account passwords; add / update / remove IT policies; also use the assistant for their own needs |
| hr | Overview, Ask the Assistant, Tickets, My requests, HR Dashboard, Private Cases, Company Policies, Reports | Approve/decline leave, work HR tickets, handle confidential cases (HR only, not even admin), add / update / remove HR policies, HR-only reports + CSV/Excel |
| admin | Overview, Ask the Assistant, Tickets, My requests, Password Resets, People, Approvals, Company Policies, Reports, Control Room, Reinforcement Lab, Evaluation, Costs, Audit Log | Add / edit / deactivate people, decide access requests, answer IT/HR questions on tickets, manage IT and HR policies, watch agents live, run evaluations, reports for every team, see costs and the audit log |

Source of truth: `frontend/src/layouts/navItems.ts` (sidebar) and `backend/app/deps.py` +
each router's `require_roles(...)` (real enforcement).

## Demo accounts (password `Demo@1234` for all)
| Person | Email | Role |
|--------|-------|------|
| Emma Employee (main demo employee) | `emma.employee@acme.test` | employee |
| Priya Sharma | `priya.sharma@acme.test` | employee |
| Aiden Ramirez | `aiden.ramirez@acme.test` | employee |
| Ivan IT | `ivan.it@acme.test` | it_support |
| Hannah HR | `hannah.hr@acme.test` | hr |
| Alex Admin | `alex.admin@acme.test` | admin |

Demo data is small and hand-written (`backend/app/seed/generators/demo_data.py`): ~27 chats,
11 tickets, 4 leave requests, 4 access requests, 1 private HR case. Restore it with
`poetry run reset-demo` before every demo.

## The agents (`backend/app/agents/`)
| Agent | Name shown | Job |
|-------|-----------|-----|
| `guard.py` | Gus, Privacy Guardian | Blocks requests for other people's private data (rules, no AI) |
| `supervisor.py` | Sage, Request Router | Decides where a message goes (IT, HR, task, or other) |
| `it_support.py` | Iris, IT Specialist | Answers IT questions from the help articles, with sources |
| `hr_policy.py` | Hana, HR Policy Expert | Answers HR questions from the help articles, with sources |
| `action.py` (+ `leave_request.py`, `password_reset.py`, `payslip.py`) | Atlas, Task Doer | Carries out tasks: step-by-step leave requests, password resets with emailed codes, showing your payslip, access requests |
| `ticketing.py` | Tess, Case Handler | Creates a ticket when the answer didn't help and the person says yes |
| `feedback.py` | Finn, Quality Keeper | Records ratings and updates the strategy learner (bandit) |

Helpers: `clarify.py` (asks a clarifying question with one-click options when a question is too
vague), `spelling.py` (fixes typos like "pasword" before routing), `llm.py` (all AI calls, retries,
provider fallback, mock mode). The flow chart wiring them together is `graph.py`.

**Chat flow**: Gus → Sage → specialist → "Did this solve your problem?" → if No, offer a ticket →
if Yes, Tess creates it → Finn. Leave, password and payslip requests are recognised by word
checks (not AI guesses) and go straight to Atlas. Nothing is sent or changed without a "yes".

## Main features (details and dates in `docs/07_CHANGELOG.md`)
- **Ask the Assistant**: live agent activity panel driven by real backend events (SSE), answers
  in Markdown with only the sources actually used, voice input and read-aloud, welcome screen and
  side panel that differ by role, clarifying questions for vague messages, typo forgiveness.
- **Leave**: Atlas asks only for what's missing (type, dates, reason), shows a summary, sends to
  HR on "yes"; HR approves on the HR Dashboard; the employee gets a notification/email.
- **Password help**: for Windows/VPN, Email, Payroll portal, HR portal. 6-digit code by email,
  temporary password, forced change at next sign-in (`/change-password`). 3 wrong codes → blocked
  and a high-priority IT ticket. IT support / admin can reset from the Password Resets page.
- **Payslips**: "show my payslip for October" shows gross, deductions and net pay (own only).
- **Tickets**: role-scoped lists, take / reply / ask an admin / resolve, internal notes.
  **Files**: up to 5 per message (10 MB each; pictures, PDF, Word .docx, Excel .xlsx,
  .txt/.log/.csv; contents checked, so a renamed program is refused). A file on an internal note
  is staff-only. Pictures preview; Download for all; the person who added a file or an admin can
  remove it. Kept in the database (`ticket_attachments`), so the DB backup includes them.
  **Deadlines**: due urgent 4 h / high 8 h / medium 24 h / low 72 h after the ticket was raised.
  The team can extend (1 hour to 90 days, reason the employee sees); changing the priority
  restarts the deadline from that moment. Reports and the Overdue list use the same deadline.
  **Pages**: the Tickets list shows 25 at a time ("Showing 26–50 of 340", Previous / Next); a
  new filter starts at page 1. The Audit Log is paged the same way, so every entry is reachable.
  **Followers (CC)**: on IT / General tickets, the requester and the team add colleagues, who can
  read the ticket (never staff notes) and get bell updates, but can't write or change it; they
  find it under "Following" (not in their own list). Never on HR tickets.
- **Access requests** (asked for in the chat, decided by an admin on Approvals): everyone sees
  their own on **My requests** (`/app/my-requests`), with the reason if rejected, and can send a
  rejected one again with more detail or a smaller access level (once per rejection, 3 attempts;
  it goes to the same admin and shows the earlier reason). Approvals has "Waiting for me".
- **Talk to HR / Private Cases**: confidential channel; only HR can read cases.
- **Notifications + email**: bell in the app; plain emails for important events (leave and
  access decisions, reset codes). Email is off when `SMTP_HOST` is empty.
- **Accessibility**: one browser-wide setting (text size, high contrast, easy-to-read font, extra
  spacing, stop animations), Light / Dark / Match my device. Dark is black/grey/white only.
  "Stop animations" stops CSS and framer-motion animations alike (`uiStore.ts` sets
  `MotionGlobalConfig.skipAnimations`); animations play by default.
- **Sessions**: one sign-in per browser (localStorage), shared by every tab. Signing in, switching
  account or signing out in one tab reloads the others, so all tabs are always the same person. To
  try two roles side by side, use a second browser or a private window.
- **Reports** (HR + admin, `/app/reports`, `routers/reports.py`): AI-solved vs needed a person,
  AI-solved rate, open/overdue tickets, average rating, AI cost per month, tickets by team /
  status / priority / category; 30/90/180/365-day periods; admin can filter by team, HR always
  see HR data only (enforced in the backend). Download CSV / Excel (formula-injection safe).
  Read-only. Private HR cases are never included.
- **People** (admin, `/app/people`, `routers/users.py`): add a person (temporary password shown
  once, works 7 days, changed at first sign-in; standard leave balances), edit details and role,
  deactivate (signed out at once; open tickets and HR cases back to the team queue) or
  reactivate. Nobody is deleted. An admin can't change their own role or deactivate themselves.
- **Company Policies** (HR, IT support, admin, `/app/kb`, `routers/policies.py`): HR see and
  manage only HR policies, IT support only IT policies, admin both (enforced in the backend: the
  other team's policies can't be listed, opened or searched). Add a policy by typing it or uploading a PDF / Word .docx / .txt / .md file
  (the text is shown for checking before Save); update by adding to it (dated "Update" section)
  or replacing it; remove (hidden, kept). Earlier versions are kept. The assistant uses a change
  on the very next question. Optional "Let everyone know" bell notification. `refresh-kb` never
  overwrites a policy changed here.
- **Admin tools**: Control Room (live agent feed), Reinforcement Lab, Evaluation (70 golden
  questions), Costs, Audit Log.
- **Removed on purpose**: the manager role, the Team page and `/api/team` (2026-11-20), the 3D
  robots and agent desks (the only 3D left is `frontend/src/three/HeroOrbit.tsx` on the landing
  page; the operator rejected the robot scene, don't bring it back).

## Commands
```bash
cd backend
poetry install
poetry run migrate        # applies backend/migrations/*.sql in order (now 0001-0019)
poetry run reset-demo     # restore the small demo data set (do this before a demo)
poetry run refresh-kb     # re-embed only help articles whose text changed
poetry run dev            # backend on APP_PORT (default 8000)
poetry run pytest -q      # 375 tests (see warning below); reports only, no reset:
                          #   poetry run pytest tests/test_reports.py -q --noconftest
poetry run eval           # 70-question golden-set evaluation

cd frontend
npm install
npm run dev               # if the backend isn't on 8000: BACKEND_PORT=<port> npm run dev
npx tsc -b --noEmit && npm run build
```

## Things to know before changing anything
- **`pytest` runs against the real dev database and then runs `reset-demo`** (see
  `backend/tests/conftest.py`). Any chats/tickets you created by hand are wiped by a test run.
  Tests always use mock mode and never send real email.
- **`--noconftest` skips that reset, but also the mock-mode / no-email setup**: run it as
  `SMTP_HOST= LLM_MOCK_MODE=true poetry run pytest --noconftest ...`. Not every file cleans up
  after itself without the reset: `test_password_reset.py` and `test_agents_graph.py` leave test
  chats behind and change demo company accounts / password hashes; `test_ticket_visibility.py`
  leaves one failed sign-in row (`mark.manager@…`) in `login_attempts`; `test_auth_api.py`'s
  simulator test adds ~120 runs with feedback and changes `bandit_state`. The other ticket, people,
  policies, reports, attachment, deadline, paging, paused-chat, CC and resubmit files clean up after themselves.
  `test_leave_request.py::test_asks_type_then_dates_then_reason_and_hr_can_decide` fails in any
  week where "next Monday" overlaps Emma's demo leave (29–30 Nov 2026): a date problem in the
  test, not the app.
- `.env` at the repo root holds secrets and DB settings. The operator fills it in; never read it
  into chat or docs.
- **Sign-in is throttled**: 5 wrong passwords for an account (or 20 from one computer) in 15
  minutes block sign-in for 15 minutes. `poetry run reset-demo` clears all locks. On the company
  server set `APP_ENV=production` + a strong `JWT_SECRET`, and read "Running on the company
  server" in `docs/05_RUNBOOK.md` (proxy setting, HTTPS, hide the demo sign-in buttons).
- **Paused chats are saved in PostgreSQL** (since 2026-11-27, migration 0017, package
  `langgraph-checkpoint-postgres` 2.0.25): a chat waiting for an approval, a yes / no, a reset
  code or a leave detail survives a backend restart. The live stream to an open chat window is
  still in memory, so a restart cuts that window; the run itself carries on (an approval result
  still reaches the employee by bell / email). The temporary password is never saved with it.
- `GET /api/agents/live` polls the database every second (no pub/sub). Fine locally.
- The evaluation runner doesn't resume runs that pause for an approval.

## Lessons that still apply
- **Check the real router before wiring a frontend call.** Grep `@router.<verb>` for the method;
  `/api/approvals/{id}/decide` is POST, not PATCH (a 405 that only showed up when clicking).
- **SSE lines end in `\r\n`** (sse-starlette). `frontend/src/api/sse.ts` normalises this; any new
  stream parser must too.
- **A backend value is only a safe React key if the backend guarantees it's unique.** Two
  different groups can display the same label (e.g. "OTHER" in Costs).
- **Raw-SQL rows can return `uuid.UUID`**, which breaks JSON in the SSE stream. Convert to `str`.
- **Verify UI changes in a real browser by driving the flow** (click, fill, wait for the result),
  not just a static screenshot. playwright-core with `/usr/bin/google-chrome` works here. Re-run
  an axe accessibility check after UI changes.
- **Don't trust a doc's "done" or "not committed" claims**: check `git log`/`git status` and the
  code.
