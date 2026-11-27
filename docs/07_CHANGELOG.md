# 07 — Changelog

### 2026-11-27 (night, later) — "Stop animations" now stops every animation
- **Why**: the Accessibility panel's "Stop animations" switch only stopped CSS animations. The
  framer-motion ones (page fades, cards sliding in on Approvals, Overview, Reports, HR Dashboard,
  Costs, Control Room, Reinforcement Lab) run in JavaScript and ignored it. Accessibility is a
  hard requirement (CLAUDE.md). Operator: animations stay on by default; the switch must turn them
  off for people who need that.
- **Change** `frontend/src/store/uiStore.ts`: `applyToDocument` (runs at start-up, on every
  change and when another tab changes it) also sets framer-motion's
  `MotionGlobalConfig.skipAnimations` from the switch, so every framer-motion animation jumps
  straight to its end. Nothing changes with the switch off.
- **Checked in Chrome**, 4 checks passed: switch off, Approvals cards still animate (30% faded in
  at first sight); switch on, they're fully there at once and axe WCAG 2.2 AA is clean
  immediately (before, it caught half-faded colours); switched on from the Accessibility panel
  while using the app, it works at once. `tsc -b` clean. No backend or data change.

### 2026-11-27 (night) — Better approvals, step 1: resubmit a rejected request + "Waiting for me"
- **Why**: Request Hub's approval features. Step 1 of 2, agreed with the operator: resubmitting a
  rejected access request, and the approver's own list. (Step 2, later if needed: choosing the
  approver, several approvers, "wrong approver".)
- **Before**: a rejected access request was a dead end (start over in the chat), and nobody could
  see their own access requests anywhere.
- **Now**:
  - **My requests** (`/app/my-requests`, every role): the person's access requests with status,
    who decides, the reason if rejected, and "Send again with more detail" (optionally another
    access level). The resend is a new request linked to the rejected one, goes to the same admin
    if still active, and shows "Attempt 2 of 3". Once per rejection, 3 attempts in all, 10–1000
    characters of detail.
  - **Approvals**: "Waiting for me" (default) / "All admins"; a resent request shows "asked again
    · attempt 2" and what was asked last time and why it was rejected.
  - **Notices**: the approver's bell says "<name> asked again for <system> access" with the old
    reason and the new detail; the decision bell now links to My requests, and the rejection
    bell / email say it can be sent again from there (also in the demo seed).
- **Backend** `routers/approvals.py`: `GET /api/approvals?scope=mine`, rows carry `attempt`,
  `resubmitted_from`, `previous_reason`, `previous_payload`; `GET /api/approvals/mine`;
  `POST /api/approvals/{id}/resubmit` `{justification, access_level?}` (audit:
  `request_access_resubmitted`). A resent request has no chat run: deciding it just notifies.
  `mock_apis/approvals.get` also returns `comment`.
- **Migration** `0019_approval_resubmit.sql`: `approvals.resubmitted_from` + a unique index (one
  resend per rejection, even from two tabs at once). Dump first:
  `backups/db-before-resubmit-20261127-140145.dump`.
- **Frontend**: new `pages/dashboard/MyRequests.tsx`, route, "My requests" menu item (all
  roles); `Approvals.tsx`; `api/types.ts` (`MyAccessRequest`, `Approval` fields).
- **Tests** `tests/test_approval_resubmit.py` (new, 11): **11 passed**; with the auth, paused
  chats, CC, ticket visibility, people, reports and health files: **125 passed, 1 skipped** (a
  seed-dependent skip in `test_auth_api.py`). 375 collected. `tsc -b` clean.
- **Checked in Chrome** with a test request for Aiden (his real demo requests untouched), 16 of
  18 checks passed and the other 2 were checked by hand: Aiden saw the reason, resent it at
  "read" level (Send disabled under 10 characters), saw "Attempt 2 of 3" and the old one marked
  as resent; Alex saw it under Waiting for me with the earlier level and reason and approved it;
  Aiden then saw it approved (dark, 390px). One failed check was a check-script locator
  (screenshot confirmed "approved · Attempt 2 of 3"); the other was axe measuring colour while
  the Approvals cards were still fading in: 3 seconds later the page, including the resent card,
  has no WCAG 2.2 AA problems.
- **Fixed a test of mine**: `test_paused_chats.py`'s cleanup deleted every notification
  mentioning "Jira", including the demo's real "Emma Employee needs your approval"; it now only
  deletes ones made during the test. The demo row was put back; every table compared with the
  dump: identical apart from the migration record.

### 2026-11-27 (evening, last) — CC on tickets: colleagues can follow a ticket
- **Why**: Request Hub feature (CC). People affected by a ticket had to keep asking for news.
  Operator agreed to Claude's suggestions: followers can read only; staff-only notes stay hidden
  from them; IT / General tickets only (HR tickets stay private to the employee and HR).
- **Rules**: the person who raised the ticket, the team working it and admin add colleagues
  (active people, up to 10, not the requester). A follower can read the ticket and its public
  messages and files, never staff-only notes, the AI's working notes or the AI conversation;
  can't write, change, extend or attach; can stop following. The requester and the team can
  remove anyone. Followers get a bell (never email) on the team's replies, the resolution, a
  deadline extension and a reopen; not on internal notes or the employee's own messages. HR
  tickets: refused, and the visibility check itself ignores followers on HR tickets (also if a
  ticket ever becomes HR). The history records who added / removed whom.
- **Lists**: followed tickets appear only under a new "Following" filter (every role; employees
  now get "My tickets" / "Following"), marked "· following". The plain list keeps each person's
  own tickets, so the Overview pages and the chat side panel ("your open tickets") don't change.
- **Backend** `routers/tickets.py`: `_visible(user, include_followed)`, `FOLLOWING_SQL`, scope
  `following`, list column `following`; detail `followers` + permissions `is_follower`,
  `can_add_followers`; `GET .../followers/candidates?q=` (name search, 2+ letters, 8 results, name /
  department / title only, no emails; `%` and `_` taken literally), `POST .../followers`,
  `DELETE .../followers/{user_id}` (returns `{"stopped_following": true}` when you can no longer
  see it); `_tell_followers`. `can_view_run` ignores followed tickets (the AI conversation is for
  the team). `reset-demo` empties `ticket_cc`.
- **Migration** `0018_ticket_cc.sql` (dump first:
  `backups/db-before-ticket-cc-20261127-132117.dump`).
- **Frontend** `Tickets.tsx`: "People following" section (add by typing a name, results announced
  to screen readers; remove; follower's "You're following" note with Stop following), Following
  filter, list marker. `api/types.ts`: `TicketFollower`, `FollowerCandidate`.
- **Tests** `tests/test_ticket_cc.py` (new, 13): **13 passed**; with every ticket, people,
  reports and health file: **151 passed** (`--noconftest`). 364 collected. `tsc -b` clean.
- **Checked in Chrome**, 18 checks passed: Emma found and added Priya; no section on an HR
  ticket; Ivan replied and wrote an internal note; Priya (dark theme) found it under Following,
  not in her own list, read the reply but not the note, had no message box, got the bell
  notifications, and Stop following removed it; 390px phone width. axe WCAG 2.2 AA clean after a
  fix it found: the "Add" buttons' spoken name didn't match the visible text (now "Add Priya
  Sharma · Finance, ...").
- **Demo data**: unchanged (test tickets deleted; every table compared with the dump).

### 2026-11-27 (evening) — Paused chats survive a backend restart (saved in PostgreSQL)
- **Why**: a chat that waits (for an admin's approval, the person's yes / no, a reset code, the
  next leave detail) kept its place only in the backend's memory (`MemorySaver`). A restart
  (updates, maintenance on the company server) lost it: the reply then got "That step timed out
  because the assistant was restarted", and a run waiting for an approval never finished (no
  final step, no follow-up ticket on a rejection). It also blocked running more than one backend
  process. Operator: "fix it, build it carefully".
- **Change** (`app/agents/graph.py`): LangGraph's `AsyncPostgresSaver` replaces `MemorySaver`.
  One connection per chat turn; `start_chat` / `resume_after_approval` / `resume_after_user_reply`
  use async state calls; a finished or failed run's saved state is deleted (`_forget`, failure
  logged, never breaks the chat); `discard_paused_run()` deletes an abandoned one
  (`routers/chat.py`, when the person moves on to a new question). A decision for a run with
  nothing saved now closes it (`moved_on`) instead of leaving it waiting forever.
- **Security fix found while building**: the temporary password from a password reset sat in the
  graph state (only in memory before). Saving the state would have written it to the database,
  so it now lives only in `RunContext.private_answer` for the one step that shows it; the state
  holds the password-free text (which traces already used; `trace_answer` removed).
- **Migration** `0017_paused_chats.sql`: the package's own tables (`checkpoints`,
  `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations`), created exactly as its
  `setup()` would, by `poetry run migrate`. Applied after a dump to
  `backups/db-before-paused-chats-20261127-121409.dump`. `reset-demo` empties them.
- **New package** `langgraph-checkpoint-postgres` 2.0.25 (+ `psycopg-pool` 3.2.6; `orjson` was
  already installed): the newest 2.x needing no other upgrade. `poetry add` hung resolving
  PyTorch's GPU packages (a known Poetry 1.8 issue, unrelated to this package), so the two lock
  entries were written with PyPI's file hashes (the downloaded wheel matched) and the content hash
  computed with Poetry's own code (checked: it reproduces the old hash from the old
  pyproject). `poetry check --lock`: "All set!"; `poetry install --dry-run --sync`: 0 installs,
  0 updates, 0 removals.
- **Tests**: new `tests/test_paused_chats.py` (5) incl. a real restart: one Python process starts
  a Jira access request and exits, a second one finishes it after the approval; finished and
  abandoned chats leave nothing saved. New in `test_password_reset.py`: everything handed to the
  store during a real reset is recorded, and the password is never in it. Chat-related files
  (agents graph, password reset, payslip, leave, clarify, HR cases, auth): **174 passed, 1
  failed**: `test_leave_request.py::test_asks_type_then_dates_then_reason_and_hr_can_decide`
  fails this week for a date reason (next Monday, 30 Nov, overlaps Emma's demo leave on 29–30
  Nov; the assistant correctly says so), unrelated to this change. 351 tests collected.
- **Checked in Chrome**, 5 checks passed: Emma asked about VPN error 619 and got "Did this solve
  your problem?"; the backend was stopped (no process left) and started again; her "No"
  continued the same chat to the ticket offer (no "timed out" message), and "No" again got the
  normal closing reply. The database confirmed the same run finished and its saved rows were
  deleted.
- **Not changed**: the live event stream to an open chat window is still per process
  (`agents/events.py`), so a restart cuts that window's connection; the run itself carries on and
  an approval result still reaches the employee by bell / email.
- **Demo data**: the older chat tests leave test chats behind without the demo reset; those were
  removed and every table compared with the dump: identical apart from the new migration records.

### 2026-11-27 (evening) — Page-by-page lists: Tickets and Audit Log, 25 at a time
- **Why**: Request Hub gap #5. The Tickets page loaded every ticket at once (slow once real use
  builds up months of tickets) and the Audit Log showed only the newest 200, so older entries
  couldn't be reached. Operator's choice: 25 rows per page.
