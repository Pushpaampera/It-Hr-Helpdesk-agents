# CONVERSATIONS.md

A running log of chats with Claude on this project, so a new chat can pick up where the last
one left off. Newest entry at the top.

This is separate from `PROGRESS.md` (where the code/work stands) and `docs/07_CHANGELOG.md`
(every code change). This file records **what we talked about, what was decided, and what's
pending from the conversation**.

Each entry: date · what was asked · what was done · decisions · open questions.

---

## 2026-11-30 (latest): Docs brought up to date for the form and ticket follow-up
- **Asked**: "update in docs what we have added or modified, and the features".
- **Found**: the operator had already committed the work as `02306e6 Manually raising ticket`.
  The changelog, decisions, backend, database, PROGRESS and HANDOFF docs were already in it.
- **Done** (docs only, no code):
  - `docs/00_PROJECT_OVERVIEW.md`: what each role can now do
  - `docs/01_ARCHITECTURE.md`: new "Tickets outside the agent graph" section (three ways a
    ticket is raised, one shared `insert_ticket`; the follow-up background task)
  - `docs/04_FRONTEND.md`: the Tickets route row, `RaiseTicketPanel`, `FollowUpToast`
  - `docs/05_RUNBOOK.md`: `SLA_WATCH_ENABLED`, `SLA_WATCH_INTERVAL_MINUTES`
  - `docs/08_TESTING_AND_EVAL.md`: rows for `test_raise_ticket.py` (21) and `test_sla_watch.py`
    (19); last full result 540 passed
  - `docs/09_DEMO_SCRIPT.md`: a "No AI needed" step and two audience questions
  - HANDOFF roles table and Main features; PROGRESS entries marked committed
  - the form's test count corrected from 24 to 21 (changelog and this log)
- **Open**: operator to commit these doc changes.

## 2026-11-30: Questions answered: data security, guardrails, managers (no code)
- **Data security** (honest answer): mock mode is on, so nothing goes to an AI provider now;
  embeddings run locally; notification emails go out through Gmail SMTP. The GitHub repo is
  public, but it holds no secrets, `.env`, backups or real emails. The backend listens on
  `0.0.0.0:8000` (reachable on the local network), while the frontend and Postgres listen on
  localhost only. The one-click demo sign-ins and the shared demo password are a risk on a
  network.
- **Guardrails**: the Privacy Agent (sensitive topics, bulk requests, prompt injection, other
  people's names), answers grounded in guides, confirm-before-action, human approvals,
  server-side role checks, and the audit log. Limits were stated honestly.
- **Tickets vs My requests**: Tickets is where a problem gets worked on with IT or HR. My
  requests tracks everything you asked for (tickets, access, leave) with steps.
- **Several managers**: one Manager role, but each employee's "Reports to" (`users.manager_id`,
  set by an admin in People → Edit) decides whose approvals they go to. Every manager sees the
  same screens but only their own team, and can decide only requests addressed to them (admins
  can decide any). Each person has one manager; there is no approval chain and the employee
  can't pick the approver.
- **Open (offered, not confirmed)**:
  - make the backend listen on 127.0.0.1 only
  - hide the demo sign-in buttons outside development
  - the operator to make the GitHub repo private
  - a "Send to" choice for picking the approver, only if wanted
- **Then asked**: keep the main docs current, not just this log. **Done** (docs only):
  - `docs/00_PROJECT_OVERVIEW.md`: what every role has (My profile, My requests tracker, desktop
    pop-ups, back arrow) and how several managers work
  - `docs/04_FRONTEND.md`: route table rows for Profile, My requests, Approvals (manager),
    Control Room and Audit Log
  - `docs/05_RUNBOOK.md`: the `make` commands, the manager account, 540 tests, migrations to 0024
  - `docs/08_TESTING_AND_EVAL.md`: all 29 test files (7 were missing)
  - `docs/09_DEMO_SCRIPT.md`: `make reset-demo`, the tracker and profile, the new Control Room
    and Audit Log
  - A parallel chat updated the same docs for "Raise a ticket" and ticket follow-up at the same
    time. Both sets of edits were checked: they fit together with nothing repeated.

## 2026-11-30: "Raise a ticket" form after the CEO presentation
- **Asked**: the presentation was given. Feedback: without the AI assistant you can't raise a
  ticket to HR / IT. Is a direct way possible? Then: "yes build it".
- **Also answered** (no code): how a ticket solved offline is marked resolved, and what the
  Audit Log records (who, what, when, area, target, details, IP for sign-ins; never message text).
- **Done**: a "Raise a ticket" form on the Tickets page (team, topic, subject, description,
  priority, files). Staff can raise one for an employee who phoned or walked up. It uses the same
  code as the AI, so routing, deadline, reminders, escalation and audit are identical. Employees
  can't choose urgent. Details: `docs/07_CHANGELOG.md`, `docs/06_DECISIONS.md`.
- **Checked**: 21 new tests; full suite 540 passed (backup first: `backups/db-20261130-163222.dump`;
  the suite reset the demo data at the end, as always). tsc and Vite build clean. One live raise on
  the running server, then removed (with its 2 audit rows). Not checked in a browser.
- **Committed** by the operator in `02306e6`. Open: try it in the browser.

## 2026-11-30: Automatic follow-up for stuck tickets
- **Asked**: does anything push a ticket nobody touches, like Request Hub? No: overdue was only
  shown (Tickets filter, Reports), and Request Hub doesn't push either. Operator: plan it
  carefully, then: "after overdue, notify them repeatedly with a pop-up until they follow up,
  extend or solve it; escalate when it's really needed; rest on your recommendations".
- **Done**: built as planned. Halfway reminder, then repeated overdue reminders (1 / 2 / 4 / 12 h
  by priority) until a staff member acts. Admins are told after 3 ignored reminders, and the
  employee hears it's flagged. Reminders also pop up inside HelpDesk. No auto-reassign. Every hour
  counts. Tickets already overdue stay quiet. Details: `docs/07_CHANGELOG.md`, `docs/06_DECISIONS.md`.
- **Checked**: 19 new tests, 198 with the related tests, tsc clean. Not checked in a browser.
  Migration 0024 applied after a backup (`backups/db-20261130-131018.dump`).
