# CONVERSATIONS.md

A running log of chats with Claude on this project, so a new chat can pick up where the last
one left off. Newest entry at the top.

This is separate from `PROGRESS.md` (where the code/work stands) and `docs/07_CHANGELOG.md`
(every code change). This file records **what we talked about, what was decided, and what's
pending from the conversation**.

Each entry: date · what was asked · what was done · decisions · open questions.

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
| Sign-in throttling + security headers | Done 2026-11-25 (not committed) | `app/login_guard.py`, `main.py` |
| User administration | Done 2026-11-25 (not committed) | People page, `routers/users.py` |
| Attachments on tickets | Next | tickets |
| SLA deadlines + extensions | Planned | tickets, Reports |
| Page-by-page lists | Planned | Tickets, Audit Log |
| Team queues / group assignment | Planned (later) | tickets |
| Service catalog, cost estimates, deployment pipeline, connect to Request Hub | Not planned (see 2026-11-25 evening) | — |

---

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
