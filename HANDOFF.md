# HANDOFF.md — what the project is right now

**Last updated: 2026-11-27** (work help for staff in Ask the Assistant, Audit Log rebuilt and recent chats, not yet committed. Audit Log:
plain sentences, sign-ins and ticket actions recorded, filters, live. Recent chats: named chats,
both sides saved, the last 10 kept, Overview rows open them. Everything before that is committed, up to `82e0176`; see
`docs/07_CHANGELOG.md`).

This file is the **current-state snapshot**: what exists today, who can do what, how to run it.
It is rewritten, not appended to, whenever something it describes changes.
- History of every change (what and why, newest first): `docs/07_CHANGELOG.md`.
- What's being worked on and what's next: `PROGRESS.md` (top "RESUME HERE" block).
- Why things were built the way they were: `docs/06_DECISIONS.md`.

If this file and the code disagree, the code wins: fix this file.

## What the project is
**Ampera HelpDesk**: an IT/HR helpdesk run by a team of cooperating AI agents, built as a live
demo for a non-technical HR audience. Employees ask questions in a chat; agents answer from the
company's help articles, carry out tasks (leave, payslips, access requests, an IT ticket for a forgotten password), and
raise tickets for people when the AI can't solve something.
- **Backend**: FastAPI (Python) + LangGraph agents + PostgreSQL with pgvector (search by meaning
  over the help articles). AI models: Groq and Gemini, each falling back to the other.
- **Frontend**: Vite + React + TypeScript, plain CSS, Ampera colours (navy + magenta, Montserrat).
- **`LLM_MOCK_MODE=true`** (or no API keys set) makes every agent use fixed, repeatable answers
  with no AI calls, so the demo can never fail because of an API or the internet.

## Roles (enforced in the backend, not only hidden in the UI)
The old ticket-working manager role was replaced by IT support on 2026-11-19 (migration 0007).
A new, narrower **manager** role came on 2026-11-28 (migration 0023): a manager decides access
requests from the people who report to them (`users.manager_id`, set on the People page as
"Reports to"); with no manager, an admin decides. Leave stays with HR.

| Role | Sidebar pages | What they do |
|------|---------------|--------------|
| employee | Overview, Ask the Assistant, Tickets, My requests, Talk to HR | Ask questions, request leave / access / payslips / password help, raise tickets themselves ("Raise a ticket", no AI) or through the assistant, follow their tickets, raise private HR cases |
| manager | Overview, Ask the Assistant, Tickets, My requests, Talk to HR, Approvals | Everything an employee does for themselves, plus: approve / reject access requests from their own team (Approvals), and see on the Overview who in the team is away (approved leave: type and dates only, never reasons, balances, payslips, HR records, tickets or reports) |
| it_support | Overview, Ask the Assistant, Tickets, My requests, Company Policies, Talk to HR | Work IT / General tickets the AI couldn't solve (take, reply, ask an admin, resolve); reset company account passwords; add / update / remove IT policies; also use the assistant for their own needs |
| hr | Overview, Ask the Assistant, Tickets, My requests, HR Dashboard, Private Cases, Company Policies, Reports | Approve/decline leave, work HR tickets, handle confidential cases (HR only, not even admin), add / update / remove HR policies, HR-only reports + CSV/Excel |
| admin | Overview, Ask the Assistant, Tickets, My requests, People, Approvals, Company Policies, Reports, Control Room, Reinforcement Lab, Evaluation, Costs, Audit Log | Add / edit / deactivate people (role, "Reports to"), decide any access request (also one waiting on a manager), answer IT/HR questions on tickets, manage IT and HR policies, watch agents live, run evaluations, reports for every team, see costs and the audit log |

**Notifications**: the bell (checked every 20 s), email (important only by default), and, if the
person turns it on for their computer ("Pop-ups on this computer", in the bell or on My profile),
desktop pop-ups while HelpDesk is open but they're in another tab or app (title only). The tab
title shows the unread count.