- **Note**: running pytest directly reset the demo data at the end (the suite always does; `make
  test` asks first, a direct run doesn't). It was taken after the backup.
- **Open**: operator to try it and commit. Also on 2026-11-30: deck slides 2, 3, 9 and 12 were
  redesigned on request (same artifact).

## 2026-11-30: Feedback "manual, no-AI ticket passing" and comparison with Request Hub
- **Asked**: how to answer feedback that IT teams want queries passed around manually with no AI,
  for cost reasons (like ServiceNow, Monday, Asana, where AI is an add-on). Then: is it costly,
  and is Helpdesk better than Request Hub?
- **Answered** (no code changed):
  - Cost: the only paid part is the LLM calls (Groq / Gemini) that write the answers. Search
    (local embeddings, pgvector) and the rest of the stack are free. There are no per-agent
    licences like Zoho / Jira have.
  - Claude first compared Helpdesk with Request Hub from memory and said Request Hub was ahead on
    forms, approvals and groups. The operator corrected this. After reading this log, nearly all
    of Request Hub is in Helpdesk. Service catalog / forms, group queues and approvals step 2 were
    left out on purpose. Helpdesk does Request Hub's workflow plus AI self-service.
  - The one gap the feedback exposes: tickets can only be raised through the AI chat, a choice
    made on 2026-11-27. If the AI is down, nobody can raise a ticket.
- **Open**: whether to add a simple manual "Raise a ticket" form as a fallback (operator decides).

e menu (it's private).

## 2026-11-30: PM docs, demo guide, and a Jira access bug
- **Docs for the PM** (Claude Docs):
  - "Feature Mapping & Comparison", 2 pages with a TL;DR; the policy updates row was added on
    request
  - "PM Demo Walkthrough": 5 acts, 21 steps, setup, Q&A and recoveries
- **Docker?** Not now: CLAUDE.md says local only. Revisit when hosting is decided.
- **Bug** (operator testing): "I need write access to Jira for my project" was answered from IT
  guides instead of going to the manager. Fixed so access requests are recognised with a level
  in between; tests added; checked end to end in the app. The demo guide's step 5 uses
  "I need access to Jira" (both work now).
- **Explained, not changed**: "what is my payroll of nov month" is answered as a question
  ("payroll" isn't a payslip request; only Aug–Oct payslips exist in the demo).



## 2026-11-29: Audit Log redesigned
- **Asked**: the operator didn't like the Audit Log's presentation and shared the recruitment
  tool's audit screen as the model (summary cards, filters, event table, details panel with
  Before/After). Leave out who signs in / out.
- **Done**:
  - the page rebuilt in that layout, in HelpDesk style
  - routine sign-ins, sign-outs and failed sign-ins are recorded but not shown anywhere on the
    page, the counts or the admin Overview
  - Export CSV and filters by who, event type and custom dates added
  - 3 new tests; existing tests updated, none removed; Chrome checks clean
- **Note**: old test entries ("ZZ …") are still in the log until `make reset-demo`.

## 2026-11-29: Control Room live feed was empty
- **Asked** (screenshot): why the Live feed shows nothing.
- **Cause**: it only showed steps happening after the page opened; nobody was chatting then.
- **First fix**: open with the latest 20 steps. The operator found the step-by-step list clumsy
  (7 lines per question, repeating Recent conversations) and asked for another approach.
- **Chosen and done**: one row per question in a single "Live activity" panel, showing who asked,
  the question, the agents as icons (the working one ringed), the outcome and Replay. It updates
  live. A chat cut off mid-answer now shows "Stopped" instead of "running" forever. The 7 agent
  tiles fit in one row. Checked in Chrome.

## 2026-11-28: Makefile
- **Asked**: a Makefile? Agreed, kept local only. Build it clear and careful, and explain at the end how to use it.
- **Done**:
  - `Makefile` with `help`, `setup`, `dev`, `backend`, `frontend`, `db-backup`, `migrate`,
    `reset-demo`, `check`, `test`, `eval` and `backup`
  - `migrate` backs up first; `reset-demo` / `test` ask first
  - `dev` refuses busy ports and Ctrl+C stops both servers cleanly
- **Checked**: every command, including a real Ctrl+C and a crash. README and HANDOFF have a short note.

## 2026-11-28: Notifications as pop-ups
- **Asked**: do notifications pop up like WhatsApp / Messenger, or only inside the tool? Only inside
  (the bell) and by email. Options: A desktop pop-ups (now), B push with the tab closed (needs
  hosting), C Teams (needs IT); WhatsApp not recommended.
- **Decided**: build A, carefully, without breaking anything.
- **Done**:
  - a "Pop-ups on this computer" switch (in the bell and on My profile); pop-ups show the title
    only and appear when you're in another tab or app
  - no duplicates across tabs; one summary pop-up for many at once
  - the tab title shows the unread count
  - frontend only; checked in Chrome with a throwaway user
- **Later**: B or C once it's hosted.

## 2026-11-28: Track my requests (also: "Decided" step renamed to Granted / Not granted, Approved / Declined)
- **Asked**: add a "track my requests" page.
- **Decided** (operator): no new page. Put it in the same page, simple and professional, in a
  small space, so My requests became the tracker. It covers tickets, access and leave (private HR
  cases stay on Talk to HR), with status steps and a timeline.
- **Done**: My requests shows every request with a step bar, a status, and Details (a dated
  timeline, a link to the ticket, and "send again" for a rejected access request). Filters: In
  progress / Finished / All. 4 new tests; Chrome checks clean.

## 2026-11-28: My profile made cleaner
- **Asked**: the profile page clean, professional and simple, on a single screen with icons.
- **Done**: a header card, icon tiles for the details, and two compact cards: Password (the form
  opens only when needed) and Email notifications (a three-way switch). It fits on one laptop
  screen. Checked for all 5 roles on desktop and phone, light and dark; axe clean.

## 2026-11-28: Back arrow sent everyone to the Overview
- **Problem (operator, daily)**: chatting, going to another page and coming back landed on the
  Overview; Back should go where you were.
- **Cause**: the back arrow was fixed to the Overview, and the Assistant forgot the open chat.
- **Fixed**: Back returns to the previous page (Overview only when there's none); the open chat
  comes back (back arrow or sidebar) until "New chat". Checked in Chrome with a throwaway user.
- **Servers**: the operator asked to stop the localhost servers Claude started; done. Claude ran its
  backend again only for this check and stopped it. The operator's own (VS Code) frontend 5174 and
  backend 8000 were left running.

## 2026-11-28: My profile (like Request Hub's)
- **Asked**: does the HelpDesk track requests like Request Hub? Mostly yes (ticket timeline and
  deadlines, My requests, bell, Audit Log). Missing: Request Hub's longer stage chain, approver
  options, and one page for every kind of request. A "Track my requests" page was offered as the
  next step.
- **Asked**: a profile with each person's details for every role, like Request Hub.
- **Decided** (operator chose all three recommendations): details **view only** (admins change them
  on People); the page also has **Change password** and **email notifications**; it opens by
  **clicking your name** in the sidebar (no new menu item).
- **Done**: My profile for all 5 roles, showing:
  - name, email, role (in plain words), department, job title, who you report to and who approves
    your access requests, member since, previous sign-in
  - managers also see how many people report to them
- **Checked**: 6 new tests; Chrome checks for every role, axe clean.
- **Open**: commit; the full test suite.

## 2026-11-28: Manager role built
- **Asked**: "build it carefully, and dashboard / overview for manager make it clear and
  professional".
- **Done**, as planned below:
  - access requests go to the person's manager (else an admin)
  - Maya Manager leads Emma, Priya and Aiden
  - the manager Overview shows four tiles, waiting requests with Review, recent decisions, who's
    away (Today / Next 7 days / Later, no reasons), the team (In today / Away until) and recent chats
  - Approvals shows the manager's own team only
  - the People page has "Reports to"
  - waiting requests move when the reporting line changes
- **Checked**:
  - 19 new tests; 4 older tests updated to the new rule (none removed); 124 pass
  - Chrome: manager, admin and employee pages on desktop and phone, light and dark, axe clean
  - migration 0023 applied after a backup
- **Open**:
  - 44 audit entries left by two half-cleaned test runs; deleting audit rows was refused by the
    safety check, so the operator decides
  - the operator runs the full test suite (it resets the demo data) and commits

## 2026-11-28: Manager role (planned)
- **Asked**: does Request Hub have a manager role? No: its roles are employee, approver (any
  approver can be picked on any request), department admin and super admin. The operator then
  asked to add a **manager** role to Helpdesk instead.
- **Background**: Helpdesk had a manager role until 2026-11-19 (migration 0007). It was repurposed
  into IT support because managers were doing ticket work, not rejected. Today `users.manager_id`
  exists but is empty for everyone, and access requests go to the least busy admin
  (`directory.pick_access_approver`).
- **Agreed plan** (operator chose all four recommendations):
  - **Access requests**: go to the requester's **manager**, who decides alone; no manager → an admin
    as today; admins can still step in.
  - **Leave**: HR only, as today. The manager just sees who in the team is away.
  - **Team view**: who's on leave (names, dates, type). No reasons, balances, payslips, HR
    records, tickets or reports.
  - **Manager screens**: Overview ("Waiting for my approval", "My team on leave", "Your recent
    chats"), Approvals (own team only), plus Ask the Assistant / Tickets / My requests / Talk to HR
    for themselves.
  - **People page**: admins set role Manager and "Reports to".
  - **Demo**: new account Maya Manager (`maya.manager@acme.test`) leading Emma, Priya and Aiden.
  - **Also**: one migration (backup first), server-side rules, the Privacy Agent unchanged for
    managers, audit / notifications / assistant welcome text, tests with throwaway users, browser
    checks for 5 roles, and all docs including CLAUDE.md ("no manager role" line).
- **Open**: none (built the same day, see above).

## 2026-11-28: CEO presentation
- **Asked**: a professional, easy-to-understand presentation of every feature for the CEO: brief,
  covering what, how and why.
- **Done**: a 14-slide deck in Ampera's colours, kept as a private Claude artifact (not in the
  repo), with speaker notes on every slide. It covers the problem, how it works, the 7 AI agents,
  employees (assistant, tasks, tickets), IT / HR (work help, their tools), leadership (reports,
  Control Room, costs, quality checks), trust and audit, accessibility, and where it stands with
  next steps (hosting, Microsoft 365 email, full test then a pilot). Only facts from the project,
  no invented statistics.

## 2026-11-28: Clean-up
- **Asked**: delete unnecessary code, files and waste, very carefully, without changing anything.
- **Done**: unused imports, functions, constants and types removed (backend + frontend), 7 unused npm
  packages (old fonts, 3D leftovers, gsap) and a broken `lint` script; the frontend doc stopped describing deleted files. Kept: backups, history
  docs, all backend packages (needed indirectly), the operator's `.claude` setting. Verified: 304
  tests passed, production build OK, data identical to before.
- **Operator**: "don't delete any test cases and files". The two deleted files were restored at
  first, then the operator clarified that empty files may go, so only the empty, unused
  `backend/app/schemas/__init__.py` was deleted again. The debug image stays. No test was ever touched.
- **Why 21 files**: removing code counts as a change to each file. It's 15 code files (only
  deletions), `package.json` / lock file, and 4 doc notes the project rules ask for.

## 2026-11-28: Does it work on every screen?
- **Asked**: does the project open properly on every device (mobile, laptop, desktop, tablet)?
- **Found**: no sideways scrolling at any of 7 sizes, and the menu always reachable. But on phones,
  Approve / Reject on Approvals (admin) and the HR Dashboard, and Run evaluation, were cut off.
  4 more cut-offs were only cosmetic. Separately, other devices can't open the app yet (it only runs
  on this computer).
- **Operator**: "fix only what is necessary". Done: those 3 button rows now wrap on small screens.
  The 4 cosmetic ones were left. Verified with the full sweep again.
- **Also**: the backend had been stuck (an evaluation run started by someone at 20:11, then a stuck
  reload). When the operator said "continue" both servers were off, so Claude started them.

## 2026-11-27 (night, last): Landing card, HR / IT welcome, agent names
- **Done** (operator's requests):
  - Removed the landing page's "Ready to try it?" card.
  - Removed the sample questions from HR's and IT support's Ask the Assistant welcome.
  - Put Emma's password back to Demo@1234 (it changed when the operator tried Forgot password?).
  - Deleted the test audit-log rows (OK given).
  - **Renamed the AI agents** to plain job names: Privacy Agent, Front Desk Agent, IT Support
    Agent, HR Support Agent, Task Action Agent, Ticket Agent (not in the operator's list; same
    pattern), Feedback Agent. This covers code, the AI prompts, the landing page and stored
    captions (backup first).
- **Open**:
  - The company guides still say "request it through Atlas" (11 passages). Should they say "through
    the assistant"?
  - The backend (`uvicorn --reload`) got stuck reloading after the edits and needs a restart
    (Ctrl+C, start again).
  - The employee welcome still has sample questions (kept).

## 2026-11-27 (night, later): Password help simplified
- **Asked**:
  - If someone forgets a password (company email, Teams, Outlook, Git…), what really happens?
  - The operator decided: different passwords exist for everything, so the assistant **raises a
    ticket to IT support**. No personal emails.
  - Forgot the **HelpDesk** password → a **Forgot password?** button on the sign-in page with a
    code. If they can't open the inbox → a ticket.
  - **Remove the Password Resets page and delete its code**, for every role.
- **Done**:
  - **Chat**: "forgot my X password" raises a high-priority IT ticket, asking which password first
    if it isn't named.
  - **Sign-in page**: Forgot password? sends a code to the work email, and the new password is set
    on the same page. "Ask IT support" raises a ticket, and IT issues a temporary HelpDesk password
    from it.
  - **Removed**: the Password Resets page, the chat code reset, the mock company accounts and
    personal email.
  - **Migration 0022**, applied after a backup.
  - **Checked**: 51 new tests, 182 passed in the related files, and 25 of 25 Chrome checks
    (axe clean).
- **Worked alongside** another Claude session (helpdesk-agent-6b, everyday conversation) on the
  same repo; the two sessions agreed who edits which files.
- **Open**:
  - The operator will try it and commit.
  - The test audit-log rows from 19:34–19:35 were deleted with the operator's OK (217 left by
    then; the other session's tests had already removed some).
  - For real use, emails (codes) need the Microsoft 365 mailbox (still pending).

## 2026-11-27 (night): The bot talks like a person
- **Asked**: the bot should still greet and chat naturally like a good assistant. The only rule is
  no answers from outside the company.
- **Done**: warm, personal replies for everyday conversation (helo / gud morning, ok, thanks, great
  job, lol, sorry, "are you there?", "I need help", "I had a bad day", "who made you", yes / no).
  "Hi, what's the capital of France?" gets "Hi Zara! That's outside what I can answer here…" (no
  outside facts). "I feel like giving up" now gets the urgent private-HR reply; "giving up on this
  printer" doesn't. 102 tests passed.
- **Also**: another Claude session (helpdesk-agent-69) is rebuilding password help in parallel
  (migration 0022, files of its own). Agreed by message: each leaves the other's files alone. My
  staff / audit tests were adjusted for 0022. The app servers were stopped during my last check, so
  the browser check was skipped.
- **Cleaned up**: test leftovers (Emma's test runs, an approval, notices). Emma's 2 demo chats
  pushed out by a test were restored again.

## 2026-11-27 (evening, later): The bot understands messy wording
- **Asked**: people misspell and phrase things their own way. The bot should understand or predict
  and answer, not say "I can't answer" for everything. Only outside-the-company questions may be
  declined. For everyone's bot, employees included.
- **Done**:
  - Stronger spelling: only non-English words get fixed, only towards company words, plus chat
    short forms.
  - When the router can't place a message, the bot predicts by meaning. It answers ("my acount is
    lockd", "mail box full", "second screen not showing dock"), offers "Did you mean…?" choices,
    or, only for truly unrelated things ("capital of France"), gives a polite reply saying what it
    can help with.
  - "My tickets" gets a helpful reply.
  - Staff work questions get the same spelling help.
  - 25 new tests passed, and the browser checks passed.
- **Incident**: an old test and my browser check started chats as demo people, and the 10-chat
  rule removed one oldest chat each for Emma and Priya. Both were restored from the backup. Browser
  checks now use a throwaway user.
- **Decided**: yes, decline non-company questions with a real AI model too. Done: no model call,
  same polite reply in both modes. Tested.

## 2026-11-27 (evening): Staff Assistant
- **Asked**: a more advanced assistant for IT / HR / admin, to help them solve what the employee
  assistant couldn't, including doubts about a ticket. Not work lists or deadlines. Conditions:
  don't change the employee assistant; no outside information (no ChatGPT / Google knowledge);
  write the prompt carefully; build very carefully.
- **Done**: a Staff Assistant inside every ticket (for the team working it) and on its own page.
  It answers only from company guides (read in full), past tickets solved for the same problem,
  the ticket (what was tried) and the person's records. Every AI step needs an exact quote that
  the server checks, or it's dropped. When nothing relevant exists, the model isn't called. 9
  tests passed, 16 of 16 Chrome checks passed. Tried with the real model too: invented steps were
  caught and removed, and an "ignore your rules" ticket was ignored.
- **Note**: the app runs in mock mode, so answers are built from the data directly. The real
  model works when mock mode is off.
- **Follow-up**: the operator didn't want a separate page: "add it directly to the bot". They
  chose **automatic**. Now staff just use Ask the Assistant: a ticket number, an employee's
  problem or a follow-up gets work help, and their own questions get the normal assistant. The
  page and panel were removed, and the ticket links to the chat with the ticket attached. Fixed
  along the way: follow-ups lost the ticket, and the wrong guide was ranked first. 14 tests and 16
  of 16 Chrome checks passed.
- **Follow-up**: staff need their recent chats too, and to continue them. Added "Your recent
  chats" to the IT / HR / admin Overviews ("Ticket help" tag). A ticket chat reopens with the
  ticket attached. The operator's "can u help with my tickts akso" now counts as work and gets a
  short how-to-ask reply. 9 of 9 Chrome checks passed.
- **Incident**: a test of mine started a chat as Emma, and the 10-chat rule removed her oldest demo
  chat. It was restored from the backup and the test fixed.
- **Open**: the operator will try it and commit. Possible next step: staff-only guides.

## 2026-11-27 (later): Audit Log rebuilt
- **Asked**: an audit log that's dynamic and shows who, what and when, simple and professional,
  built carefully.
- **Operator chose**: record **ticket actions**, **sign-ins** and **failed sign-ins**; keep it on
  one page, up to date (auto-refresh), and not heavy.
- **Done**: plain sentences ("Hannah HR · Approved Aiden Ramirez's casual leave, 25 Nov 2026 (1
  day)"), with who + role, area and Details. It now records sign-ins, failed sign-ins, sign-outs
  and every ticket action (never what people wrote). Filters: search, area, period (default 7
  days). Live every 15 s on page 1. Migration 0021 was applied after a backup. 8 new tests
  passed, 149 passed in the related files, and 20 of 20 Chrome checks passed.
- **Found and fixed along the way**: removing a person with audit entries failed; and employees
  / HR could open admin pages' empty frames by typing the address (the guard was IT-support only).
- **Noticed, not changed**: the admin Overview is a little too wide on a phone (it was already that way).
- **Follow-up** (screenshot): Details wasn't what the operator wanted. It must answer who, what,
  when, where and why. Rebuilt as those five sections. People changes now keep before → after,
  and access requests keep their justification. Old people changes say their values weren't recorded.
- **Open**: the operator will try it and commit.

## 2026-11-27: Service catalog and forms not needed; recent chats built
- **Decided**: Don't bring over Request Hub's service catalog or dynamic forms (or its local
  drafts). In Helpdesk, people raise requests by talking to the AI assistant, not by filling in
  forms.
- **Asked** (with a screenshot): the employee Overview's "Recent activity" listed every chat as
  "New conversation", which was useless. Make it useful, keep only recent chats (not every chat
  forever, for load), and make it work for every role, carefully.
- **Operator chose**: keep **10** chats; save the **AI's answers too**; show the list **only
  where "Recent activity" already is** (employee Overview).
- **Done**: chats are named after the first question, both sides are saved, the last 10 are kept,
  Overview rows open the chat or ticket, and the Assistant can reopen a chat (`?c=`) and has a
  "New chat" button. Migration 0020 was applied (dump first). 15 new tests passed, and 21 of 22
  Chrome checks passed (the other was a script mistake). Details: `docs/07_CHANGELOG.md`, `docs/06_DECISIONS.md`.
- **Found and fixed along the way**:
  - deleting a chat would have wiped (or failed on) the AI run records behind Costs and Reports;
  - the AI's answers were never saved;
  - anyone could post into another person's chat;
  - saving answers would have stored the temporary password from a reset. Caught by an existing
    test; it's now kept out.
- **Side note**: `uvicorn --reload` got stuck after the backend edits (waiting on an open chat
  stream). Claude nudged the worker, and only the worker restarted. If it happens again, Ctrl+C
  in the backend terminal and start it again.
- **Follow-up** (screenshot of an old chat showing only Emma's side): the AI's replies were never
  stored before today, so they can't be brought back. The operator chose to **delete the 7
  one-sided old chats**. Done, after a backup; runs, tickets and costs untouched.
- **Open**: the operator will try it and commit. Next feature not chosen.

---

## Ongoing context

### Request Hub integration
Request Hub is a separate project whose features are being brought into this Helpdesk app.
- **Where its code lives**: we don't have the code. We have its 4 docs (v1.0, 23 Nov 2026),
  downloaded to `~/Downloads/Integrated project/`: `01-Codebase-Guide`, `02-Request-Workflow`,
  `03-Feature-List`, `04-Architecture` (.docx).

#### What Request Hub is (from its docs)
An internal portal: employees raise IT / HR / Support requests from a **service catalog**,
approvers sign them off, and department admins assign and track the work. No AI. It is
form-driven.
- **Stack**: FastAPI + SQLAlchemy + Alembic, PostgreSQL; React 19 + TanStack Start/Query +
  Tailwind + shadcn; Docker + GitHub Actions to Azure App Service; Microsoft Graph email (optional).
- **Roles**: employee, approver (org tier), department admin (IT / HR / Support admin, per
  department), super admin (users + groups only, doesn't see requests by itself),
  assignee / group member.
- **Status flow**: pending_approval → approved → ready_for_execution → assigned → in_progress →
  completed / closed. Side exits: rejected (requester can resubmit) and cancelled.
- **Workflow rules**: parallel approvers (first approval wins, the others are skipped); reject
  needs a reason; "wrong approver" push-back; resubmit restarts the SLA; dept-admin final review;
  assign to a person, a group, or both, or do it themselves; extra approval midway (saves
  resume_status, and rejecting it cancels the request); cancel; extend SLA (1–2160 h, with a reason).
- **SLA**: hours per service × priority (low / med / high / critical), 48 h by default, overdue tracking.
- **Visibility**: private to participants (requester, approver, CC, assignee, group member,
  dept admin). The same SQL filter applies to lists, counts and dashboards.
- **Features**: catalog with search, dynamic forms with conditional fields (`visible_when`,
  checked on both server and client), pricing plans and a cost estimate for billable cloud
  services, client/project fields, approver picker, CC, attachments (25 MB, stored in the DB),
  local drafts (20 per user), comments with a file, activity timeline (audit), "Need my approval"
  inbox, Assigned to me, My teams, department queues, notification bell + page (8 s polling) +
  email, Ctrl+K command palette, dashboard, approver dashboard, reports (30 / 90 / 180 / 365 days,
  CSV/Excel), user admin (temporary passwords, deactivate, no self sign-up), assignment groups.
- **Data model**: users / roles / departments / user_department_roles; categories,
  request_types, request_type_fields, sla_policies, approval_chain_templates; pricing tables;
  requests, request_items, request_cc, approvals, assignments, chat_messages,
  request_attachments, notifications, audit_logs, assignment_groups (+ members).

#### First comparison with Helpdesk (to check against the code when we plan)
- **Already in Helpdesk in some form**: tickets (statuses open / in_progress / waiting /
  resolved / closed), approvals (access requests, by admin), leave requests, notifications,
  audit log page, reports with CSV/Excel (very close to Request Hub's), change password, password
  resets.
- **Not in Helpdesk**: service catalog + dynamic forms, approver picker / parallel approvals /
  push-back / resubmit, multi-stage lifecycle with dept-admin review, assignment groups, CC,
  file attachments, extend SLA, extra approval midway, drafts, command palette, user-admin
  screen, Support department, pricing / cost estimate, email via Graph.
- **Constraints when porting** (from Helpdesk's CLAUDE.md): no Tailwind/shadcn (plain CSS +
  tokens), raw SQL migrations instead of Alembic, local only (no Docker / CI / Azure), and our
  roles are employee / it_support / hr / admin. So we port features and rules, not their code.
- **Features coming over** (the operator's choice, still to fill in):

| Request Hub feature | Status | Where it lands in Helpdesk |
|---------------------|--------|----------------------------|
| Sign-in throttling + security headers | Done 2026-11-25, committed in `90dbc10` | `app/login_guard.py`, `main.py` |
| User administration | Done 2026-11-25, committed in `90dbc10` | People page, `routers/users.py` |
| Attachments on tickets | Done 2026-11-27, committed in `078fd9e` | Tickets page, `routers/tickets.py`, `app/ticket_files.py` |
| SLA deadlines + extensions | Done 2026-11-27, committed in `078fd9e` | Tickets page, `routers/tickets.py`, `routers/reports.py` |
| Page-by-page lists | Done 2026-11-27, committed in `078fd9e` | Tickets page, Audit Log, `components/ui/Pager.tsx` |
| CC on tickets (followers) | Done 2026-11-27, committed in `82e0176` | Tickets page, `routers/tickets.py` |
| Better approvals, step 1 (resubmit + "Waiting for me") | Done 2026-11-27, committed in `82e0176` | My requests page, Approvals, `routers/approvals.py` |
| Better approvals, step 2 (choose approver, several approvers, "wrong approver") | Later, if needed | — |
| Notifications page, Ctrl+K, Support department | Not needed (Claude's view, 2026-11-27) | — |
| Email via Microsoft 365 | Needed before company use (needs a mailbox from IT) | `notify.py` / `.env` |
| Team queues / group assignment | Not needed (operator, 2026-11-27: teams are small) | — |
| Profile page (details, change password, email setting) | Done 2026-11-28, committed in `bc5b864` | My profile, `/app/profile`, `routers/profile.py` |
| Request tracking (status steps + timeline) | Done 2026-11-28, committed in `bc5b864` | My requests page, `routers/track.py` |
| Audit log screen (cards, filters, event table, Before / After panel, CSV) | Done 2026-11-29, committed in `bc5b864` | Audit Log page, `routers/admin.py` |
| Service catalog, cost estimates, deployment pipeline, connect to Request Hub | Not planned (see 2026-11-25 evening) | — |

---

## 2026-11-27 (night, later): What's left, and "Stop animations" fixed
- **Asked**: what still needs building, only if necessary? Claude: must do = hide the demo sign-in
  buttons + password; send email from an Ampera Microsoft 365 mailbox (needs IT); make "Stop
  animations" work everywhere. Must check = 30 real questions; one full test run. Not needed:
  notifications page, Ctrl+K, Support department, approvals step 2.
- **Asked**: what is the "Stop animations" fix? It's the Accessibility panel switch: animations
  stay on by default, and the switch turns them off for people who need it; it didn't reach the
  framer-motion animations on 7 pages. Operator: "build it".
- **Done**: one change in `uiStore.ts`; checked both ways in Chrome. Not committed.
- **Next**: hide the demo sign-in buttons (operator to confirm).

## 2026-11-27 (night): Better approvals, step 1 built
- **Asked**: who is "the team"? (The people who can work a ticket: IT support for IT / General,
  HR for HR, admins for all, plus whoever it's assigned to; `_can_manage`.) What is "better
  approvals"? Claude suggested two steps; operator: "start with step 1, build it".
- **Done**: My requests page (every role) with "Send again with more detail" (once per rejection,
  3 attempts, same admin, earlier reason shown to them); Approvals "Waiting for me". Migration
  0019. 11 new tests, 125 with related files, Chrome checks, axe clean. Not committed.
- **Found and fixed**: a cleanup in my own paused-chats test deleted the demo's real "needs your
  approval" notification; fixed and the row restored.
- **Noticed, not changed**: the Approvals cards fade in even with "Stop animations" on.
- **Next**: operator chooses (step 2 of approvals later if needed; notifications page, Ctrl+K,
  Support department, Microsoft 365 email).

## 2026-11-27 (evening, last): CC on tickets built
- **Asked**: was the paused-chats fix needed that much? (Claude: worth it for a server that
  restarts on every update, but not a feature; back to Request Hub.) Claude listed what's left
  and suggested CC next. Then: what is CC? Then: "go with your suggestions and build it".
- **Agreed**: followers read only; no staff notes; IT / General tickets only.
- **Done**: migration 0018, follower endpoints, "People following" on the ticket, "Following"
  filter. 13 new tests, 151 with related files, 18 Chrome checks, axe clean (it caught a
  button-label issue, fixed). Docs updated. Not committed. Demo data checked identical.
- **Next**: the operator chooses among better approvals, notifications page, Ctrl+K, Support
  department, email via Microsoft 365.

## 2026-11-27 (evening, later): Paused chats survive a restart
- **Asked**: what are "paused approvals"? Then: "ok fix it, build it carefully".
- **Done**: paused chats are saved in PostgreSQL instead of memory (official LangGraph package,
  migration 0017). A real restart was tested twice: a separate process finished a Jira approval,
  and in Chrome Emma's "No" after a full backend restart continued her chat. Finished or
  abandoned chats leave nothing saved. 351 tests in all. Not committed.
- **Found and fixed**: saving the chat state would have written the temporary password from a
  password reset into the database; it's now kept in memory only.
- **Worth knowing**: `poetry add` hangs here (PyTorch GPU packages, a Poetry 1.8 issue), so the
  lock entries were written by hand and verified with Poetry. A leave test fails this week for a
  date reason, not a bug. The open chat window still loses its live connection on a restart
  (the run itself carries on).
- **Next**: the operator chooses.

## 2026-11-27 (evening): Repo layout and #6 decided
- **Q: separate backend / frontend?** Asked twice. On deployment: Claude suggested separate
  processes behind one web address (a web server serves the built frontend and forwards /api to
  the backend). Before running several backend copies, paused approvals (in-memory
  `MemorySaver`, `agents/graph.py`) and live event queues (`agents/events.py`) must move out of
  memory, and `FRONTEND_ORIGIN` must be set in production (empty = any site allowed). Not built;
  CLAUDE.md forbids deployment config. On repos: **keep one repo** (features change both sides
  together; splitting adds no security or speed). Operator didn't ask to change anything.
- **#6 team queues / group assignment: not needed** (operator). Teams are small; tickets keep
  going to the team, auto-assigned to the person with the fewest open tickets.
- **Request Hub list**: #1–#5 done; #6 dropped. Still listed for later: approval improvements,
  CC, Ctrl+K command palette (from the 2026-11-25 plan).

## 2026-11-27 (evening): Page-by-page lists built
- **Asked**: what is #5, in short? Then: "25 rows per page, build it".
- **Done**: Tickets page and Audit Log show 25 at a time with "Showing 26–50 of 340" and Previous
  / Next. New `/paged` endpoints; the old ones are untouched because the Overview pages and the
  side panel count from them. The Overdue filter moved into SQL, one rule shared with Reports.
  15 new tests, 138 with related files, 16 Chrome checks, axe clean. No migration. Docs
  updated. Not committed. Demo data checked identical afterwards.
- **Next**: #6 team queues / group assignment was planned for "later"; the operator decides.

## 2026-11-27 (later): Ticket deadlines built
- **Asked**: is attaching optional? (Yes: without files a message goes exactly as before.) What is
  #4, in short? Then: "team can extend, priority change resets deadline, build it".
- **Claude's reading of "resets"** (said before building): the new priority's time counts from
  the moment of the change, not from when the ticket was raised.
- **Done**: migration 0016 (`tickets.due_at`, dump first), `POST /api/tickets/{id}/extend`,
  priority change restarts the deadline, Reports + Overdue list follow it, "Extend deadline…" on
  the Tickets page. 15 new tests, 123 with related files, 17 Chrome checks, axe clean. Docs
  updated. Not committed. Demo data checked identical afterwards.
- **Next**: #5 page-by-page lists, when the operator says so.

## 2026-11-27: Files on tickets (attachments) built
- **Asked**: "Do you remember the whole project?" (No, not on its own: Claude rebuilt the picture
  from its memory notes, this file, `PROGRESS.md` and `git log`. Everything from 2026-11-25 was
  committed in `90dbc10`.) Then: what are #3 (attachments) and #4 (SLA)? Then: suggest a design
  for #3. Then: "go with your suggestions and build it very carefully, safely".
- **Agreed design** (Claude's suggestions, accepted as a whole): files go with a message in the
  ticket conversation (not in the assistant chat); same people as the ticket can see them, files
  on internal notes are staff-only; 10 MB per file, 5 per message; pictures, PDF, Word, Excel,
  text only (no .zip, .exe, .html, .svg); kept in the database; the person who added a file, or
  an admin, can remove it; the message notification names the files.
- **Done**: migration 0015 (dump first), backend checks + 3 endpoints, Tickets page (Attach
  files, previews, Download, Remove with confirm). 23 new backend tests, 165 with the related
  files, 24 Chrome checks, axe clean, phone width OK. Docs updated. Not committed.
- **Found while testing**: running `test_password_reset.py` without the demo reset changed
  demo rows (company accounts, 3 password hashes, test chats). Claude put them back from the
  dump and compared every table: identical. Noted in `HANDOFF.md`.
- **Next**: #4 SLA deadlines + extensions, when the operator says so. Still open: who can extend
  (team or admin only) and whether a priority change resets the deadline.

## 2026-11-25 (evening): People page (user administration) built
- **Asked**: go on to the next step (#2 User administration), very carefully.
- **Operator's choices**: admin only; a new person's first password works for 7 days.
- **Done**: People page (add, edit, deactivate / reactivate, Reset password → Password Resets).
  New people get the standard leave balances. Deactivating or a role change sends their open
  tickets / HR cases back to the team queue. An admin can't lock themselves out. 8 backend
  tests, 19 browser checks, axe clean. No migration. Not committed.
- **Found while testing**: overlapping Department / Job title fields, and the previous person's
  details showing for a moment when switching people. Both fixed. The test script briefly
  overwrote Emma's job title; it was restored to "Software Engineer", and all 6 demo people
  were checked unchanged.
- **Next**: #3 attachments on tickets, when the operator says so.

## 2026-11-25 (evening): Request Hub comparison → plan, then sign-in security built
- **Shared**: "Ampera HelpDesk vs IT / HR Request Hub — Feature Comparison" (PDF, by Vinay,
  23 Nov). The PM said to implement what Helpdesk lacks.
- **Claude's recommended order**:
  1. sign-in throttling + security headers;
  2. user administration;
  3. ticket attachments;
  4. SLA deadlines;
  5. page-by-page lists;
  6. team queues / group assignment.
  Later: approval improvements, CC, Ctrl+K. Skip: service catalog + cost estimates (overlaps the
  chat; their pricing is Azure-specific), deployment pipeline (CLAUDE.md forbids CI/Docker; a
  PM decision), "connect to Request Hub" (no access to their system).
- **Corrections to the PDF**: the test count is now higher than 191, and policy upload is for HR
  *and IT support*.
- **Q: is #1 useful?** Yes. The app will be hosted on a company server for real employees, so
  it's a must before launch.
- **Done (#1)**: throttling, same answer time for unknown emails, security headers, production
  mode. Sign-in page unchanged (the block message uses its existing error line). Not committed.
- **Flagged, not changed**: the sign-in page's "Quick sign-in" demo buttons + printed demo
  password must be hidden for company use.
- **Next**: #2 User administration, when the operator says so.

## 2026-11-25 (later): One sign-in per browser (no more different roles per tab)
- **Asked**: Tabs in the same window could each be a different role (HR / IT / employee). Normal
  sites show the same person in every tab. Fix it carefully.
- **Done**: `frontend/src/store/authStore.ts` keeps the session in localStorage now (it was
  per-tab sessionStorage, added on purpose on 2026-11-19). Signing in, switching account or
  signing out in one tab reloads the other open tabs. The last per-tab login is moved over once.
  Docs updated: `HANDOFF.md`, `docs/04_FRONTEND.md`, `docs/07_CHANGELOG.md`.
- **Checked**: `tsc` clean. Not yet tested in a browser (Playwright isn't installed). The operator
  is checking it by hand.
- **Note**: to test two roles at once, use a second browser or a private window.

## 2026-11-25 (later): IT support must not see HR policies
- **Asked**: the operator saw Ivan IT on Company Policies with the full HR policy list. IT support
  must see, read, edit and upload only IT policies, with no access at all to HR's. Their job is
  solving employees' IT problems; HR / admin handle HR policies. "Change it quickly."
- **Why it happened**: the agreed plan was "staff can read all policies, change only their own".
  Claude's suggestion of showing each team its own first wasn't enough for the operator.
- **Done**: each team sees only its own policies (IT support: IT, HR: HR, admin: both), enforced
  on the server: not listed, 404 when opened or updated, search limited to their own department.
  The other team still gets the "new policy" bell message, without a link. A search now closes
  an open policy (small bug found while testing). 17 tests + 12 browser checks passed.
  Not committed.
- **Kept on purpose**: the assistant still answers Ivan's own HR questions (his leave, pay),
  because IT support use it like any employee.

## 2026-11-25 (later): Company Policies management built
- **Asked**: HR and IT support should be able to add or upload new policies themselves, and add
  updates to existing ones. Saved in the database so everyone knows about the change. Separate
  per team. It must be clean, with no unneeded code and nothing else changed, because this is a
  real project.
- **Operator's choices**: file upload (PDF / Word .docx / .txt / .md) or typed text; HR manage HR
  policies, IT support IT, admin both; "Let everyone know" bell notification, on by default;
  employees don't get the page (they learn policies through the assistant).
- **How it started**: the operator asked how to update a policy each time. Answer: there was no
  screen. A developer had to edit `backend/app/seed/generators/knowledge.py` and run
  `poetry run refresh-kb`, and that only updated existing policies (matched by title), so new
  ones couldn't be added. HR and admin could only view the Company Policies page.
- **Plan agreed** before building: who manages what, upload-then-check-then-save, add-to or
  replace, earlier versions kept, remove = hide, the notification, migration 0013, and the
  `refresh-kb` / `reset-demo` traps (below). The operator said "make it possible".
- **Done**: built and checked (16 new backend tests, 26 browser checks, axe clean in light and
  dark, phone width OK). Dev DB backed up to
  `backups/db-before-policy-management-20261125-162415.dump`, then migration 0013 applied.
  `pypdf` added with Poetry (the only new package). Test policies and their notifications were
  deleted afterwards (DB back to the 100 original policies). Full details:
  `docs/07_CHANGELOG.md` (2026-11-25) and `docs/06_DECISIONS.md`.
- **Worth remembering**:
  - `refresh-kb` now skips policies changed in the app, so it can't put old text back.
  - Who changed a policy is stored as a name, not a link to `users`, because `reset-demo`
    deletes non-demo users.
  - Removed policies are hidden, not deleted. Uploads are shown for checking before saving.
  - Removing or renaming an original policy lowers the Evaluation page's score (its 70 questions
    expect them).
- **"Is everything completed?"**: yes, built, tested and documented. Left for the operator:
  1. commit (Claude never commits; the file list is in `PROGRESS.md`'s RESUME HERE block);
  2. run the full 271-test suite when it's OK to reset the demo data.
- **Open**: operator to try it and commit. Next feature not chosen yet.

## 2026-11-25 (later): Why demo emails look odd in Outlook
- **Asked**: Why do demo emails arrive as "Hannah HR via Ampera HelpDesk <…@gmail.com>", with a
  yellow CAUTION banner and a "(Demo redirect …)" line?
- **Explained** (no code changed):
  - The CAUTION banner comes from Ampera's Microsoft 365, not from our code. Mail is sent through
    `smtp.gmail.com` from a Gmail account, so to amperatech.ai it's external mail.
  - The display name comes from `backend/app/notify.py` (`send_email`): the signer's name + "via Ampera
    HelpDesk". The address is `SMTP_FROM`/`SMTP_USERNAME`.
  - "Hi Aiden" + "(Demo redirect …)": `EMAIL_REDIRECT_ALL_TO` in `.env` sends every email to the
    operator's inbox, because the seed users have fake `@acme.test` addresses.
- **Open**: To lose the banner, send from an Ampera mailbox (M365 SMTP or Graph), or ask IT to allow it.
  To hide the redirect line, the operator has to ask for that.

## 2026-11-25 (later): Focus on Helpdesk
- **Decided**: Request Hub's code isn't needed. Its 4 docs are enough to know what to build.
  Claude needs to know **Helpdesk** in depth, since that's where everything gets built.
- **Done**: Claude read `HANDOFF.md`, `docs/01_ARCHITECTURE.md`, `docs/02_DATABASE.md`, the API
  table in `docs/03_BACKEND.md`, and `backend/app/deps.py`.
- **Where Request Hub features would land in Helpdesk**: `tickets` + `ticket_events`
  (`routers/tickets.py`), `approvals` (`routers/approvals.py`, currently only for access
  requests and decided by admin), `notifications`, `audit_log`, roles via
  `deps.require_roles` (a single `users.role` column; no per-department admin rights yet).
- **Q: "Do you know both projects now?"** Mostly. Helpdesk from its docs and a skim of the code;
  Request Hub only from its 4 docs. The exact files a feature touches get read when that feature
  starts.
- **Q: "How can you integrate without knowing everything?"** One feature at a time: read how
  Request Hub describes it, read where it lands in Helpdesk, agree the plan, build it in
  Helpdesk's style, test it, and write what was learned here. Where the Request Hub docs don't
  cover a detail, ask the operator instead of guessing.

## 2026-11-25 (later): Request Hub docs read
- **Asked**: Read Request Hub's flow docs (SharePoint link). Analyse them and wait for questions.
- **Done**: Claude can't open SharePoint (it needs the company Microsoft login), so the operator
  downloaded the docs (File → Create a Copy → Download a Copy) to
  `~/Downloads/Integrated project/`. All 4 were read (text only; the diagrams in them weren't
  viewed). A summary and a first comparison are in "Request Hub integration" above.
- **Open**: The operator will say which features to add, based on their own comparison.
  (Since then: the policy-management feature was built; see above.)

## 2026-11-25
- **Asked**: Does Claude remember the project and Request Hub across chats? (No. Each chat
  starts fresh.) The operator asked for one file to keep conversations in, so new chats don't
  need every file reopened.
- **Done**:
  - Created this file (`CONVERSATIONS.md`).
  - `PROGRESS.md`: fixed a stale note. Reports were already committed in `988ada7`.
  - Claude's memory now records: Request Hub exists, and this file is the conversation log.
- **Decided**: conversation history goes here, not in `PROGRESS.md`, because the two have
  different purposes. (Claude first put it in `PROGRESS.md`; the operator asked for this
  separate file instead.)
- **Open**: ~~Where is the Request Hub code?~~ Answered later: only its docs, which are enough.
  Still open: which Request Hub features are being brought over.

## Before 2026-11-25
Earlier chats weren't logged. For past work, see `PROGRESS.md`, `docs/07_CHANGELOG.md`, and `git log`.