- **Backend**: new `GET /api/tickets/paged` and `GET /api/admin/audit-log/paged` (`?page=`, plus
  the same filters as before) return `{items, total, page, page_size}`, newest first. The
  existing `GET /api/tickets` and `GET /api/admin/audit-log` are unchanged (the Overview pages,
  the assistant's side panel and the admin overview still count from them). The ticket filters
  moved into `_list_filter`, shared by both lists. The "Overdue" filter is now done in SQL
  (it was done in Python after loading every ticket, which can't work page by page):
  `agents/ticketing.py` has `DUE_SQL` / `OVERDUE_SQL`, the same rule as `_sla`, and
  `routers/reports.py` now imports it instead of its own copy, so the Tickets page and Reports
  still can't disagree.
- **Frontend**: new `components/ui/Pager.tsx` ("Showing 26–50 of 340", Previous / Next, "Page 2
  of 14"; the count is announced to screen readers). `Tickets.tsx` and `AuditLog.tsx` use the
  paged endpoints; picking a filter goes back to page 1; if a change empties the last page, it
  moves back to the new last page. `api/types.ts`: `Paged<T>`.
- **No migration.**
- **Tests** `tests/test_paging.py` (new, 15): **15 passed**: for admin, IT support, HR and an
  employee and with filters (overdue, mine, status, category), the pages together are exactly
  the full list (no gaps, no repeats, newest first); a page past the end is empty, page 0 is
  refused; the audit log pages are the whole log; admin only. With the deadline, attachment,
  ticket visibility, people, reports and health files: **138 passed** (`--noconftest`). 345 tests
  collected in all. `tsc -b` clean.
- **Checked in Chrome** with 30 extra test tickets, 16 checks passed: admin's first page holds 25
  of 41, "Showing 1–25 of 41", Previous disabled on page 1, Next shows the rest and is then
  disabled, a ticket on page 2 opens and the list stays on page 2, a filter goes back to page 1;
  Audit Log shows "Showing 1–25 of 25"; Emma's own tickets paged too (dark theme, 390px, no
  sideways scrolling); IT support Overview still loads. axe WCAG 2.2 AA clean on all three views.
- **Demo data**: unchanged (test tickets deleted; every table compared with the dump: identical).

### 2026-11-27 (later) — Ticket deadlines: extend with a reason; a priority change restarts them
- **Why**: Request Hub gap #4. A ticket's deadline came only from its priority (urgent 4 h,
  high 8 h, medium 24 h, low 72 h after it was raised) and nobody could change it, so a ticket
  waiting for a good reason (e.g. a part) just showed as overdue. Operator's choices: the team
  can extend; a priority change resets the deadline (Claude's reading, said before building:
  the new priority's time counts **from the moment of the change**, so raising an old ticket to
  urgent doesn't make it overdue at once).
- **Rules**: the team working the ticket (owning team, assignee, admin) can extend an unfinished
  ticket by 1 hour to 90 days at a time, with a required reason. Extensions add to the current
  deadline; the result must be in the future. The employee sees "Deadline extended by 2 days.
  Reason: …" in the ticket history and gets a bell notification (no email). A priority change
  sets the deadline to now + the new priority's hours (this replaces any earlier extension) and
  notes it in the staff-only priority line. Tickets that were never extended or re-prioritised
  keep exactly the deadline they had.
- **Migration** `0016_ticket_deadlines.sql`: `tickets.due_at` (NULL = the standard deadline).
  Applied after a dump to `backups/db-before-ticket-deadlines-20261127-112439.dump`.
- **Backend** `routers/tickets.py`: `POST /api/tickets/{id}/extend` `{hours, reason}`; `_sla`
  uses `due_at` when set; the list query returns it; priority changes write it.
  `routers/reports.py`: overdue uses `COALESCE(t.due_at, standard deadline)`, so Reports, the
  Tickets page and the Overdue list agree.
- **Frontend** `pages/dashboard/Tickets.tsx`: "Extend deadline…" next to "Resolve…" (how much
  more time: 4 hours to 90 days; shows the new deadline, or warns that it would still be in the
  past; reason the employee sees); staff see the exact deadline date next to "Due in …"; the
  priority-change message says the deadline restarts; history label "extended the deadline".
- **Tests** `tests/test_ticket_deadlines.py` (new, 15): **15 passed**; with the attachments,
  ticket visibility, people, reports and health files: **123 passed** (`--noconftest`, email and
  AI off). 330 tests collected in all. `tsc -b` clean.
- **Checked in Chrome**, 17 checks passed: Ivan sees an overdue ticket and its date, "4 hours" is
  flagged as still in the past and Extend is disabled, "2 days" previews the new date, after
  extending it's no longer overdue (panel and list) and the history shows the reason; a priority
  change to high says the deadline restarts and shows "Due in 8h"; dark theme at 390px with no
  sideways scrolling; Emma sees the reason, has no Extend button, doesn't see the staff-only
  priority note, and got the bell notification. axe WCAG 2.2 AA clean (light; dark at phone width).
- **Demo data**: unchanged (test ticket deleted; every table compared with the dump: identical
  apart from the new migration and the new empty column).

### 2026-11-27 — Files on tickets (attachments)
- **Why**: Request Hub gap #3. A ticket could only hold text, so an employee couldn't show IT
  the error on their screen. The operator agreed to Claude's suggestions: files go with a message
  in the ticket conversation (not in the assistant chat); up to 5 files per message, 10 MB each;
  a safe list of types; the person who added a file, or an admin, can remove it.
- **Rules**: anyone who can write a message on a ticket can attach files to it (the employee on
  their own ticket; the owning team, the assignee and admin), with the same rules as a message
  (staff can't reply on a finished ticket, only add an internal note; an employee's reply with
  files reopens a finished ticket). A file has its message's visibility, so a file on an internal
  note is staff-only: not listed for the employee, and "not found" if they try to download it.
  Whoever can't see the ticket can't get its files. Allowed: PNG, JPG, GIF, WebP, PDF, Word
  .docx, Excel .xlsx, .txt / .log / .csv. Each file's contents are checked against its extension
  (a renamed .exe is refused), Office files with macros are refused, text files can't contain
  binary. Refused: archives, programs, .html and .svg (both can carry scripts). File names are
  cleaned (no folders, no control characters, at most 120 characters). The type a file is served
  with comes from the server's check, never the browser; downloads are always sent as
  attachments with `nosniff`. One bad file refuses the whole message, and nothing is saved. The
  bell/email for the message lists the file names (files are never emailed). Removing deletes the
  file and adds a "removed the file" line to the history (with the message's visibility).
- **Backend**: new `app/ticket_files.py` (limits, allowed types, content checks, name cleaning).
  `app/routers/tickets.py`: `POST /api/tickets/{id}/attachments` (multipart: `files`, optional
  `body`, `kind`), `GET /api/tickets/{id}/attachments/{attachment_id}` (download), `DELETE` of
  the same (remove). Ticket detail events now carry `attachments` (name, type, size, who added
  it, `can_remove`; never the contents). The message logic moved unchanged into
  `_post_message`, shared by `/messages` and `/attachments`; `_event` now returns the new
  event's id. `seed/generators/demo_data.py`: `reset-demo` empties `ticket_attachments`.
- **Migration** `0015_ticket_attachments.sql`: new `ticket_attachments` table (files kept in the
  database, so the normal database backup includes them). Applied to the dev DB after a dump to
  `backups/db-before-ticket-attachments-20261127-105750.dump`. No new packages.
- **Frontend** `pages/dashboard/Tickets.tsx`: "Attach files" in the message box for staff and the
  employee (checks type, size and count straight away; lists chosen files, each can be taken off
  before sending; a message can be files only). In the thread, pictures show as a small preview
  (opens full size in a new tab) and every file has Download; Remove (with a confirm dialog) for
  the person who added it and admins. `api/client.ts`: `apiUploadFiles`, `apiBlob`, `saveBlob`.
  `api/types.ts`: `TicketAttachment`, `TicketEvent.attachments`.
- **Tests** `tests/test_ticket_attachments.py` (new, 23): **23 passed**; with the ticket
  visibility, people, password reset, reports and health files: **165 passed** (`--noconftest`,
  with email and the AI switched off by environment variables). 315 tests collected in all; the
  full suite wasn't run (it resets the demo data). `tsc -b` clean.
- **Checked in Chrome** (playwright-core, headless) on the running app, 24 checks passed: Emma
  attaches a screenshot + PDF with a message (a .exe and an 11 MB file refused straight away;
  a chosen file taken off before sending), preview shows, Download saves the same bytes under
  the same name; Ivan sees her files but can't remove them, adds an internal note with a .log
  (dark theme); Emma doesn't see the staff file, removes her PDF through the confirm dialog and
  the history says so; 390px phone width with no sideways scrolling. axe WCAG 2.2 AA: no
  violations on the message box, the ticket with files (light and dark) and the confirm dialog.
- **Demo data**: unchanged. The test ticket was deleted. Running the older password-reset tests
  without the demo reset had changed some demo rows (company accounts, password hashes, test
  chats); those were put back from the dump, and every table was compared with it afterwards:
  identical apart from the new migration's record.

### 2026-11-25 (evening) — People page: admins add, edit, deactivate and reactivate people
- **Why**: Request Hub gap #2 (PM's list). New employees could only be added directly in the
  database. The operator chose: admin only; a new person's first password works for 7 days.
- **Backend** `app/routers/users.py` (new; registered in `app/main.py`), admin only:
  `GET /api/admin/users` (search, role and active/deactivated filters, plus the departments in
  use), `POST /api/admin/users` (adds a person: temporary password shown once, valid 7 days, must
  be changed at first sign-in through the existing `/change-password` flow; standard leave
  balances from the HR policy: 24 annual, 12 sick, 7 casual, 112 parental), `PATCH
  /api/admin/users/{id}` (name, email, role, department, title, personal email; `null` clears the
  personal email), `POST .../{id}/deactivate`, `POST .../{id}/reactivate`. Nobody is deleted.
- **Rules**: work emails unique whatever the case (stored lower-case); an admin can't change
  their own role or deactivate themselves; there is always at least one active admin.
  Deactivating signs the person out at once (`deps.py` already refuses inactive users). Their
  open tickets go back to the queue (`in_progress` → `open`, internal ticket note) and so do
  their open HR cases (system message), and the owning team gets a bell notification. Moving
  someone to another role releases what the new role can't do: tickets unless the new role is
  admin; HR cases whenever they leave HR. Audit log: `user_created`, `user_updated`,
  `user_deactivated`, `user_reactivated`.
- **Frontend**: new `pages/dashboard/People.tsx` (list + search + role / status filters, Add a
  person, details panel with edit, Reset password, Deactivate / Reactivate with a confirm
  dialog; the temporary password is shown once with Copy, worded like Password Resets) and
  `components/people/PersonForm.tsx`; `routes.tsx` (`/app/people`), `layouts/navItems.ts`
  ("People", admin), `api/types.ts`. `PasswordResets.tsx`: `?q=<email>` fills in the search and
  opens that person (used by People's "Reset password").
- **No migration**: the `users` table already had every column needed.
- **Tests** `tests/test_users.py` (new, 8): **8 passed**; with the sign-in, security, policies and
  health files: 50 passed (`--noconftest`); `tsc` clean. **Chrome** on the running app, 19 checks
  passed: add a person (empty form explains what's missing, password shown once, "Hasn't signed
  in yet"), the new person signs in and is sent to choose a password, duplicate email refused,
  own role locked and no Deactivate on own account, edit, Reset password opens Password Resets on
  that person, deactivate + reactivate (dark theme), IT support has no People page, 390px phone
  width; axe clean on every view. Found and fixed while testing: overlapping Department / Job
  title fields; the previous person's details showing for a moment when switching people.
  All test people deleted; the 6 demo people are unchanged.

### 2026-11-25 (later) — Sign-in throttling, security headers, production mode
- **Why**: the app is going onto a company server for real employees. Before this, a password
  could be guessed without limit; sign-in revealed which emails have accounts (a wrong email
  answered faster than a wrong password); if `.env` had no `JWT_SECRET` the app silently used a
  public default, so anyone could forge a sign-in as admin; there were no browser security
  headers and the API docs were open.
- **Sign-in throttling** (`app/login_guard.py`, new; used by `POST /api/auth/login`): 5 wrong
  passwords for one account in 15 minutes block that account's sign-in, 20 from one computer
  block that computer, until the window has passed (429 + `Retry-After`; the message shows on
  the sign-in page's existing error line). Unknown emails count like real ones; a successful
  sign-in clears the account's count; email case doesn't matter. Stored in the database
  (migration `0014_login_attempts.sql`), so limits survive restarts. Each lock is written once to
  the audit log (`login_locked`). Limits are `.env` settings. `reset-demo` empties the table.
- **Same answer time** (`routers/auth.py`): an unknown email is checked against a stand-in
  password hash, so it takes as long as a wrong password (measured 213 vs 215 ms).
- **Production mode** (`APP_ENV=production`, `config.py` + `main.py`): refuses to start when
  `JWT_SECRET` is missing, the development default or under 32 characters; turns off `/docs`,
  `/redoc`, `/openapi.json`; adds HSTS. Development is unchanged.
- **Security headers** (`main.py` middleware, every response): `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`,
  `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'` (not on the docs pages),
  `Cache-Control: no-store` on `/api/*`. A header a route sets itself is kept.
- **Files**: new `app/login_guard.py`, `migrations/0014_login_attempts.sql`,
  `tests/test_login_security.py`; edited `routers/auth.py`, `main.py`, `config.py`,
  `seed/generators/demo_data.py` (`login_attempts` in the reset list), `.env.example`. No new
  packages, no frontend change. Dev DB backed up
  (`backups/db-before-login-attempts-20261125-171225.dump`), then 0014 applied.
- **Tests**: `test_login_security.py` 12 passed; with `test_auth_api.py`, `test_policies.py`,
  `test_reports.py`, `test_retrieval.py`, `test_health.py`: 110 passed (`--noconftest`). Production
  mode checked by starting it with a missing / short / strong secret. **Chrome** on the running
  app: 5 wrong passwords show the usual message, the 6th shows the block message; Emma signs in
  normally and the assistant still answers over the live stream. Test attempts deleted.
- **Not changed, flagged**: the sign-in page's "Quick sign-in" demo buttons and the printed demo
  password must be hidden before company use.

### 2026-11-25 (later) — One sign-in per browser, shared by every tab
- **Why**: the operator could be employee, IT support and HR in different tabs of the same
  browser at once. Normal sites (and a real company tool) have one sign-in per browser, so every
  tab is the same person. This undoes the per-tab sessions of 2026-11-19.
- **Now** (`frontend/src/store/authStore.ts`): the session is saved in localStorage
  (`helpdesk.auth`). A `storage` listener keeps the other open tabs in step: a different token
  (signed in, switched account, signed out) reloads that tab, so its data, live streams and
  polling restart as the right person, or it lands on /login. The same token with updated user
  details only refreshes the store. The most recent per-tab login (`helpdesk.auth.last`) is
  moved over once, so nobody gets signed out by this change.
- **To try two roles side by side**: use a second browser or a private window.
- **Docs**: `HANDOFF.md`, `docs/04_FRONTEND.md`.
- **Tests**: `tsc` clean. Not yet checked in a browser (Playwright isn't installed); the operator
  is checking it by hand.

### 2026-11-25 (later) — Company Policies: each team sees only its own policies
- **Why**: the operator saw IT support (Ivan) reading the full list of HR policies. IT support
  must only see, read, add and update IT policies, with no access at all to HR's.
- **Rule now** (server-side, `routers/policies.py` `visible_departments`): IT support see only IT
  policies, HR only HR policies, admin both. The other team's policies are not listed, opening one
  (or its earlier versions) returns 404, updating / removing one returns 404, and
  `/api/kb/search` + `/api/kb/compare` are limited to the person's own department (asking for the
  other one → 403). Employees are unchanged (no page). The assistant is not affected: it searches
  the knowledge base directly, so Ivan can still ask it about his own leave.
- **Notifications**: only the policy's own team and admins get a link; the other team is told
  (the policy still applies to them as employees) but without a link.
- **Frontend** `KnowledgeBase.tsx`: no department choice for HR / IT support (fixed to their
  team), team-specific search examples. Also fixed: a new search now closes the policy that was
  open, so its results are no longer hidden behind it.
- **Files**: `routers/policies.py`, `routers/kb.py`, `KnowledgeBase.tsx`, `tests/test_policies.py`.
- **Tests**: `test_policies.py` 17 passed (new: IT support can't list, open, search or see the
  versions of HR policies, and the other way round) + `test_retrieval.py` 4 passed
  (`--noconftest`); `tsc` clean. **Chrome**, 12 checks passed on the running app: HR list 40 HR
  policies only, IT support 60 IT only, no department choice for either, IT support's search for
  "parental leave" shows no HR policy, IT support can't open an HR policy even by its address,
  the HR notification reaches IT support without a link, admin still sees both; axe clean. Test
  data deleted afterwards.

### 2026-11-25 — Company Policies: HR and IT support add, update and remove their own policies
- **Why**: the operator asked for HR and IT support to upload new or updated policies
  themselves, saved in the database, so the assistant and everyone else know straight away.
  Before this, changing a policy meant editing `seed/generators/knowledge.py` and running
  `poetry run refresh-kb`, which couldn't add new policies.
- **Who** (enforced on the server): HR manage HR policies, IT support IT policies, admin both.
  HR, IT support and admin can list policies and see earlier versions; employees can't.
  IT support now has Company Policies in the sidebar.
- **Backend** `app/routers/policies.py` (new; registered in `app/main.py`):
  `GET /api/kb/articles` (list + which departments you manage), `POST /api/kb/articles` (add),
  `PUT /api/kb/articles/{id}` (`mode`: `append` adds the text under "## Update (date)", `replace`
  replaces it and may change title/category), `DELETE /api/kb/articles/{id}` (removes: hidden,
  not deleted), `GET /api/kb/articles/{id}/versions`, `POST /api/kb/extract-text` (reads a
  PDF / .docx / .txt / .md file up to 10 MB and returns its text; stores nothing). Saving chunks
  and embeds the policy the same way as the seed, so the assistant uses it on the next question.
  Same title twice in a department → 409. Every change is in the audit log (`policy_added`,
  `policy_updated`, `policy_removed`). "Let everyone know" sends a bell notification (kind
  `policy`) to everyone else: staff get a link to the policy, employees get none (no page).
- **Migration** `0013_policy_management.sql`: `knowledge_articles.changed_in_app`,
  `updated_by_name`, `archived_at`; new table `knowledge_article_versions`. Applied to the dev DB
  (dump first: `backups/db-before-policy-management-20261125-162415.dump`).
- **Changed so nothing else breaks**: `rag/retriever.py` skips removed policies (both queries);
  `seed.py` `refresh-kb` skips policies changed in the app (so it can't undo HR's edits);
  `routers/kb.py` article reader returns `updated_by_name` and 404 for removed policies.
- **Dependency**: `pypdf` 7.1.1 via `poetry add pypdf` (no other package changed). Word files
  are read with the standard library.
- **Frontend**: `pages/dashboard/KnowledgeBase.tsx` (list of all policies, Add a policy,
  Update / Remove on a policy you manage, earlier versions, opens `?article=<id>` from a
  notification; search and compare unchanged); new `components/policies/PolicyForm.tsx`;
  `api/client.ts` (`apiDelete`, `apiUpload`), `api/types.ts`, `layouts/navItems.ts`.
- **Tests** `tests/test_policies.py` (new, 16): **16 passed**, plus `test_retrieval.py` 4 passed
  (`--noconftest`, no demo-data reset; test policies are deleted afterwards). `tsc -b --noEmit`
  clean.
- **Checked in Chrome** (playwright-core, headless), 26 checks passed: HR added a policy from a
  Word file, updated it (version 2, version 1 kept), can't change IT policies; IT support got the
  notification, it opened the policy, can't change HR policies; employee got the notification
  and has no page; admin picks the department and removed it; dark theme; 390px phone width.
  axe WCAG 2.2 AA: no violations on the list, add form, update form, reader (light + dark).
  Test policies and their notifications were deleted afterwards.
- Docs: `HANDOFF.md`, `PROGRESS.md`, `docs/02`, `03`, `04`, `05`, `06`.

### 2026-11-23 — Reports page for HR and admin (with CSV / Excel download)
- **Why**: the operator asked for reports: how much the AI solves vs staff, open and overdue
  tickets, ratings and AI cost per month, downloadable for HR and admin.
- **Backend** `app/routers/reports.py` (new; registered in `app/main.py`): `GET /api/reports/summary`,
  `/monthly`, `/breakdown`, `/export.csv`, `/export.xlsx`. Read-only SQL over `tickets`,
  `agent_runs` (incl. `cost_usd`), `feedback`, `leave_requests`. Access enforced on the server
  (`report_scope`): HR + admin only; HR always get HR data (403 for `team=all`/`it`); `days` must
  be 30/90/180/365. Overdue reuses `ticketing.SLA_HOURS`. Private HR cases are never included.
  Exports: cells starting with `= + - @` (and tab/CR) get a leading `'`; Excel strips control
  characters. AI-solved rate is `null` ("—") when there is nothing to measure. Definitions in
  `docs/06_DECISIONS.md`.
- **Dependency**: `openpyxl` 3.1.5 (+ `et-xmlfile` 2.0.0) via `poetry add openpyxl`
  (`pyproject.toml`, `poetry.lock`); no other package changed.
- **Frontend** `pages/dashboard/Reports.tsx` (new): period buttons, team select (admin only; HR
  sees "HR"), summary cards, monthly charts (solved by AI vs needed a person, AI-solved rate, AI
  cost), by-team / status / priority / category charts, month-by-month table, Download CSV / Excel.
  `routes.tsx` (`/app/reports`), `layouts/navItems.ts` ("Reports" for hr + admin),
  `api/types.ts` (report types), `api/client.ts` (`apiDownload`: authenticated file download).
- **Tests** `tests/test_reports.py` (new, 64, read-only): **64 passed** with `--noconftest` (no
  demo-data reset). Full suite not re-run (255 collected). `tsc -b --noEmit` clean.
- **Checked in Chrome** (playwright-core, headless): admin (all/IT, 30-365 days, CSV + Excel
  downloads, keyboard on period buttons, dark theme), HR (no team choice, HR data, no "By team"
  chart), IT support (no sidebar item), 390px phone width (no horizontal scroll); axe WCAG 2.2 AA:
  no violations on admin light/dark and HR. No data was created or changed.
- Docs: `HANDOFF.md`, `PROGRESS.md`, `docs/03`, `04`, `05`, `06`, `08`.

### 2026-11-23 — Docs brought up to date; rule to keep them current
- **Why**: `HANDOFF.md` hadn't changed since 2026-11-04 (it still described the manager role, the
  Team page, the 3D robots, `mark.manager` and 24 tests), `PROGRESS.md` still said work from
  2026-11-17 to 2026-11-19 was "not yet committed", and several reference docs still used the
  old roles. The operator wants any question about the project answerable from the Markdown docs.
- `HANDOFF.md` rewritten as a current snapshot (roles and pages, demo accounts, agents, features,
  commands, gotchas, lessons that still apply), checked against the code at `0a9af2e`.
- `CLAUDE.md`: a "where the knowledge lives" table, a required "Keeping the docs current" rule
  (changelog + PROGRESS + HANDOFF + matching reference doc, same commit as the change), resume
  protocol updated (phases are done), roles line.
- `PROGRESS.md`: new top "RESUME HERE (2026-11-23)" block; corrects the stale "not committed".
- Reference docs: `00` roles/accounts/fonts; `01` approvals by admin; `02` role values, demo
  seed, list of migrations 0002-0012; `03` endpoint table re-checked against every router
  (manager rows fixed, `/api/team` removed, 23 newer endpoints added); `04` routes table rewritten;
  `05` test count, accounts, `reset-demo` / `refresh-kb`; `08` current 191-test inventory.
- Docs only; no code changed. Tests not re-run (a run resets the demo data).

### 2026-11-20 — See your own payslip in the chat; help articles no longer name a missing page
- **Problem**: "I want my payslip" was answered from the "Payroll cycle and pay dates" article,
  which said "Go to My Requests > Payslips", a page that never existed; nothing showed payslips,
  although every demo person has 3 months of them (`payslips` table) and `hr_system.get_payslip`
  existed.
- **Now** (`agents/payslip.py`, `graph.node_payslip`): "I want my payslip", "show my payslip for
  October", "last month's pay slip", "sept payslip" go straight to **Atlas** (word check in the
  supervisor, like leave and password requests; also a `get_payslip` tool for real-LLM mode), who
  shows that month's gross pay, each deduction, total deductions and net pay, lists the other
  months available, and offers help if it looks wrong. Only the signed-in person's own payslip;
  someone else's is still blocked by Gus; every view audited (`view_payslip`). A month with no
  payslip lists the available ones. No "did this solve it?" step. Problems and questions ("my
  payslip looks wrong", "when are payslips available?") still go to Hana. New
  `hr_system.list_payslip_months`.
- **Help articles corrected** (`seed/generators/knowledge.py`): the payslip article, and the annual
  and casual leave articles, no longer mention a "My Requests" page or a manager approving leave
  (HR approves). New `poetry run refresh-kb` re-chunks and re-embeds only articles whose text
  changed, keeping everything else; already run on the dev DB (4 articles).
- `tests/test_payslip.py` (18). Full suite 191 passed.

### 2026-11-20 — HR Overview redesigned: simpler and clearer
- Replaced the three crowded columns of nested cards and the "Who's off soon" chip strip
  (`components/dashboard/RoleOverviews.tsx`, `HrOverview`). Now: three summary tiles (Leave to
  approve / Private cases / HR tickets, each with a count and a one-line hint such as "1 urgent")
  that choose the one list shown below; that list has one row per item with a single clear action
  (Approve + "Review or decline", Open, Start + Open); beside it a "Who's away" panel (Today /
  Coming up). Opens on the first list that has items. Private cases still show number, type and
  status only.
- Page title "HR overview", subtitle "What's waiting for HR today. Pick a tile to see its list."
  (`pages/dashboard/Overview.tsx`); layout class `.hr-overview__layout` in `design/global.css`
  (stacks below 1000px). Same data and endpoints as before. `tsc` clean; not checked in a browser.

### 2026-11-20 — Admin assistant: no test-scenario cards
- Removed the six "Normal paths" / "Guardrails" starter cards from the admin's Ask the Assistant
  welcome (`components/chat/roleAssistant.ts`, admin `groups: []`). The welcome is now just the
  greeting and "Ask a question below and watch each agent work in the panel on the right."
  `RoleWelcome.tsx` renders nothing below the greeting when a role has no groups. Other roles
  unchanged. `tsc` clean.

### 2026-11-19 (night) — Typos forgiven; leave requests asked step by step
- **Spelling mistakes are forgiven** (`agents/spelling.py`): before routing, the leave / password
  checks and the guide search, likely typos of helpdesk words are fixed ("sicck leave tomorow" →
  "sick leave tomorrow", "pasword", "laptp", "tmrw"). Plain rules, no LLM; real words that only look
  similar ("lease") are left alone. The chat still shows the person's own words.
- **Leave requests always go to Atlas** (a word check, not a model guess), so "i want to put a sick
  leave" is no longer answered with an unrelated policy guide. Atlas reads the type, dates
  ("tomorrow", "25 Nov", "monday for 2 days", "1 Dec to 3 Dec", "next week") and reason ("because …",
  "for my sister's wedding", "I have fever") from the message and asks only for what's missing,
  with one-click answers. Then a summary with the remaining balance and "Shall I send it to HR for
  approval?" (Yes / Change dates / Change reason / Cancel). Past dates, too-long requests and
  overlaps with existing leave are caught. Yes → pending request; HR approves or rejects on the HR
  Dashboard (reason shown) and the employee is notified, as before. Nothing is sent without a yes;
  a new question part-way cancels it. Migration 0012 (`leave_drafts`).
- `tests/test_leave_request.py` (34). Full suite 172 passed; `npm run build` clean.

### 2026-11-19 (late) — Plain emails with full decision details; realistic access requests
- **Emails read like normal emails** (`notify.py`): greeting, text, "Regards, Ampera HelpDesk", in
  the reader's normal email font. No coloured card, no header band, no "Open HelpDesk" button or
  link. Applies to every email (password reset codes too).
- **Decision emails are short and signed by the person who decided** (operator asked for no
  detail blocks): e.g. "Your request for write access to Jira has been declined. Reason: … Regards,
  Alex Admin, IT Administration, Ampera" or "Your annual leave from 28 Nov to 29 Nov 2026 (2 days)
  has been approved. … Regards, Hannah HR, HR Team, Ampera". The inbox shows "Alex Admin via Ampera
  HelpDesk"; other emails are signed "Ampera HelpDesk".
- **No more "Finance System" access requests**: demo data now has Emma → Jira (write, pending),
  Aiden → Zendesk (write, pending), Priya → Power BI (read, approved), Aiden → AWS Console (admin,
  declined). Starter questions, the evaluation question (migration `0011`), the graph test and the
  demo script use Jira / GitHub. Atlas keeps tool names as written ("Jira", not "Jira System") and
  in mock mode records the person's own words as the reason.
- Checked: my changes' tests pass; the only failing test is the in-progress password-reset one
  (`test_c_reset_password_asks_first_and_changes_nothing_yet`, from another session's work).

### 2026-11-19 (late night) — Password help for company accounts (assistant + IT support)
- **Company accounts** (`mock_apis/company_accounts.py`, migration 0010): **Windows / VPN login**
  (the company sign-in, which is also the HelpDesk sign-in: `users.password_hash`), **Email
  (Outlook)**, **Payroll portal**, **HR portal** (`company_accounts` table, rows made on first use).
- **"I forgot my password"** (any role; also "forgot my mail password", "reset my VPN password",
  "change my payroll password", "my password expired") goes straight to **Atlas** on the IT side,
  decided by a word check (`agents/password_reset.py`), not a model guess. If the message doesn't
  name the account, Atlas asks with buttons. Then Atlas **explains the steps and asks** ("Shall I
  start?"); nothing happens on No.
- On Yes, a **6-digit code is emailed** (never a phone): to the **work email**, or to the
  **personal email** on file when the forgotten password is the work email's own (that mailbox
  can't be opened). No personal email → Atlas offers an IT support ticket instead. Code valid 10 min,
  3 tries, "Resend code" (max 3) / "Cancel"; only an HMAC is stored. A new question part-way cancels.
- **Right code** → a real temporary password for that account, shown once, valid 15 minutes, must
  be changed at its next sign-in. For Windows / VPN that's this HelpDesk too: signing in with it
  gives a limited 30-minute session that only reaches **Choose a new password** (`/change-password`).
- **3 wrong codes** → reset blocked (all accounts), nothing changed, **Tess opens a high-priority IT
  ticket**. On password tickets IT support picks the account, ticks "I've confirmed this is really …"
  and **issues a temporary password** (shown once, never stored on the ticket); the block lifts.
- **New Password Resets page** (IT support + admin, `/app/password-resets`, `routers/it_accounts.py`):
  find anyone, see each account's state, reset any account after confirming identity, and record the
  person's personal email. This is the route for people who can't sign in at all. Nobody resets
  their own accounts there.
- Every step is audited; the person gets a security notification. Codes and temporary passwords
  never reach chat history, agent events or traces. Chat turns that hit an error now end their
  stream instead of hanging. `reset-demo` restores demo passwords and gives the cast personal emails
  (`<name>.home@example.com`). 57 tests in `tests/test_password_reset.py`; `npm run build` clean.

### 2026-11-19 (night) — Small, readable demo data everywhere
- **One hand-written demo set** (`seed/generators/demo_data.py`, `poetry run reset-demo`, also run by
  `poetry run seed`, the admin reset endpoint, and at the end of every test run) replaces all the
  random mock data. People: **Emma Employee** (main demo employee), Priya Sharma, Aiden Ramirez,
  Ivan IT, Hannah HR, Alex Admin (was 48 people). History: ~27 conversations over two weeks, each a
  readable chat with its agent steps, rating and learning decision (was 4,930 runs / 12,219 events /
  3,338 ratings). 11 tickets (TCK-1000…1010: 8 IT, 3 HR) each linked to its chat; 4 leave requests,
  4 access requests, 1 private HR case, 16 notifications, 14 audit entries — all matching the chats.
  Kept: knowledge base, golden questions, 2 newest evaluation runs; the strategy learner's state is
  rebuilt from the new history. Old random generators removed (`ops.py` keeps only the sample
  questions `simulate-feedback` uses); `it_demo.py` / `reset-it-demo` folded into `reset-demo`.
- **Readability fixes**: employee Overview shows statuses in words ("in progress", "waiting on you")
  and lists a chat that became a ticket once; the assistant side panel does the same; Costs labels
  each specialist in words, keeps privacy-blocked chats in their own row ("Blocked by the privacy
  guard") and uses enough decimals on the axis; Audit Log shows "leave request", not "leave_request".
- `poetry run dev` now gives a reload 3 seconds to finish open chat streams (a reload otherwise
  waited forever for browser tabs with an open chat, hanging the backend).
- DB dump from before: `backups/db-before-demo-reset-*.dump`. pytest 81 passed, tsc clean.

### 2026-11-19 (latest) — IT support can ask for their own help too
- IT support has everyday needs like any employee, so they get **Ask the Assistant** (leave
  balance, apply for leave, pay and policy questions; it raises a ticket for HR / an admin when it
  can't help) and **Talk to HR** (private matters) back. Their assistant view has its own starter
  questions and a side panel that keeps "Your IT work" (link to the queue) apart from "Your own
  requests". Still no Approvals or admin pages for IT support.
- Tickets: IT support also see tickets they raised themselves ("My own requests" filter,
  `GET /api/tickets?scope=own`); their Overview queue stays IT / General only.
- Contacting people uses the existing channels (operator's choice): the assistant / tickets for
  HR and admin, Talk to HR for private matters, ticket replies for employees. No new messaging page.
- Checked: pytest 81 passed, tsc clean, live in Chrome as Ivan (assistant answered his real leave
  balance; Talk to HR opens; Approvals still sends him to Overview), axe: no violations.

### 2026-11-19 (later) — IT support only works IT tickets; small demo data
- **One IT support person**, Ivan IT (`ivan.it@acme.test`). Migration `0008_it_support_tickets_only.sql`
  turns the 2 other IT support accounts from 0007 back into employees (old department and title).
  Every IT / General ticket and its notifications go to Ivan.
- **IT support sees only Overview and Tickets.** No Ask the Assistant, Talk to HR or Approvals
  (sidebar, a route guard in `RequireAuth.tsx`, and the backend: chat stream, HR case creation and
  analytics/costs/bandit refuse `it_support`). IT support only sees IT / General tickets.
- **Access requests are approved by an admin** (`directory.pick_access_approver`, approvals router).
- **On a ticket, IT support can only talk to the employee or ask an admin** (`/consult` accepts
  `admin` only; "move to HR" / `/transfer` removed). Admins see "Asked for your help" on their
  Overview and an "Asked for my help" filter on Tickets. HR is no longer asked about IT tickets.
- **New IT support Overview**: a "Next up" banner (the one ticket to work on now: overdue, then most
  urgent, then oldest) and the queue by stage (New / Working on / Waiting on employee / Waiting on
  admin / Solved).
- **Data**: the 125 random IT tickets are replaced by 8 hand-made ones (`seed/generators/it_demo.py`,
  `poetry run reset-it-demo`, also run by `poetry run seed`): 2 new, 2 in progress (1 overdue),
  1 waiting on the employee, 1 waiting on an admin, 2 resolved. Pending access requests trimmed to
  4 (ones from long-gone chats removed). 31 leftover "bonus was wrongly calculated" test tickets
  removed, and `test_e_unanswerable_question_creates_ticket` now deletes its ticket. Fresh seeds
  make 1 IT support user, 90 HR history tickets and ~4 pending access requests. DB dump from before:
  `backups/db-before-it-cleanup-*.dump`.
- Checked: pytest 81 passed, tsc clean, Chrome: Ivan's sidebar is Overview + Tickets and
  /app/approvals, /app/assistant, /app/hr-support, /app/control-room all send him back to Overview;
  no console errors; axe: no violations.

### 2026-11-19 — The manager role is replaced by IT support, who take over tickets the AI can't solve
- **Roles** (migration `0007_it_support_role.sql`): `employee | it_support | hr | admin`. Nothing was
  deleted: Mark Manager became **Ivan IT** (`ivan.it@acme.test`, `Demo@1234`, the IT support demo
  login); the next 2 managers became IT support staff; the other 3 became employees (titles kept).
  Pending access requests moved to Ivan; unfinished IT tickets were shared out between IT support,
  HR tickets between HR. A database dump from before the change is in `backups/`.
- **Auto-assignment** (`agents/ticketing.py`): Tess gives each new ticket to the least busy person in
  the owning team (IT / General → IT support, HR → HR), notifies them, and tells the employee who has
  it in the chat reply.
- **Tickets API** (`routers/tickets.py`): IT support sees IT + General tickets, their own, anything
  assigned to them, and anything another team asked IT about. New: `POST /{id}/claim` (take it),
  `POST /{id}/messages` (`reply` / `question` → waits on the employee / `internal` staff-only note;
  employees reply, and replying to a resolved ticket reopens it), `POST /{id}/consult` + `POST
  /{id}/consults/{cid}/answer` (ask HR / IT support / admin for help; staff only, the employee never
  sees it), `POST /{id}/transfer` (move IT ↔ HR, re-assigned there), `GET /consults`, `GET /staff`.
  Resolving needs a note of what fixed it, which the employee is sent. Lists show a response-time
  target per priority (urgent 4h, high 8h, medium 24h, low 72h) and whether it's overdue. New columns
  `tickets.waiting_on`, `tickets.resolution`, `ticket_events.author_id/visibility`, table
  `ticket_consults`.
- **Approvals**: access requests go to the IT support person with the fewest pending; any IT support
  person or an admin can decide them. Analytics / costs / bandit endpoints: `it_support` replaces
  `manager`. IT support can open an agent run only when it belongs to a ticket they can see.
- **Removed**: the manager-only Team page and `/api/team`.
- **Frontend**: Tickets page rebuilt as a workspace (quick views: mine / unassigned / asked my team /
  overdue; what the AI already tried; take, reply, ask, internal note, ask another team, move,
  resolve; `?ticket=<id>` deep links used by notifications). IT support Overview (my queue overdue
  first, unassigned with "Take it", access requests with one-click Approve); HR Overview shows
  questions from other teams. Ask the Assistant has an IT support view and side panel. Login page
  lists Ivan.
- Checked: `pytest` 81 passed (new IT support workflow tests in `tests/test_ticket_visibility.py`),
  `tsc` clean, the full take → ask employee → ask HR → resolve → employee notified flow run live in
  Chrome as Ivan, Emma and Hannah with no console errors, axe: no violations on the changed pages.

### 2026-11-19 — Manager, HR and admin each get their own Overview and Tickets
- Changed (`pages/dashboard/Overview.tsx`, `components/dashboard/RoleOverviews.tsx`): each role has
  its own Overview layout, not the same banner + tiles + stat row. **Employee**: unchanged (welcome
  banner, self-service shortcuts, own activity). **Manager** ("Your team"): approval inbox with
  one-click Approve beside a team roster sorted by who has open tickets. **HR** ("HR work queue"):
  three columns — leave to approve (one-click Approve), private cases (urgent first, number and
  status only), HR tickets oldest first ("Start working on it" sets in_progress) — plus "Who's off
  soon". **Admin** ("System health"): a tile per AI agent (steps, latency, errors in 24h) and the
  latest audit activity, above the company-wide stats and chart. Declining always opens the full
  page, since it needs a reason. Only employees get the navy welcome banner (`DashboardHeader hero`).
- Changed (`routers/tickets.py`): tickets are scoped per role (list, detail and update): employee →
  own; manager → own + direct reports; HR → HR tickets + own; admin → all. The Tickets page
  wording follows the role. Tests: `tests/test_ticket_visibility.py`.

### 2026-11-19 — Each browser tab keeps its own role
- Fixed (`frontend/src/store/authStore.ts`): the login was one shared localStorage entry, so with
  employee / manager / HR in separate tabs, the last login won and refreshing the employee tab
  opened the HR panel. Each tab now keeps its own session in sessionStorage (survives refresh).
  A new tab starts from the most recent login (`helpdesk.auth.last`); signing out in one tab
  doesn't sign out the others.

### 2026-11-19 — Vague questions get a clarifying question instead of a guess
- Added (`agents/clarify.py`): "I have an issue with the laptop" (a subject but no symptom) no
  longer gets the top-scoring article (e.g. blue screen steps). Iris/Hana ask what's happening and
  offer one-click options (`suggestions` on the `final` event); no yes/no gate, no feedback stars.
  A plain word check, so it behaves the same in LLM_MOCK_MODE. Covers laptop, Wi-Fi, email,
  printer, MFA, account, VPN, Remote Desktop, software, leave, pay, benefits, tax.
- The run ends with outcome `needs_clarification`; `routers/chat.py` then answers the next message
  as "<original question>: <reply>" (and never asks twice in a row), unless the reply names a
  different subject, which is treated as a new question.
- Wordier vague questions ("I have an issue with my laptop can you please check what it is") are
  caught too: more filler words, and the supervisor's JSON now has a `vague` flag (real-LLM mode
  only, no extra call). Vague with no known subject → a general "tell me more" question.
- Vague questions skip Atlas even if the supervisor reads them as a request ("i want a leave" is
  still a request: "want"/"need" make a message specific).
- Real-LLM mode: `.env` now has `LLM_MOCK_MODE=false` and `GROQ_SUPERVISOR_MODEL=openai/gpt-oss-20b`
  (`llama-3.1-8b-instant` returns 404 for this Groq key). Without `GEMINI_API_KEY`, answers go
  straight to Groq instead of retrying Gemini first. The answer prompt no longer leaks "the
  excerpts you provided". Tests force mock mode in `tests/conftest.py`.

### 2026-11-19 — Requests get a clean reply; new questions aren't mistaken for yes/no
- Changed (`agents/graph.py`): requests to DO something (leave, password reset, unlock, access)
  go straight from the supervisor to Atlas, without a policy answer in front, and a completed
  action finishes without "Did this solve your problem?". If Atlas can't tell what to do, the
  knowledge agent answers it as a question.
- Fixed (`routers/chat.py`): while a yes/no question is open, a message that isn't a yes/no
  ("how can I put leave") closes it (outcome `moved_on`, no ticket) and is answered as a new question.

### 2026-11-19 — Email only for important notifications (each person can choose)
- Changed: the bell always gets every notification, but email follows each person's choice
  (`users.email_notifications`, migration `0006`; `GET/PUT /api/notifications/preferences`; "Also
  email me" at the bottom of the bell panel): **Important only** (default), **Everything**, **Never**.
- Important = decisions on your own leave/access requests, HR replies / "needs your reply" /
  resolved / closed on your case, and urgent new HR cases. Routine items (new leave request in
  HR's queue, new access request for a manager, normal new case, employee replies, "HR is handling
  your case") stay in the bell unless the person picks Everything.
- Fixed: "I want a leave", "I need 2 days off", "can I take sick leave tomorrow" now book a leave
  request in mock mode (they were answered as policy questions). Tests never send real email
  (`tests/conftest.py`).

### 2026-11-19 — Notifications and email; leave now needs HR approval
- Changed: leave requested through the Assistant is saved as **pending** and goes to HR (it was
  auto-approved). The balance is only deducted when HR approves on the HR Dashboard
  (`mock_apis/hr_system.py`, `agents/action.py`).
- Added: `app/notify.py` + migration `0005_notifications.sql` + `GET/POST /api/notifications`.
  Every notification appears in a new bell in the top bar (`components/NotificationBell.tsx`, all
  roles, checks every 20 s) and is also emailed when SMTP is configured (`SMTP_*`,
  `EMAIL_REDIRECT_ALL_TO`, `APP_PUBLIC_URL` in `.env`; without them, in-app only).
- Who is told what: HR on a new leave request; the employee when HR approves/rejects (with the
  note or reason); the manager on a new access request; the employee when it's decided; HR (the
  assigned person, else the whole team) on a new private case or employee reply; the employee
  when HR replies, changes status or takes the case. Decisions with a 5-second Undo are only
  announced once the window closes and only if not undone.
- HR case notifications and emails never contain the case text or the reporter's name (only the
  number and category) and link straight to the case (`?case=<id>` on Private Cases / Talk to HR).
- "Talk to HR" is now only in the employee and manager sidebars; HR is redirected to Private
  Cases and admins to Overview. The anonymous checkbox asks the person to name who is involved.

### 2026-11-19 — No white flash in dark mode
- Fixed: `frontend/index.html` applies the saved Accessibility settings (theme, text size,
  contrast, font, spacing, motion) in an inline script before the first paint, with a dark page
  colour, so pages and refreshes open dark immediately instead of flashing white while the app
  loads. Verified with the app bundle blocked: Landing, Sign in, Overview, Assistant and Talk to HR
  all paint #1A1A1A from the start.

### 2026-11-19 — Dark mode is black/grey/white only; one accessibility setting everywhere
- Changed: dark theme (and dark High contrast) in `design/tokens.css` has no hues at all — no
  magenta, no navy: white buttons with near-black text, white links, grey icon chips, grey agent
  badges, greyscale chart series and status colours (badges keep their icons + words). The Ampera
  logo shows as a white mark (`Logo.module.css`) and the landing orbit switches to a grey palette
  (`three/HeroOrbit.tsx`, follows `<html data-theme>`).
- Changed: `store/uiStore.ts` — accessibility settings are one browser-wide choice instead of per
  signed-in account: a change on the landing page applies on sign-in, in the portal and after
  sign-out, and other open tabs update instantly (`storage` event). Old per-account settings are
  read once as a fallback.
- Verified in Chrome (Dark, signed in through the real form as HR): Landing, Sign in, Overview,
  Assistant (with an answer), HR Dashboard, Talk to HR, Private Cases, Company Policies — 0 coloured
  elements, 0 coloured screenshot pixels (LCD font smoothing off), axe WCAG 2.2 AA 0 violations;
  second tab followed Light/Dark changes; still Dark after sign-out.

### 2026-11-19 — Dark mode is dark grey everywhere; bigger text sizes; settings survive sign-in
- Changed: `design/tokens.css` dark theme. The whole app (page, sidebar, landing hero, Overview
  banner, cards, inputs, panels) is now soft dark grey (#1A1A1A page, #262626 cards, #202020
  sidebar) instead of pure black with bright navy blocks. Near-white text; every text pair is
  >= 7:1 except magenta links (5.5:1) and magenta-on-chip (4.7:1). High contrast (dark) keeps pure black.
- Changed: text sizes Large = 125% (20px), Extra large = 150% (24px), up from 19px/22px.
- Fixed: `store/uiStore.ts` — choosing Dark/Extra large on the landing or sign-in page and then
  signing in used to load that account's older saved settings (often Light). Settings changed
  while signed out now carry into the account.
- Verified: Dark + Extra large on Landing, Overview, Assistant, Tickets, Talk to HR, signed in
  through the real form: axe WCAG 2.2 AA 0 violations, no sideways scrolling.

### 2026-11-19 — Private "Talk to HR" channel and HR-only Private Cases
- Added: confidential HR cases for complaints, conflicts between colleagues, concerns about a
  manager, harassment, discrimination, misconduct, personal/wellbeing and safety matters. Migration
  `0004_hr_cases.sql` (`hr_cases`, `hr_case_messages`), router `app/routers/hr_cases.py`.
  Visible ONLY to the employee who raised the case and to `hr` users — managers and admins get 403
  on the list and 404 on any case. Optional anonymous mode (HR sees "Anonymous employee"). Safety
  cases are always urgent. Case content is never written to `audit_log`, chat `messages`,
  `agent_runs` or `agent_events`; the case thread is its own history.
- Chat: `app/agents/hr_confidential.py` spots these matters (deterministic regex, no LLM) and
  `routers/chat.py` answers them before any agent runs — a caring reply, no run, and only a
  placeholder stored in chat history — with a "Talk to HR privately" card that pre-fills the form
  (router state, never the URL). Ordinary questions ("report a phishing email", "bereavement leave
  policy", "leave for personal reasons") still go to the agents.
- Frontend: "Talk to HR" page for every role (direct HR contact, private case form, own cases with a
  private thread) and HR-only "Private Cases" page (urgent/waiting first, assign to me, reply,
  status + outcome). New settings `HR_CONTACT_EMAIL`, `HR_CONTACT_PHONE`, `HR_CONTACT_HOURS`.
- Verified: 8 new backend tests (access rules, anonymity, status flow, chat never stores the
  message); end-to-end in Chrome across all four roles; axe WCAG 2.2 AA clean on both new pages.

### 2026-11-18 — Each AI agent has its own icon badge, everywhere
- Changed: `components/ui/AgentAvatar.tsx` — agents keep their names but no longer show a letter.
  Each is a rounded-square badge (people stay round) in a navy→magenta gradient with its own white
  icon — Gus shield, Sage network, Iris laptop-with-cog, Hana person-with-book, Atlas lightning
  bolt, Tess ticket, Finn thumbs-up — plus a small robot "AI" badge (28px and up). New tokens
  `--agent-chip-*` / `--agent-badge-*` for light, dark and both high-contrast modes.
- Added the badge wherever an agent appears: landing "Meet the AI agents" (with an "AI agent" pill),
  Assistant (empty state, answer header "· AI agent", routing strip), the agent activity panel
  (now "What the AI agents are doing"), Control Room (status cards, live feed, recent conversations
  — stored route IT/HR/OTHER mapped to Iris/Hana/Sage — and replay), and the ticket's conversation
  history (raw keys like `it_support` replaced with names). `isAgentKey()` moved to `design/agents.ts`.
- Wording: landing says "AI agents" instead of "helpers" (nav, stat card, step 2, section title).
- Verified live: axe WCAG 2.2 AA clean on Landing, Assistant (light + dark, with a real question),
  Control Room (light + dark), Tickets; 0 console errors; `tsc` clean.

### 2026-11-18 — Campus Hire colours (navy + magenta), new landing page with 3D orbit, wheelchair button
- Changed: the whole app now uses the same colours as the Ampera Campus Hire portal (sampled pixel
  by pixel from its screenshot), replacing the lavender-only palette: navy #0F1D66 sidebar with a
  #2D3778 active pill and #BCBED0 quiet text; navy #000F5C banners; magenta #9C369A buttons, links,
  user chat bubbles, icon chips on #F7EDF7; #FCFCFC page with a faint haze, white cards, #050505
  text. Dark = black page with the same navy sidebar/banners and magenta lifted to #D77BD5. High
  contrast (light and dark) updated to match. New tokens: `--navy*`, `--sidebar-*`, `--banner-*`,
  `--page-haze`.
- Added: Overview opens with a navy welcome banner (date line, greeting, "Ask the Assistant").
  White focus ring on navy surfaces (`[data-on-navy]`, sidebar).
- Changed: the Accessibility button is now a round magenta button showing only the wheelchair
  symbol (accessible name "Accessibility settings" via aria-label).
- Changed: landing page redesigned (the earlier robot/desk 3D scene and a chat-preview card in the hero
  were both tried and removed at the operator's request): navy hero banner with the promise on the
  left and the 3D orbit on the right, four Campus Hire-style stat cards, how it works, features,
  helpers, navy "Ready to try it?" banner. Header has section links (hidden under 760px so it stays short).
- Added: a new 3D animation in the landing hero (`src/three/HeroOrbit.tsx`, one lazy-loaded canvas):
  a slowly turning dotted globe in the banner's right-hand column, three orbit rings around it with
  seven glowing dots (one per helper), drifting specks and a gentle mouse-follow tilt. It is centred
  on its column wherever the layout puts it (measured with a ResizeObserver; under the text on phones), aria-hidden,
  paused when the tab is hidden, frozen to one still frame under "Stop animations"/reduce motion
  (verified), and hides itself if WebGL fails. Colours: lavender #BCBED0, magenta #D77BD5, white.
- Changed: landing page is full screen width with only a small side margin (no 1200px column).
- Verified live (Chrome, port 5174): axe clean on all 11 admin pages in light and dark, and the full
  WCAG 2.2 AA + best-practice axe set clean on Landing light, dark and phone width (390px, no
  sideways scroll); 0 console errors; `tsc` clean.

### 2026-11-18 — Official Ampera colours everywhere; dark = black + brand purple; official logo
- Checked against the live site's CSS: the real palette is #8175B3 (theme), #7C70AF, #5E5490,
  #493F7B, tints #E4E1EE / #BEBAD6, text #303030, on white. The blues, pinks, oranges, teals and
  yellows that had crept in (seven agent colours, info blue, chart colours, violet/teal tints) were
  NOT brand colours and are removed. The app now uses only brand purples, black/white/greys and a
  single red for errors; status badges rely on icon + words.
- Changed: light theme = the site (white page, purple headings, purple pill for the active menu item,
  #E4E1EE bands, #7C70AF borders). Dark theme = the site's own accessibility dark mode (pure black,
  white text) with the purples lifted for contrast (`--accent-primary` #9C91CC from #8175B3).
  All seven agents share one brand colour (name + initial identify them). Reinforcement Lab's three
  lines use brand shades plus different dash patterns (`--series-*`).
- Added: the official Ampera logo (`src/assets/ampera-logo.png`) and favicon (`public/favicon.png`),
  both from amperadei.com, replacing the placeholder SVG mark/favicon; `theme-color` meta for
  light/dark; `--heading` token.
- Fixed: Overview chart's y-axis label no longer overlaps the numbers.
- Verified live (Chrome): a script scanned every rendered colour on Landing, Sign-in and all dashboard
  pages for all 4 roles in light, dark and both high-contrast modes — 0 off-brand colours, 0 axe
  colour-contrast violations, 0 console errors; `npx tsc -b --noEmit` clean.

### 2026-11-18 — Appearance choice: Light / Dark / Match my device (per signed-in person)
- Added: "Appearance" in the Accessibility panel — Light (default), Dark, or "Match my device"
  (follows the OS setting live). Dark has its own full token set in `design/tokens.css`
  (`html[data-theme="dark"]`), and High contrast now has a dark variant (white on black) as well as
  the existing light one, so the two settings combine.
- Changed: settings are now saved per signed-in person (`store/uiStore.ts`): signing in applies
  that person's own saved settings (first sign-in keeps what the browser was using), signing out
  returns to the browser's general settings. Previously one set of settings per browser.
- Changed: hard-coded colours replaced by theme tokens so they follow the theme — chart axes,
  tooltips, gradients and strokes (Overview, Costs, Evaluation, HR Insights, Reinforcement Lab,
  StatCard sparkline), the user's chat bubble, logo mark, skip link, sidebar avatar, agent names
  (now `var(--agent-*)`) and `AgentAvatar`.
- Verified live (Chrome + axe): 0 colour-contrast violations in dark on Landing and every admin
  page, and in dark + high contrast; per-person save/restore across Emma/Mark/Emma; "Match my
  device" follows the OS both ways; zero console errors; `npx tsc -b --noEmit` clean.

### 2026-11-17 — Stage 1: Ampera brand, plain UI, accessibility (no functionality changed)
- Changed: fonts and colours now match amperadei.com — Montserrat everywhere; purple #7C70AF with
  its deeper shades #5E5490 / #493F7B (used for text and buttons, since #7C70AF alone is only 4.4:1
  on white) and tint #E4E1EE, on white with #303030 text. `design/tokens.css`, `global.css`.
- Removed: all 3D (Three.js scenes, robot mascots, particle hero) — replaced with a normal
  website layout and flat `AgentAvatar` circles. The Assistant's "workroom" is now a plain list of
  the 7 helpers with Working/Done/Waiting text plus the same step-by-step log, still driven by the
  real SSE events. Landing page rebuilt as a standard page (header, hero, how it works, features).
- Added: Accessibility panel on every page (landing, sign-in, dashboard): text size (3 levels),
  high contrast, easy-to-read font (OpenDyslexic), extra spacing, stop animations; saved per
  browser (`store/uiStore.ts`). Replaces the old "Reduce motion" toggle.
- Added: skip link, labelled landmarks, per-page tab titles, focus moved to the page on navigation,
  visible focus ring, 44px controls, labelled form fields, dialog focus trap + Esc, status text
  next to every colour, screen-reader announcements for assistant answers, hidden data tables
  behind every chart, keyboard-reachable ticket rows.
- Changed: plain-language labels — "HR Dashboard", "Company Policies", "Ask the Assistant",
  "Questions asked", "Solved by the Assistant". Routes and backend unchanged.
- Verified: axe-core (WCAG 2.0/2.1/2.2 A+AA + best-practice) = 0 violations on every page for
  all four roles, in default, high-contrast, extra-large-text and easy-to-read-font modes; no
  sideways scroll at 390px wide; HR approve dialog, Assistant chat and sign-out tested end to end.
- Note: `three`, `@react-three/*`, `gsap` and the old font packages are no longer imported and can
  be removed from `frontend/package.json` (`npm uninstall`).

### 2026-11-04 — 6-step overhaul: animation, mascot states, confirm-before-ticket chat, dashboard
### redesign, approvals safety, plain-English UI

Operator feedback on the first build: 3D/animation wasn't visibly working, the mascot was a
single static pose, the chatbot fired tickets automatically, the dashboard looked too plain for
an HR audience, approvals could be decided too easily, and some labels were jargon. Plan written
and approved before implementation (`~/.claude/plans/vivid-drifting-boole.md`, not checked into
the repo). All 6 steps verified: `poetry run pytest -q` → 25/25, `npx tsc -b --noEmit`/
`npm run build` clean, `LLM_MOCK_MODE=true` and `.env` untouched throughout.

**Step 1 — Animation.** Every dashboard page (`Approvals`, `AuditLog`, `ControlRoom`, `Costs`,
`Evaluation`, `HrInsights`, `KnowledgeBase`, `Overview`, `ReinforcementLab`, `Team`, `Tickets`)
had zero animation before this — now wrapped in a new `PageTransition` component and
`staggerContainer`/`fadeUp` motion (cards fade/stagger in on load), with `liftOnHover`/
`glowOnHover` CSS utilities on interactive cards. New `useCountUp` hook (used by Step 4).
`Scene.tsx`'s render loop now also drops to `"demand"` under the reduce-motion toggle, not just
when the tab is hidden. *See it:* open any dashboard page — cards animate in; toggle "Reduce
motion" in the sidebar and reload — everything is instant with no animation.

**Step 2 — One robot mascot everywhere.** `RoboCompanion` gained a real state machine — `idle`
(float/bob), `waving` (greeting), `thinking` (head-tilt, eye-scan), `working` (holographic
panel), `success` (jump + green flash), `blocked` (shield) — all still respecting reduce-motion.
New `AgentMascot` wrapper centralizes a per-agent accent-color map and is now used on Landing,
Login (new greeting robot), the AI Assistant's onboarding state (state driven by the live chat
lifecycle), the small panel inside `AgentActivityPanel`, and Approvals (flashes success/blocked
after a decision). *See it:* open Login — the robot waves then settles to idle; open AI
Assistant and ask a question — the mascot shows "thinking" then "working" while the answer is
built, then a brief "success" flash when resolved.

**Step 3 — The chatbot no longer auto-creates tickets (highest-risk change).** Old behavior: a
low-confidence answer created a ticket in the same turn, with no user input. New behavior: (1)
try to resolve from the knowledge base — mock-mode answers are now richer, formatting multi-line
source content as numbered steps and synthesizing from the top 2 chunks when their scores are
close, always citing sources; (2) show the answer and ask "Did this solve your problem?"; (3)
only on an explicit "no" (or a genuine no-match case) does it ask "Would you like me to open a
support ticket?"; (4) only an explicit "yes" to that creates the ticket. Implemented as two new
LangGraph nodes, `confirm_resolution`/`offer_ticket` (`backend/app/agents/graph.py`), reusing the
same `NodeInterrupt`+`MemorySaver` pause/resume mechanism the existing manager-approval flow
already proved out, plus a new `agent_runs` status (`awaiting_user_confirmation`, migration
`0002_confirmation_status.sql`) and a new SSE event type (`confirmation_required`). The
AI Assistant UI shows the answer plus Yes/No quick-reply buttons. Backend tests rewritten for the
new multi-turn flow (`backend/tests/test_agents_graph.py`), including a new test asserting no
ticket is ever created without an explicit "yes". *See it:* ask the AI Assistant a confident IT
question, click "No" when asked if it solved your problem — you'll get a ticket *offer*, not an
immediate ticket; click "Yes" on that offer and the ticket is created. Ask something with no
good match and it skips straight to the ticket offer.

**Step 4 — Dashboard redesign.** New shared `components/ui/StatCard` (count-up animated numbers,
optional sparkline, gradient-glass styling) replaces four independently-duplicated stat-card
implementations (`Overview`, `HrInsights`, `Costs`, `ReinforcementLab`). New
`components/dashboard/DashboardHeader` (time-of-day greeting + waving mascot) replaces the plain
`<h1>+<p>` intro on every page except Approvals, which already had its own bespoke
decision-aware header. Every recharts chart (`Overview`, `Costs`, `ReinforcementLab`,
`HrInsights`, `Evaluation`) gained a legend and proper axis unit labels it was missing; HR
Insights' hand-rolled leave-utilization `<div>` progress bar is now a real chart.
*See it:* open Overview/Costs/ReinforcementLab — KPI numbers count up on load, charts have
legends and labeled axes.

**Step 5 — Approvals safety.** Rejecting an access request or leave request now requires a
written reason (blocked both in the UI and server-side, including if the "confirm" button were
bypassed via devtools). A 5-second "Undo" toast follows every approve/reject decision on both
Approvals and HR Insights' leave decisions — undo reverts the decision record itself, not an
already-resumed agent run (that run has already continued by the time undo could fire; fully
unwinding a completed LangGraph run was explicitly out of scope for a 5-second window — see
`docs/06_DECISIONS.md`). New migration `0003_leave_request_undo.sql` adds a `decided_at` column
to `leave_requests` to check the window. *See it:* on Approvals, click Reject and try to confirm
with an empty reason — blocked; fill in a reason and confirm — a 5-second "Undo" toast appears.

**Step 6 — Plain English.** Every page (all 11 dashboard pages + AI Assistant) now has a
dismissible "what is this page?" banner with real, page-specific copy, and every KPI/chart has an
`(i)` tooltip (keyboard-accessible, not hover-only) explaining it in plain words. Renamed visible
jargon without touching any backend field name: ReinforcementLab's "arm"/"UCB score"/"pulls" →
"strategy"/"confidence score"/"times used", raw snake_case strategy ids title-cased on screen,
Costs' "By route" → "By specialist", AuditLog's "Actor"/"Target" → "Who"/"What it affected", and
more (full list in the implementation notes). *See it:* open any dashboard page — a banner under
the header explains it; hover or tab to any KPI's (i) icon for a plain-English explanation.

---

### 2026-11-04 — Rebrand to Ampera Helpdesk: real logo/colors, a 3D robot, and real-use UX fixes
Three commits from the same live-feedback session, after Phase 12 had already closed out the
original build plan — operator-driven polish/rebrand work, not a numbered phase.

- **Rebrand** (`7d0dfe2`, `7e4b636`): renamed "Helpdesk AI Agents" → "Ampera Helpdesk" everywhere
  (page title, landing header, dashboard sidebar, API title). Replaced an initially-invented
  orange "robotics" palette with the *real* Ampera brand colors — purple `#7C70AF` and steel-blue
  `#BDCFD6` — extracted directly from amperadei.com's CSS (not guessed), propagated through
  `tokens.css` and every hardcoded hex duplicate (3D orbs, data pulses, particle field, dashboard
  charts). Pulled the real Ampera logo PNG from the live site into `src/assets/`, used in the
  landing header and dashboard sidebar next to a "Helpdesk" wordmark styled in the same brand
  purple and weight (an initial mismatched-color attempt was corrected after operator feedback).
- **New `src/three/RoboCompanion.tsx`** (`7e4b636`): a procedural low-poly robot (boxy head,
  glowing eyes, antenna, torso, arms) built from Three.js primitives, with a real idle animation
  loop (bob, sway, head-turn, eye-glow pulse) respecting `reduceMotion`. Placed in the Landing
  hero and the AI Assistant activity panel; a second instance added to the Assistant's empty-chat
  state (`a302dbc`). Found and fixed a real visibility bug: high `metalness` with no environment
  map rendered the body nearly invisible against the dark background (only the emissive eyes
  showed) — fixed by lowering metalness and adding a faint emissive tint.
- **Real bug fix** (`7d0dfe2`): `knowledge_agent.py`'s unresolved-answer branch was discarding
  real retrieved article content and showing only a generic "not confident" message even when
  relevant articles were found — reported live as "agents never solve anything, just raise
  tickets." Now shows the closest related material honestly flagged as uncertain, while still
  creating a ticket as a safety net.
- **New `src/components/ui/ConfirmModal.tsx`** (`a302dbc`): Approvals and HR Insights' leave
  decisions now require an explicit second confirmation click with a plain-English explanation
  of what the decision does, instead of firing immediately — reported live as "we can mistakenly
  approve/reject with one click."
- **AI Assistant suggested-question chips** (`a302dbc`): a row of clickable starter questions
  (VPN, Wi-Fi, password reset, leave balance, policy, access request) replaces the old plain-text
  placeholder when the chat is empty.
- **Tickets conversation view** (`a302dbc`): the detail panel can expand "View the conversation
  that created this ticket," showing the real agent event transcript (reusing the existing
  `GET /api/runs/{id}/events`) instead of only the single "Tess created this ticket" timeline
  entry — reported live as "while opening we need to show that conversation properly."
- Verified throughout: `poetry run pytest -q` (24/24), `poetry run eval` (57/70, no regression),
  `npx tsc -b --noEmit`/`npm run build`, and live browser screenshots after every change (an
  initial robot placement overlapped the hero text and was clipped in the narrow Assistant panel;
  both were caught and fixed via live screenshots before committing).
- Why no `docs/phases/PHASE_13.md`: this was reactive UX/branding feedback on the already-shipped
  app, not a new planned feature phase — tracked here and in `docs/06_DECISIONS.md` instead.
  **Known gap**: these three commits landed without updating `PROGRESS.md`/`HANDOFF.md` in the
  same step, breaking the project's own resume-protocol discipline — caught when the operator
  asked "are you updating everything?" and fixed in the next commit.

### 2026-11-04 — Fix: greeting handling and a missing IT keyword in the OTHER-route fallback
- Changed: `backend/app/agents/graph.py::node_other_reply` now replies with a short, friendly
  greeting (addressed by first name) for a plain "hello"/"hi"/"hey"/etc. instead of reusing the
  generic "I'm not totally sure how to help with..." clarifying template. `backend/app/agents/
  supervisor.py`'s `IT_KEYWORDS` grew `"computer"`/`"desktop"`/`"hardware"`.
- Why: live operator testing found "hello" got the same confusing non-answer as any other vague
  message, and "i have a problem with my computer" looped back into the identical clarifying
  question a second time (no keyword matched "computer") instead of routing to IT — both read as
  the assistant not actually listening. See `docs/06_DECISIONS.md` for the full reasoning and
  rejected alternatives.
- Verified: `poetry run pytest -q` 24/24 still passing, `poetry run eval` still 57/70 (no
  regression), and both fixes confirmed live in a real browser — "hello" now gets a real greeting,
  the computer complaint now routes to Iris (IT) and creates a real ticket when retrieval isn't
  confident, rather than repeating the clarifying question.

### 2026-11-03 — Phase 11: Evaluation and polish
- Added: `frontend/src/pages/dashboard/{ControlRoom,ReinforcementLab,Evaluation,Costs,
  AuditLog}.tsx` — the last five admin-only nav items, completing every item in
  `navItems.ts`. `GET /api/agents/runs` (`backend/app/routers/agents.py`), recent runs across
  every user, backing Control Room. `GET /api/eval/runs/{id}` (`backend/app/routers/eval.py`),
  one eval run's full per-question breakdown. `GET /api/admin/audit-log` +
  `.../audit-log/actions` (`backend/app/routers/admin.py`), the first read-back of the
  `audit_log` table populated since Phase 1. `frontend/src/api/sse.ts` grew `streamGetSSE`, a
  GET sibling of the existing POST-only `streamSSE`, for `GET /api/agents/live`'s always-on feed.
- Changed: `frontend/src/api/types.ts` (`AgentStatus`, `RunSummary`, `RunEventsResponse`,
  `LiveAgentEvent`, `BanditArm`/`BanditStats`, `EvalSummary`/`EvalRun`/`EvalResult`/
  `EvalRunDetail`, `CostsResponse`, `AuditLogEntry`), `frontend/src/routes.tsx` (5 new routes),
  `frontend/src/layouts/navItems.ts` (all 5 flipped to `implemented: true` — every nav item is
  now implemented).
- Fixed: a real bug found via live browser testing — `Costs.tsx`'s "By route" breakdown keyed
  rows by `r.route`, but the backend groups by the raw column (`NULL` vs. the literal string
  `'OTHER'`), so two distinct rows can both display as `"OTHER"` and collide on a value-based
  React key. Fixed with an index key, the same fix class as Phase 9's resumed-run duplicate-key
  bug. See `docs/phases/PHASE_11.md`.
- Verified: `npx tsc -b --noEmit`/`npm run build` succeed; `poetry run pytest -q` 24/24 (the
  pre-existing intermittent flake noted in Phase 10 did not trigger this run); full live,
  functional end-to-end tests as admin covering every new page's core flow, including Control
  Room's live feed genuinely streaming a second, concurrently-logged-in employee session's real
  chat turn in real time, a real synchronous 70-question evaluation run with full per-question
  drill-down, and confirming server-side role enforcement on every admin-only endpoint.
- Why: this was the last feature phase on the original checklist (Phase 10B was explicitly
  skipped by the operator) — these five pages give an admin real operational visibility into
  the live multi-agent system, the bandit's learning, eval quality, spend, and the audit trail,
  closing out the dashboard's full intended nav structure from `docs/00_PROJECT_OVERVIEW.md`.

### 2026-11-03 — Phase 10: Remaining dashboard pages
- Added: `backend/app/routers/{team,hr_insights}.py` (`GET /api/team`; `GET /api/hr/overview`,
  `GET`/`PATCH /api/hr/leave-requests`) — no endpoint for "my direct reports" or "company-wide
  leave posture" existed before this phase. `frontend/src/pages/dashboard/
  {Tickets,Approvals,Team,HrInsights,KnowledgeBase}.tsx` — the five remaining `/app/*` nav items
  that were "Soon" placeholders through Phase 9.
- Changed: `backend/app/main.py` (registered the two new routers), `frontend/src/api/types.ts`
  (`TicketDetail`/`TicketEvent`, `Approval`, `TeamMember`, `HrOverview`, `LeaveRequest`,
  `KbResult`/`KbArticle`/`KbArticleDetail`/`KbChunk`), `frontend/src/routes.tsx` (5 new routes),
  `frontend/src/layouts/navItems.ts` (all 5 flipped to `implemented: true`).
- Fixed: a real bug found via live end-to-end browser testing — Approvals' decide button called
  `PATCH /api/approvals/{id}/decide` by analogy with every other new page's decide/update action,
  but that Phase-4-era endpoint is a `POST`. `tsc`/`npm run build` and a static screenshot both
  looked correct; only clicking "Approve" live surfaced the real `405`. Fixed by switching to
  `apiPost`. See `docs/phases/PHASE_10.md`.
- Verified: `npx tsc -b --noEmit`/`npm run build` succeed; `poetry run pytest -q` 24/25 (one
  pre-existing, unrelated intermittent failure, confirmed present on the clean Phase 9 tree via
  `git stash`); full live, functional end-to-end tests across all 4 demo roles (Chrome +
  playwright-core driving real clicks) covering every new page's core flow, including a live
  ticket status change, a live approval decide, a live leave-request decide, and confirming an
  employee hitting `/app/team` directly gets the backend's real `403`.
- Why: these were the last "Soon" dashboard placeholders a staff user would actually click
  during a demo. Team and HR Insights needed real backend endpoints built from scratch rather
  than placeholder UI, in keeping with `CLAUDE.md`'s "no placeholders" rule.

### 2026-11-03 — Phase 9: AI Assistant page (centerpiece)
- Added: `frontend/src/api/sse.ts` (manual SSE client for `POST /api/chat/stream`),
  `frontend/src/pages/dashboard/Assistant.tsx` (the real chat UI), `frontend/src/components/
  chat/{AgentActivityPanel,FeedbackWidget}.tsx` (Phase 5's 3D primitives wired to live SSE
  events for the first time).
- Changed: `frontend/src/api/types.ts` (full `ChatEvent` discriminated union, `Conversation`,
  `FeedbackResponse`), `frontend/src/routes.tsx` (`/app/assistant`), `frontend/src/layouts/
  navItems.ts` (AI Assistant flipped to implemented).
- Fixed: 3 real bugs found via live end-to-end browser testing, not static screenshots — a `\r\n`
  vs `\n` SSE frame-parsing mismatch that silently dropped every single event (see
  `docs/06_DECISIONS.md`); two of seven 3D agent orbs clipped outside the activity panel's
  camera frustum; a duplicate-React-key warning on resumed `request_access` runs (correct
  backend re-emission, wrong frontend key choice).
- Verified: `npx tsc -b --noEmit`/`npm run build` succeed; live, functional end-to-end tests
  covering a grounded IT answer with real citations and feedback submission, the complete
  `request_access` pause → real cross-session manager approval → automatic resume flow over the
  same open SSE connection, and an HR question under Reduce-motion.
- Why: this is the product's actual demo centerpiece — the page a non-technical audience
  watches to see the multi-agent system work. Getting the real-time visualization genuinely
  wired to genuine backend events (not a canned animation) is the whole point of the project's
  "cinematic frontend driven only by real backend SSE events" framing in
  `docs/00_PROJECT_OVERVIEW.md`.

### 2026-11-03 — Phase 8: Dashboard shell and Overview
- Added: `frontend/src/layouts/DashboardLayout.tsx` + `.module.css` (responsive sidebar+topbar
  shell, the project's first CSS module/real `@media` breakpoint), `navItems.ts` (role-aware nav
  table with "Soon" placeholders for every unbuilt dashboard page), `frontend/src/pages/
  dashboard/Overview.tsx` (staff KPI cards + `recharts` 30-day chart; employee own-activity
  view).
- Changed: `frontend/src/routes.tsx` (`/app` → `DashboardLayout` → `overview` nested route),
  `frontend/src/api/types.ts` (added `Kpis`, `TimeseriesPoint`, `TicketSummary`,
  `ConversationSummary`).
- Deleted: `frontend/src/pages/AppPlaceholder.tsx` (fully superseded by the real shell).
- Fixed: a real `tsc` type error in `navItems.ts` — a hand-rolled `ComponentType<{size}>` prop
  type for nav icons didn't structurally match lucide-react's actual `LucideIcon` type; fixed by
  importing that type directly instead of re-deriving it.
- Verified: `npx tsc -b --noEmit`/`npm run build` succeed; a full live end-to-end test (real
  backend + frontend dev server, Chrome + playwright-core) confirmed correct role-filtered
  navigation and Overview content for all 4 demo roles, that disabled nav items are inert, that
  the sidebar collapses to a mobile drawer correctly, and correct rendering under Reduce-motion.
- Why: this is the shell every Phase 9-11 dashboard page renders inside, and the first page to
  prove the Phase 4 role boundaries (`analytics` 403s for employee) actually shape what the UI
  shows, not just what the API allows.

### 2026-11-03 — Phase 7: Login page
- Added: `frontend/src/pages/Login.tsx` (real form + demo-account quick-picker),
  `AppPlaceholder.tsx` (temporary post-login landing, Phase 8 replaces it),
  `frontend/src/components/RequireAuth.tsx` (route guard), `frontend/src/components/ui/
  TextField.tsx`.
- Changed: `frontend/src/routes.tsx` (`/login` → `Login`; `/app` wrapped in `RequireAuth` →
  `AppPlaceholder`), `frontend/src/App.tsx` (calls `authStore.refreshMe()` on mount).
- Deleted: `frontend/src/pages/LoginPlaceholder.tsx` (fully superseded by `Login.tsx`).
- Verified: `npx tsc -b --noEmit`/`npm run build` succeed; a full live end-to-end test (real
  backend + frontend dev server, Chrome + playwright-core) confirmed the route guard, manual
  login, the demo quick-picker, the per-role "lands on" redirect text, sign-out, the wrong-
  password error state, and correct rendering under Reduce-motion.
- Why: this is the first page that actually exercises the Phase 4 JWT auth endpoints and the
  Phase 5 `authStore` from a real UI, and it's the gate every Phase 8+ dashboard route sits
  behind via `RequireAuth`.

### 2026-11-03 — Phase 6: Landing page
- Added: `frontend/src/pages/Landing.tsx` (real cinematic landing page), `LoginPlaceholder.tsx`
  (temporary, Phase 7 replaces it), `frontend/src/components/Reveal.tsx` (scroll-reveal wrapper,
  reduced-motion-safe).
- Changed: `frontend/src/routes.tsx` (`/` → `Landing`, `/login` → `LoginPlaceholder`),
  `frontend/src/three/Scene.tsx` (added an opt-in `bloom` prop via
  `@react-three/postprocessing`).
- Deleted: `frontend/src/pages/PlaceholderHome.tsx` (fully superseded by `Landing.tsx`).
- Fixed: a real bug caught via screenshot — the hero section's headline/subtext/CTA went fully
  invisible with Reduce-motion toggled on, because child `motion.*` components with only a
  `variants` prop never resolve off their hidden state without an actively-animating parent.
  Fixed by branching the render tree instead of conditionally nulling motion props; full
  writeup in `docs/06_DECISIONS.md`.
- Verified: `npx tsc -b --noEmit` and `npm run build` both succeed. A browser tool (Chrome +
  an ad hoc `playwright-core` install) was available this phase — screenshotted every section in
  both default and reduced-motion states, confirmed the fix, and confirmed zero app-level
  console errors.
- Why: this is the project's first real page and the first phase with actual visual
  verification tooling, which is exactly how it caught a bug that `tsc`/`npm run build` alone
  (Phase 5's only available checks) could never have found — a useful case study for why
  Phase 5's "not verified visually" caveat mattered.

### 2026-11-03 — Phase 5: Frontend design system and 3D building blocks
- Added: `frontend/src/store/uiStore.ts` (reduce-motion + tab-visibility), `authStore.ts`
  (JWT + user, persisted).
- Added: `frontend/src/api/client.ts`, `types.ts`.
- Added: `frontend/src/three/Scene.tsx`, `AgentOrb.tsx`, `DataPulse.tsx`, `ParticleField.tsx`.
- Added: `frontend/src/components/ReduceMotionToggle.tsx`,
  `frontend/src/components/ui/{Button,Badge,Panel}.tsx`.
- Changed: `frontend/src/pages/PlaceholderHome.tsx` — now showcases every new building block
  alongside the existing health check.
- Verified: `npx tsc -b --noEmit` and `npm run build` both succeed; `npm run dev` boots cleanly;
  a live full-stack check confirmed `/api/health` resolves through the Vite proxy. Visual/FPS
  confirmation in an actual browser was **not** possible this session (no browser tool
  available) — flagged for the operator in `docs/phases/PHASE_05.md` and `HANDOFF.md`.
- Why: Phase 1 already shipped the design tokens themselves; Phase 5 is what turns those tokens
  into the reusable pieces (3D primitives, UI atoms, state stores, API client) that Phase 6's
  landing page and every page after it will assemble, rather than each page reinventing them.

### 2026-11-03 — Phase 4: Auth, API surface, bandit and analytics
- Added: `backend/app/routers/auth.py` (`POST /api/auth/login`/`logout`, `GET /api/auth/me`).
- Added: `backend/app/deps.py::ensure_self_or_roles` — shared "own it, or have an elevated role"
  check.
- Added: `backend/app/routers/{conversations,tickets,kb,analytics,agents,bandit,eval,admin,
  costs}.py`, `backend/app/eval/run_eval.py` (real golden-set runner through the live agent
  graph), `backend/app/bandit/simulator.py` (`poetry run simulate-feedback`, drives the live
  bandit), `backend/app/observability.py` (optional Langfuse hook, no-op by default).
- Added: `backend/tests/test_auth_api.py` — 12 new tests (login for all 4 roles, 403 role/
  ownership enforcement, bandit update via feedback, simulator learning curve).
- Changed: `backend/app/routers/{chat,approvals,feedback}.py` — removed `user_id`/`approver_id`
  body fields in favor of the JWT-authenticated identity; added 403s for cross-user/cross-role
  access.
- Changed: `backend/app/main.py` — wired all 10 new routers, added a Prometheus middleware +
  `GET /metrics`.
- Changed: `backend/app/seed/seed.py` — added `reset_and_reseed()` (admin "reset demo" backend).
- Changed: `backend/app/agents/events.py`, `app/agents/graph.py` — added the optional Langfuse
  trace hook (`trace_event`/`trace_run_start`/`trace_run_end`), inert unless both Langfuse keys
  are set.
- Verified: `poetry run pytest -q` → 24 passed; `poetry run simulate-feedback --n 40` and
  `poetry run eval` both run successfully against the live seeded DB; live HTTP smoke test
  covering login for all 4 roles, the full chat SSE flow, and the full `request_access`
  approval flow with real approver-identity enforcement. Full detail in
  `docs/phases/PHASE_04.md`.
- Why: this is the phase that makes the backend's role boundaries real — every endpoint built in
  Phases 1-3 was intentionally open; Phase 4 closes that gap before any frontend ships against
  it, and adds the analytics/bandit/cost surfaces the Phase 8+ dashboard pages will read from.

### 2026-11-03 — Phase 3: Agents, graph, mock APIs and events
- Added: `backend/app/agents/llm.py` (provider wrapper, retries, fallback, mock mode),
  `events.py` (SSE event builder + live-queue registry), `guard.py`, `supervisor.py`,
  `knowledge_agent.py` + `it_support.py`/`hr_policy.py`, `action.py`, `ticketing.py`,
  `feedback.py`, `graph.py` (LangGraph wiring + pause/resume), `runs_store.py`.
- Added: `backend/app/mock_apis/` (`directory.py`, `hr_system.py`, `it_system.py`,
  `approvals.py`), `backend/app/bandit/store.py`.
- Added: `backend/app/routers/chat.py` (`POST /api/chat/stream` SSE, `GET /api/runs/{id}/events`),
  `approvals.py` (`POST /api/approvals/{id}/decide`), `feedback.py` (`POST /api/feedback`);
  wired into `app/main.py`.
- Added: `backend/tests/test_agents_graph.py` — the master prompt's 7 Phase 3 verification
  scenarios, all passing.
- Fixed: `app/seed/generators/users.py` now seeds a specific named employee (Priya Sharma) for
  the privacy-guard showcase scenario; `app/seed/seed.py` now advances `ticket_number_seq` past
  the hand-assigned seeded ticket numbers so live-created tickets don't collide. Database was
  truncated and re-seeded to pick up both fixes.
- Verified: `poetry run pytest -q` → 12 passed; manual HTTP/SSE smoke test confirmed real
  end-to-end streaming through `POST /api/chat/stream`. Full detail in
  `docs/phases/PHASE_03.md`.
- Why: this is the functional core of the product — a real multi-agent graph with a genuine
  human-in-the-loop approval pause, producing the exact event stream the Phase 5+ frontend will
  animate against.

### 2026-11-03 — Phase 2: Seed data and RAG
- Added: `backend/app/rag/` — `chunker.py`, `embedder.py` (local all-MiniLM-L6-v2),
  `reranker.py` (cross-encoder/ms-marco-MiniLM-L-6-v2), `strategies.py` (3 bandit arms),
  `retriever.py` (hybrid lexical+vector retrieval, RRF, exact-match boost).
- Added: `backend/app/bandit/features.py`, `backend/app/bandit/linucb.py` — pulled forward from
  Phase 4 (see `docs/06_DECISIONS.md`) so historical seed data has real bandit decisions/rewards.
- Added: `backend/app/seed/generators/knowledge.py` (100 articles), `users.py` (48 users),
  `ops.py` (leave/payslips/tickets/approvals/leave_requests/300 historical runs), `golden.py`
  (70-question golden set).
- Added: `backend/app/seed/seed.py` — idempotent orchestrator wired to `poetry run seed`.
- Added: `backend/tests/test_retrieval.py` — 4 regression tests for the retrieval acceptance
  criteria (exact error code rank-1 under lexical_heavy/hybrid_rerank, sensible semantic_heavy
  results for a vague query, dept filter correctness).
- Verified: `poetry run seed` populates all tables with exactly the spec's row counts; re-run is
  idempotent; `poetry run search` confirms the required ranking behavior; `poetry run pytest -q`
  → 5 passed. Full detail in `docs/phases/PHASE_02.md`.
- Why: establishes real, searchable knowledge content and a working hybrid RAG pipeline that
  Phase 3's agents will call directly.

### 2026-11-03 — Phase 1: Foundation
- Added: full repo layout (`backend/`, `frontend/`, `docs/`, `scripts/`) per
  `docs/01_ARCHITECTURE.md`.
- Added: `backend/pyproject.toml` (Poetry project, scripts: `migrate`, `seed`,
  `simulate-feedback`, `search`, `eval`, `dev`).
- Added: `backend/app/config.py`, `app/db.py`, `app/security.py`, `app/deps.py`, `app/main.py`
  (`/api/health`), `app/cli.py`.
- Added: `backend/app/models/base.py`, `app/models/user.py` (first ORM model).
- Added: `backend/migrations/0001_init.sql` — all 22 logical tables, pgvector + pgcrypto
  extensions, HNSW index on `kb_chunks.embedding` with automatic ivfflat fallback.
- Added: `frontend/` Vite + React 18 + TypeScript scaffold (`package.json`, `vite.config.ts`,
  `tsconfig.json`, `index.html`, `src/main.tsx`, `src/App.tsx`, `src/routes.tsx`,
  `src/design/tokens.css`, `src/design/global.css`, `src/design/motion.ts`,
  `src/pages/PlaceholderHome.tsx`).
- Added: `.env.example`, blank `.env` (operator-filled), `.gitignore`.
- Added: `CLAUDE.md`, `HANDOFF.md`, `PROGRESS.md`, `docs/00_PROJECT_OVERVIEW.md` through
  `docs/09_DEMO_SCRIPT.md` skeletons, `docs/phases/PHASE_01.md`.
- Why: establishes the foundation every later phase builds on, exactly as Phase 1 of the master
  build prompt specifies.
- Fixed: `pyproject.toml` switched from `package-mode = false` to `packages = [{include = "app"}]`
  so `poetry run <script>` entry points actually work.
- Fixed: `tenacity` relaxed to `>=8.1.0,<9.0.0` to satisfy `langchain-core`'s constraint.
- Verified: `poetry run migrate` applies cleanly against the operator's real Postgres 17
  instance (port 5433), `/api/health` reports a connected database with pgvector/HNSW enabled,
  both dev servers boot and the frontend reaches the backend through the Vite proxy. Phase 1
  marked **done** in `PROGRESS.md`.