**Raising a ticket**: two ways. The assistant raises one when it can't solve something, or anyone
raises one themselves with **Raise a ticket** on the Tickets page (no AI: team, topic, subject,
description, priority, files; `POST /api/tickets`). Staff can raise one for an employee who
phoned or came to the desk. Both go through `insert_ticket` (`agents/ticketing.py`), so routing,
deadline, follow-up and audit are the same. Employees can't pick urgent.

**Ticket follow-up** (`app/sla_watch.py`, every 5 minutes): halfway to a ticket's deadline, if
nobody has touched it, the person working it is reminded. Once it is overdue they are reminded
again and again (1 h urgent, 2 h high, 4 h medium, 12 h low) until a staff member acts, extends the
deadline or solves it. After 3 ignored reminders every admin is told (and the employee hears it
was flagged). These reminders also pop up inside HelpDesk (`FollowUpToast`). Each one is a line on
the ticket's history. `SLA_WATCH_ENABLED=false` turns it off.

**My requests** (every role) tracks everything the person asked for in one list: tickets, access
requests and leave, each with a step bar (e.g. Asked → With Maya → Granted), its status, and a
dated timeline on "Details" (`GET /api/track`). Private HR cases stay on Talk to HR.

Every role also has **My profile** (`/app/profile`), opened by clicking your name at the bottom of
the sidebar: your details (read-only; admins change them on People), Change password, and the
email-notification setting.

Source of truth: `frontend/src/layouts/navItems.ts` (sidebar) and `backend/app/deps.py` +
each router's `require_roles(...)` (real enforcement).

## Demo accounts (password `Demo@1234` for all)
| Person | Email | Role |
|--------|-------|------|
| Emma Employee (main demo employee) | `emma.employee@acme.test` | employee |
| Priya Sharma | `priya.sharma@acme.test` | employee |
| Aiden Ramirez | `aiden.ramirez@acme.test` | employee |
| Maya Manager (manages Emma, Priya and Aiden) | `maya.manager@acme.test` | manager |
| Ivan IT | `ivan.it@acme.test` | it_support |
| Hannah HR | `hannah.hr@acme.test` | hr |
| Alex Admin | `alex.admin@acme.test` | admin |

Demo data is small and hand-written (`backend/app/seed/generators/demo_data.py`): ~27 chats,
11 tickets, 4 leave requests, 4 access requests, 1 private HR case. Restore it with
`poetry run reset-demo` before every demo.

## The agents (`backend/app/agents/`)
| Agent | Name shown | Job |
|-------|-----------|-----|
| `guard.py` | Privacy Agent | Blocks requests for other people's private data (rules, no AI) |
| `supervisor.py` | Front Desk Agent | Decides where a message goes (IT, HR, task, or other) |
| `it_support.py` | IT Support Agent | Answers IT questions from the help articles, with sources |
| `hr_policy.py` | HR Support Agent | Answers HR questions from the help articles, with sources |
| `action.py` (+ `leave_request.py`, `password_help.py`, `payslip.py`) | Task Action Agent | Carries out tasks: step-by-step leave requests, an IT ticket for a forgotten password, showing your payslip, access requests |
| `ticketing.py` | Ticket Agent | Creates a ticket when the answer didn't help and the person says yes |
| `feedback.py` | Feedback Agent | Records ratings and updates the strategy learner (bandit) |

Helpers: `clarify.py` (asks a clarifying question with one-click options when a question is too
vague), `spelling.py` (fixes typos like "pasword" before routing), `llm.py` (all AI calls, retries,
provider fallback, mock mode). The flow chart wiring them together is `graph.py`.

**Chat flow**: The Privacy Agent → the Front Desk Agent → specialist → "Did this solve your problem?" → if No, offer a ticket →
if Yes, the Ticket Agent creates it → the Feedback Agent. Leave, password and payslip requests are recognised by word
checks (not AI guesses) and go straight to the Task Action Agent. Nothing is sent or changed without a "yes".

## Main features (details and dates in `docs/07_CHANGELOG.md`)
- **Work help for staff, inside Ask the Assistant** (IT support, HR, admin; no separate page;
  `agents/staff_assistant.py`, `POST /api/staff-assistant/ask`): the same chat decides by itself.
  A ticket number ("help me with TCK-1008"), a chat opened from a ticket ("Ask the Assistant how
  to solve this ticket" on the ticket), someone else's problem ("an employee says…", "she keeps
  getting…") or a follow-up to a work answer gets second-level help; anything about themselves
  ("my VPN…", "my leave") goes to the normal assistant exactly as for employees. Work answers come
  from the IT Support Agent / the HR Support Agent and use ONLY the company guides (read in full), past tickets solved
  for the same problem, the ticket (what was already tried) and the person's records that role
  can see (IT: accounts, resets, access; HR: leave, payslips; never HR cases). Never the internet
  or the model's own knowledge: nothing relevant means the model isn't asked; every AI step needs
  an exact quote checked word for word by the server, or it's dropped. Saved in the chat like any
  answer; the audit log records the use, not the question. Employees never reach it.
  **Recent chats for staff**: the IT, HR and admin Overviews end with "Your recent chats" (newest
  6 of the 10 kept, "Ticket help" tag); a chat about a ticket reopens with the ticket attached.
- **Understanding messy wording (every role)**: typos and chat short forms are fixed before
  anything reads the message (only non-English words, only towards company words:
  `agents/spelling.py`). A message the router can't place is predicted by meaning
  (`agents/understand.py`): answered (≥ 0.40), "Did you mean…?" with guide titles (0.30–0.40), or,
  only below that, the polite "outside Ampera's IT or HR help" reply, in mock and real-AI mode alike
  (the assistant never answers general-knowledge questions).
- **Everyday conversation (every role)**: greetings (with typos), thanks, ok, compliments, sorry,
  laughter, "are you there?", "I need help", feelings and "who made you" get warm, personal replies
  (`general_chat.small_talk_kind`); a greeting with an outside question is greeted back, then
  politely declined. No outside facts are ever given.
- **Ask the Assistant**: live agent activity panel driven by real backend events (SSE), answers
  in Markdown with only the sources actually used, voice input and read-aloud, welcome screen and
  side panel that differ by role, clarifying questions for vague messages, typo forgiveness.
  **Chats**: named after the first question; both sides saved;
  each person keeps their **10 most recent** (starting an 11th removes the oldest, by last
  activity; AI run records, costs, reports and tickets stay; a chat still waiting on something is
  kept). The employee Overview's "Recent activity" opens a chat (`/app/assistant?c=<id>`) or a
  ticket; "New chat" starts fresh. Nobody can write into another person's chat.
- **Leave**: The Task Action Agent asks only for what's missing (type, dates, reason), shows a summary, sends to
  HR on "yes"; HR approves on the HR Dashboard; the employee gets a notification/email.
- **Password help** (2026-11-27, migration 0022):
  - **In the chat**: "I forgot my Outlook / Teams / VPN / GitHub / payroll password" raises a
    high-priority IT ticket (the Task Action Agent asks which password if it isn't said). IT resets it in that
    system's own tools; nothing is reset in the chat.
  - **HelpDesk password**: **Forgot password?** on the sign-in page (`/forgot-password`) emails a
    6-digit code to the **work** email (10 min, once), and the new password is set there.
    - "Can't open your email? Ask IT support" raises a ticket; after confirming who it is, IT uses
      **Issue temporary password** on it (15 min, forced change at sign-in, `/change-password`).
    - Replies never reveal whether an account exists, with limits per email / computer.
  - No personal emails, and no Password Resets page (both removed).
- **Payslips**: "show my payslip for October" shows gross, deductions and net pay (own only).
- **Tickets**: role-scoped lists, take / reply / ask an admin / resolve, internal notes.
  **Raise a ticket** (2026-11-30): a form to raise an IT / HR ticket without the AI; staff can
  raise one for an employee (their own team's area; admins any). **Follow-up** (2026-11-30):
  halfway and repeated overdue reminders with pop-ups, escalation to admins after 3 ignored ones.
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
  access decisions, sign-in reset codes). Email is off when `SMTP_HOST` is empty.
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
- **Audit Log** (admin, `/app/audit-log`): who did what, and when, as plain sentences
  (`backend/app/audit_text.py`). Records sign-ins, failed sign-ins (with the reason) and
  sign-outs with the IP address; every ticket action (never what people wrote); leave, payslip
  views, access requests and decisions, password resets, people and policy changes. Not private HR cases.
  Search by name / ticket, Area, Period (default last 7 days), Details per entry (Who · What
  with before → after · When · Where · Why), live every
  15 s on page 1 ("New" rows). Each entry keeps who did it as they were then (a DB trigger fills
  in name, role, area and what it affected), so renaming or removing someone never changes it.
- **Removed on purpose**: the manager role, the Team page and `/api/team` (2026-11-20), the 3D
  robots and agent desks (the only 3D left is `frontend/src/three/HeroOrbit.tsx` on the landing
  page; the operator rejected the robot scene, don't bring it back).

## Commands
From the top folder, `make` lists short commands (`Makefile`): `setup`, `dev` (both servers;
Ctrl+C stops both, refuses if a port is busy), `backend`, `frontend`, `db-backup`, `migrate`
(backs up first), `reset-demo` and `test` (both ask first; `YES=1` skips), `check`, `eval`,
`backup`. Other ports: `make dev API_PORT=8010 WEB_PORT=5180`. The plain commands below still work.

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
  after itself without the reset: `test_agents_graph.py` leaves test chats behind (its password
  test cleans up; `test_password_help.py` uses throwaway people); the older ticket tests
  (`test_ticket_attachments/deadlines/cc`, `test_paging`) leave audit-log rows for their test
  tickets (ticket actions are audited since 0021); `test_ticket_visibility.py`
  leaves one failed sign-in row (`mark.manager@…`) in `login_attempts`; `test_auth_api.py`'s
  simulator test adds ~120 runs with feedback and changes `bandit_state`. The other ticket, people,
  policies, reports, attachment, deadline, paging, paused-chat, CC, resubmit and recent-chats files clean up after themselves.
  (`test_recent_chats.py` uses a throwaway user, so it never trims the demo accounts' chats.)
- **Audit entries**: write them with `mock_apis.log_action` (own transaction) or `record_audit`
  (inside the caller's transaction, like ticket history). Don't fill `actor_name` / `category` /
  `target_label` yourself: migration 0021's trigger does. A new action needs a sentence in
  `app/audit_text.py` (unknown ones still show, as "Action name: target"), and an area in the SQL
  function `audit_category` if it isn't covered by a prefix. Never put what someone wrote in
  `detail`. `reset-demo` empties the audit log (it's an activity table). With `--noconftest`,
  every test that signs in leaves `signed_in` entries with `ip = 'testclient'`: remove them with
  `DELETE FROM audit_log WHERE ip = 'testclient'`.
- **Every role is kept to its own sidebar pages** (`RequireAuth.tsx`, since 2026-11-27; it was IT
  support only): a typed address for another role's page goes back to the Overview.
- **Tests and demo chats**: with `--noconftest` (no demo reset), any test or browser check that
  starts a chat AS A DEMO PERSON (e.g. `test_leave_request.py` as Emma) applies the 10-chat rule
  and removes their oldest demo chat. Use throwaway users, or run the full suite (it resets the
  demo afterwards).
- **Starting a chat trims that person's chats to 10** (`routers/conversations.py`,
  `KEEP_CHATS`). Removing a chat only removes it and its messages: `agent_runs.conversation_id`
  is `ON DELETE SET NULL` (migration 0020). Never change that back to CASCADE: Costs, Reports,
  Analytics, tickets, approvals and feedback all hang off the runs.
- **`uvicorn --reload` can get stuck after a backend file changes while a chat stream is open**
  (it waits for the stream to close and new requests queue). Press Ctrl+C in the backend terminal
  and start it again.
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
