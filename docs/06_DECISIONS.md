# 06 — Decision Log

### 2026-11-30 — Tickets can be raised directly, without the AI
**Decision** (CEO presentation feedback: "without the AI assistant we can't raise a ticket to HR /
IT"): this reverses "tickets are raised only through the assistant" (2026-11-27). A short form
raises a ticket straight to IT or HR; the assistant stays the suggested quicker route, not the only
one. Choices made by Claude:
- one form, not a service catalog: team + a fixed topic list + subject + description + files
- employees can't pick **urgent** (it's the 4-hour deadline and easy to over-use); staff can
- staff raise tickets for others only in their own team's area (admins any), for walk-ups / calls
- the same creation code as the AI path, so routing, deadlines, follow-up and audit can't differ
- no new table or migration: the form's topic and who filled it in live in `tickets.context`

### 2026-11-30 — Stuck tickets: remind repeatedly, escalate only when it's really needed
**Decision** (operator: "after overdue, push back repeatedly until they follow up, extend or solve
it, pop up a notification, escalate when heavily needed"; the rest on Claude's recommendations):
- the person working the ticket gets the repeats (bell + pop-ups; only the first overdue one is
  emailed, so inboxes don't fill up); the admins only after 3 reminders in a row are ignored
- any staff action (reply, note, status, taking it, extension) restarts the wait; an extension or
  priority change gives a new deadline and the reminders start over
- the employee is told when it's escalated (bell), so they know it's being chased
- every hour counts (nights / weekends too), like the deadlines themselves
- no automatic reassignment: teams are small, admins decide who takes over
- tickets already overdue at switch-on (and after `reset-demo`) stay quiet, so day one isn't a
  flood of alerts about old demo tickets
- a background task inside the API process (no new service, no cron: CLAUDE.md is local-only),
  with a PostgreSQL lock so several copies later can't double up

### 2026-11-29 — Audit Log shows what people did, not routine sign-ins
**Decision** (operator: "don't add who signs in and logs out, that's common; make it clean and
professional like the recruitment tool"): routine sign-ins, sign-outs and failed sign-ins stay
recorded for security but are left out of the Audit Log page, its counts, filters, export and the
admin Overview. Sign-in *blocks* (too many wrong passwords) and the AI blocking a request for
private data still show, as "Security". The page follows the recruitment tool: summary cards,
filters, an event table with a short coloured event name plus the plain sentence, and a details
panel with Before → After.

### 2026-11-28 — Desktop pop-ups: opt-in, title only, only when you're elsewhere
**Decision** (operator chose option A): pop-ups use the browser's own notifications while HelpDesk
is open in a tab. Each person turns them on for their computer (no surprise permission prompts).
They show the title only, never details, so nothing private appears on a shared screen or over
someone's shoulder. They don't appear while you're looking at HelpDesk (the bell is enough).
Pop-ups with HelpDesk closed (web push) or Teams messages wait for hosting / IT; WhatsApp isn't
recommended (paid Meta account, personal phone numbers, outside company systems).

### 2026-11-28 — Request tracking lives in My requests, not a new page
**Decision** (operator: "add it in the same page, simple and professional, in a small space"): the
existing My requests page became the tracker for tickets, access and leave (one menu item, no
duplicate page). Each request shows status steps and, on Details, a dated timeline. Private HR
cases are left out (they stay on Talk to HR, confidential). Ticket timelines show only what the
employee already sees on the ticket.

### 2026-11-28 — My profile: one page per person, details read-only
**Decision** (operator, choosing the three recommendations): every role gets **My profile**, like
Request Hub's profile, opened by clicking your name in the sidebar (the menu is unchanged). It
shows your details **read-only**, because admins keep them on the People page, plus Change password
and the email-notification setting (the same one as in the bell). Also shown: who approves your
access requests, managers' team size, and your previous sign-in so people can spot one that
wasn't them.

### 2026-11-28 — A manager role that approves their team's access requests
**Decision** (operator, choosing all four recommendations):
- **Access requests go to the requester's manager**, who decides alone. No manager (or one who is
  no longer an active manager) → the least-busy admin, as before. Admins can still decide any.
- **Leave stays with HR.** A manager only sees who in their team is away: approved leave, type
  and dates. Never the reason, balances, payslips, HR records, private cases, tickets or reports.
- **Enforced on the server**: `/api/manager/overview` is manager-only and reads only their direct
  reports; approvals list only what is addressed to them; every HR / report / admin endpoint keeps
  its own allow-list, so the new role is locked out by default. The Privacy Agent is unchanged, so
  a manager can't ask the assistant about a team member's records either.
- **Waiting requests follow the reporting line**: changing someone's manager, demoting a manager or
  deactivating them moves their waiting requests to whoever approves now, and tells that person.
- **Why not the old manager role**: that one worked tickets and became IT support (2026-11-19).
  This one is narrower: approvals for their own people only.

### 2026-11-27 — Plain job names for the AI agents
**Decision** (operator): the agents are named for what they do (Privacy Agent, Front Desk Agent,
IT Support Agent, HR Support Agent, Task Action Agent, Ticket Agent, Feedback Agent), not
personal names, so nobody has to learn who "Iris" is. "IT / HR Support **Agent**" keeps them
apart from the human IT support and HR teams. Only display text changed; internal keys didn't.

### 2026-11-27 — Password help: a ticket for other systems, a code for the HelpDesk
**Decision** (operator):
- **Other passwords → IT ticket**: Outlook, Teams, Windows, Git and portal passwords live in
  those systems, so the HelpDesk doesn't pretend to reset them. The assistant raises an IT ticket,
  and IT resets it in that system's tools after checking who it is.
- **HelpDesk password → "Forgot password?" with a code to the work email**: someone who forgot it
  can't sign in to ask the assistant, so it lives on the sign-in page.
- **No personal emails anywhere.** If the work inbox can't be opened, the same page asks IT
  support (a ticket); IT confirms the person and issues a temporary HelpDesk password from that
  ticket.
- **Removed rather than kept "just in case"**: the Password Resets page, the mock company accounts
  and the chat's code-verified reset.
- **Safety**:
  - Replies never reveal whether an account exists, and the work runs in the background.
  - Codes are hashed, short-lived and single-use.
  - Limits per email and per computer, and wrong codes count towards the normal sign-in lockout.
  - A ticket raised from the sign-in page is marked "may not really be them".

### 2026-11-27 — Talk like a person, answer only from the company
**Decision** (operator: greet and behave like a good assistant; just never answer from outside the
company): conversation replies are fixed, friendly templates chosen by plain patterns, not
written by a model. That way they're the same in mock and real-AI mode, can't slip in outside
facts, and can't drift. Feelings and thanks never override an IT / HR topic in the same message.
Softer crisis wording was added to the private-HR safety check (only wording about life, never
"giving up on this printer").

### 2026-11-27 — Understanding messy wording: rules plus meaning, no AI guess
**Decision** (operator: understand misspelt / oddly worded questions for everyone; only decline
what's outside the company):
- **Spelling fixes only non-words, only towards company words**: the search model's word list
  (shipped with the app, so no system file is needed) says what is real English; the live
  guides say what the company's words are. That stops "tired" → "tried", while new policy terms
  are learnt automatically.
- **Prediction by meaning, with measured cut-offs**: a message the router can't place is
  compared with the guides; strong matches are answered, middling ones get "Did you mean…?",
  and only clearly unrelated ones get the out-of-scope reply. It behaves the same in mock mode,
  costs no AI call, and can't invent answers (answers still come from the guides).
- **Person's own words are kept**: chat history shows what they typed; only the agents read the
  corrected text.
- **No general-knowledge answers, in any mode** (operator, same day): what matches nothing in the
  company's help is declined politely, without calling a model. The assistant stays a company
  helpdesk, and it can't give an answer the company never approved.

### 2026-11-27 — Staff work help lives inside Ask the Assistant, decided automatically
**Decision** (operator: no separate page; chose "automatic" over a switch): staff messages are
checked on the server (`wants_work_help`) before the normal assistant is used. Rules are plain
and tested rather than AI-guessed: ticket number, attached ticket, someone else's problem, or a
follow-up that isn't about themselves. Own questions take the unchanged employee path, so
nothing about the employee assistant changes. Answers come from the existing specialists (Iris /
Hana) instead of a new agent, so the agent list everyone sees stays the same.

### 2026-11-27 — Staff Assistant: separate from the employee assistant, quote-checked, data only
**Decision** (`agents/staff_assistant.py`; the operator: don't change the employee assistant, no
outside information, build very carefully):
- **Separate code path**: a plain request/answer endpoint, not the employee agent graph. It reuses
  only the read-only search and the model wrapper, not `answer_from_knowledge`, so the employee
  assistant's prompts, routing and bandit learning stay exactly as they are.
- **Grounding is enforced, not just asked for**: the model returns steps with exact quotes; the
  server verifies each quote word for word in its source, checks the instruction's words come
  from that source and that it adds no numbers, and drops anything else. The situation and the
  closing line are written by the server. Prompts alone weren't enough: in testing, the real
  model added "ping the gateway IP" and "network operations team" despite the rules.
- **The model isn't called when nothing relevant exists**, so outside knowledge can't fill the gap.
- **Relevance cut-offs come from measurements on the real data**: guides by meaning ≥ 0.35
  (relevant 0.36–0.82, unrelated ≤ 0.33); past tickets ≥ 0.45 (same problem 0.64–0.90,
  different 0.09–0.43). Word overlap alone wrongly matched "monitor stays black" with a Wi-Fi fix.
- **Reader = the specialist**: guides say "contact IT"; the prompt says the reader is IT/HR, so
  it never sends them to escalate to themselves.
- **Records only what the role already sees**, and only lines about the problem's topic. No
  secrets, no private HR cases.
- **Nothing stored**: follow-ups send the last 3 turns from the browser; the audit log records use,
  not words. No `agent_runs` row, so its cost isn't on the Costs page (noted as a gap).
- **Next step, if wanted**: staff-only guides (deeper runbooks) in their own table, so the employee
  search never sees them.

### 2026-11-27 — Audit Log: sentences built on read, who / what saved on write, live by polling
**Decision** (migration `0021`, `app/audit_text.py`, `routers/admin.py`; the operator chose to record
ticket actions, sign-ins and failed sign-ins, and auto-refresh):
- **Who and what are saved with the entry** (name, role, area, target label), as they were then,
  filled in by a database trigger, so every writer (app, agents, seed, future code) gets it with
  no extra work, and a rename or removal never rewrites history. `actor_id` became `SET NULL` so
  removing a person keeps their entries.
- **The sentence is built when read**, from action + saved facts, so wording can improve and old
  entries benefit. Unknown actions still show readably.
- **Ticket actions go through `_event`**, the one place every ticket change is written, in the
  same transaction: the audit log and the ticket history can't disagree, and new ticket actions
  are covered automatically.
- **Never what people wrote**: replies, notes, resolutions, questions, and a blocked chat message
  stay out. The audit log is for accountability, not a second copy of conversations. System-written
  lines are kept because they carry no personal words. Private HR cases stay out entirely.
- **Failed sign-ins are recorded, but not while blocked**: the throttle (5 per account / 20 per
  computer in 15 minutes) caps how many rows an attack can add, and the block itself is one entry.
- **Sign-outs only when clicked**: an expired session isn't an action anyone took.
- **Light on load**: 25 per page, last 7 days by default, an index on `(category, ts)`, and live
  by asking "anything newer?" every 15 s (one indexed count) only on page 1 while the tab is
  visible, instead of reloading the page or opening a stream per viewer.
- **Kept permanently** (no automatic clean-up): an audit log is a record; the default 7-day view
  keeps the page quick. (`reset-demo` still empties it with the other demo activity.)

### 2026-11-27 — Recent chats: keep 10, delete messages not runs, save both sides
**Decision** (`routers/conversations.py`, `routers/chat.py`, migration `0020`; the operator chose
10 chats, saving both sides, and keeping the list only where "Recent activity" already was):
- **Keep the 10 most recent per person, by last activity**: the operator didn't want every chat
  kept forever. Trimming happens when a chat starts (no background job). A chat used again today
  counts as recent, even if it started long ago.
- **Delete the chat, keep the runs** (`agent_runs.conversation_id` → `ON DELETE SET NULL`):
  the runs are the record behind Costs, Reports, Analytics, tickets, approvals and feedback, so
  history numbers never change when a chat goes. CASCADE would have wiped them, or failed for a
  run with a ticket.
- **Never remove a chat that's still waiting on something** (a running run, an approval, a
  yes/no, a reset code, a leave step): removing it would break the reply the person is about to
  give.
- **Save the assistant's side too**, so a reopened chat makes sense. Secrets stay out: a temporary
  password is replaced by the trace text, through `history_answer` on the final event (set only
  when `RunContext.private_answer` is used, stripped before sending). Codes and private HR
  matters were already replaced with placeholders.
- **Title = first question, no AI call**: costs nothing, works in mock mode, and what the person
  typed is what they recognise. (An AI-written summary was offered first; the operator asked for
  clean and simple.)
- **Own chats only, checked on the server**: the chat endpoint didn't check who owned a
  `conversation_id` before, so anyone could add to another person's chat. HR and admins can still
  read chats through `GET /api/conversations/{id}` as before, but the Assistant page only
  continues the person's own.
- **List only on the employee Overview**: the operator asked to keep it where "Recent activity"
  already is. Other roles' Overviews stay about their work. Every role's chats are still
  named, saved and trimmed the same way.

### 2026-11-27 — Resubmitting a rejected access request: a new linked request, 3 tries
**Decision** (`routers/approvals.py`, migration `0019`; operator chose step 1 of Claude's plan):
- **A new approval, not reopening the old one**: both attempts and both decisions stay in the
  history and the audit log; reports and counts see a real new pending request.
- **Same admin if still active**: they know the context. Otherwise the least-loaded admin.
- **Detail required, level may change**: most rejections are "too much access" or "why?"; a
  resend has to answer that. Once per rejection (unique index) and 3 attempts in all, so it
  can't become nagging; after that, talk to IT support.
- **Not tied to the chat**: the original chat already finished with the rejection, so the resend
  is decided like any request and the person hears by bell / email (linking to My requests).
- **My requests for every role**: anyone can ask the assistant for access, and nobody could see
  their requests before.
- **Step 2 left for later**: choosing approvers, several approvers and "wrong approver" need an
  "approver" permission that doesn't exist yet (only admins approve today).

### 2026-11-27 — Ticket followers (CC): read only, IT / General only, own lists unchanged
**Decision** (`routers/tickets.py`, migration `0018`; operator agreed to Claude's suggestions):
- **Read only**: following is for staying informed. Writing stays between the employee and the
  team, so a ticket keeps one clear conversation. No staff notes, no AI conversation.
- **Never HR tickets**: pay and personal matters stay private to the employee and HR. The rule is
  in `_visible` itself (not only in "add"), so a follower row can never open an HR ticket, even if
  a ticket's category changes.
- **Followed tickets only under "Following"**: the Overview pages and the chat side panel count
  "your tickets" from the plain list; mixing followed ones in would have changed those numbers.
- **Bell only, team updates only**: replies, resolution, extension, reopen. Not internal notes
  or the employee's own messages: enough to stay informed without noise or extra email.
- **Finding people**: name search with 2+ letters, 8 results, no emails, and only for people
  who may add followers to that ticket, so it can't be used to list the company.

### 2026-11-27 — Paused chats saved in PostgreSQL (replaces the in-memory `MemorySaver`)
**Decision** (`agents/graph.py`, migration `0017`; supersedes the 2026-11-03 `MemorySaver` entry
below, which already said "a real deployment would swap in a Postgres-backed checkpointer"):
- **The official `langgraph-checkpoint-postgres`, pinned 2.0.25**: the newest 2.x that needs no
  other upgrade (it requires `langgraph-checkpoint` >= 2.1.2, exactly what's installed with
  `langgraph` 0.2.34). A hand-written saver would have to track LangGraph's internals.
- **Its tables come from our own migration**, not its `setup()` at run time: every table is made
  by `poetry run migrate`, as the project rule says. `checkpoint_migrations` records the steps
  as done so the package never repeats them.
- **One connection per chat turn** (`AsyncPostgresSaver.from_conn_string`), opened and closed in
  the event loop that uses it: no pool shared across event loops (tests, the evaluation runner and
  the app all run chats in different loops). Async state calls only (`aget_state`,
  `aupdate_state`): the async saver refuses sync calls from inside the loop.
- **Delete when done**: a finished, failed or abandoned run's saved state is deleted, so the
  tables only hold chats that can still continue. A failed delete is logged, never breaks a chat.
- **No secret in the saved state**: the temporary password from a reset used to sit in
  `state["answer"]` (only in memory then). Saving the state in the database would have written
  it there, so it now lives only in `RunContext.private_answer` for the one step that shows it;
  `state["answer"]` holds the password-free text (which traces already used). A test records
  everything handed to the store during a real reset and checks the password is never in it.
- **Not changed**: the live event stream to an open chat window stays in memory per process, so
  a restart still cuts that window's connection (the run carries on; approval results still reach
  the employee by bell / email). Sharing it across processes is a separate, bigger change.

### 2026-11-27 — Page-by-page lists: new endpoints beside the old ones; overdue in SQL
**Decision** (`routers/tickets.py`, `routers/admin.py`, `components/ui/Pager.tsx`; operator: 25
per page):
- **New `/paged` endpoints instead of changing the old ones**: the Overview pages, the
  assistant's side panel and the admin overview count from the full ticket list and the
  audit log's latest few. Changing what those return would have broken them, so they stay as
  they are, and both lists share one filter function, so they can't drift apart.
- **Numbered pages with a total** ("Showing 26–50 of 340", Previous / Next), not "load more":
  people can tell how much there is, and the count is announced to screen readers.
- **The overdue rule now lives in SQL once** (`ticketing.OVERDUE_SQL`, mirroring `_sla`): paging
  needs the database to filter, and Reports reuses the same text, so the Tickets page and
  Reports can't disagree.
- **Stable order**: newest first with the id as a tie-break, so no ticket can show on two pages
  or be skipped.

### 2026-11-27 — Ticket deadlines: stored only when they move; a priority change restarts them
**Decision** (`routers/tickets.py`, migration `0016`; operator: the team extends, a priority
change resets):
- **NULL means "standard"**: `tickets.due_at` is written only by an extension or a priority
  change. Existing and new tickets keep exactly their old deadline, ticket creation (the AI's
  `create_ticket` and the demo seed) didn't need to change, and the standard rule stays in one
  place (`SLA_HOURS`). Everything reads `COALESCE(due_at, standard)`.
- **A priority change counts from that moment**, not from when the ticket was raised: otherwise
  raising a 2-day-old ticket to urgent would make it overdue instantly and count against the
  team. It replaces any earlier extension (the new priority is the new promise).
- **Extensions add to the current deadline**, 1 hour to 90 days at a time (Request Hub's limit),
  must end in the future, and always need a reason. The reason is public: the employee is the
  one waiting, so they're told why (bell only, no email: it's an update, not an action for them).
- **Team, not admin only** (operator's choice): the people working the ticket know when a part is
  late. The history line records who extended it and why.

### 2026-11-27 — Ticket files: on messages, in the database, checked by content
**Decision** (`app/ticket_files.py`, `routers/tickets.py`, migration `0015`; operator agreed to
Claude's suggestions):
- **Files go with a message** in the ticket conversation, like Request Hub's "comment with a
  file". So a file gets the message's rules for free: who can post, the finished-ticket rule, and
  visibility (a file on an internal note is staff-only). Not in the assistant chat for now: that
  would mean changing the AI flow.
- **Who sees a file = who sees the ticket**, checked on every download with the same query the
  ticket page uses. Files the employee may not see answer "not found", like the note itself.
- **10 MB per file, 5 per message** (Request Hub allows 25 MB): screenshots and PDFs fit easily,
  it matches the policy upload limit, and it keeps the database small.
- **A short list of types, checked by content**: pictures, PDF, Word, Excel, text. Archives,
  programs, .html and .svg are refused because they can hide or run code; Office files with
  macros too. The served type comes from the server's check, never the browser, and downloads
  are always attachments with `nosniff`, so a file can't run as a web page.
- **Kept in the database** (as Request Hub does): one backup covers everything, there's no
  upload folder to secure or forget, and access is checked in one place. Fine at this size.
- **Removing deletes the file** (the uploader or an admin), and the history keeps a line saying
  who removed which file. A file someone shared by mistake should really be gone.

### 2026-11-25 — People: admin only, 7-day first password, deactivate instead of delete
**Decision** (`backend/app/routers/users.py`):
- **Admin only** (operator's choice), like Request Hub's super admin: role changes decide what
  someone can see, so they stay in one place.
- **First password works 7 days** (operator's choice), not the 15 minutes of a reset: a new
  starter may first sign in days later. It is shown once to the admin and must be changed at
  first sign-in (the existing forced-change flow). Resets stay at 15 minutes.
- **Deactivate, never delete**: tickets, chats, approvals and the audit log point at people;
  deleting would break history. A deactivated person is refused at sign-in and on every request.
- **Work isn't left with someone who can't do it**: deactivating, or moving someone to a role that
  can't work it, puts their open tickets / HR cases back in the team queue with a note, and tells
  the team. Moving to admin keeps tickets (admins can work any), but HR cases are HR-only.
- **No self-lockout**: no changing your own role, no deactivating yourself, and at least one
  active admin always remains.
- *(Replaced 2026-11-27: the Password Resets page and this button were removed; see "Password help" above.)*
- **Password resets aren't duplicated**: "Reset password" opens the existing Password Resets page
  on that person.
- **New people get the standard leave balances** from the HR policy articles (24 / 12 / 7 / 112),
  so the leave assistant works for them from day one.

### 2026-11-25 — Sign-in throttling in the database, by account and by computer
**Decision** (`app/login_guard.py`, migration `0014`):
- **Both limits**: per account (5 / 15 min) stops guessing one person's password; per computer
  (20 / 15 min) stops one machine trying a list of accounts. Either alone leaves the other attack open.
- **In the database, not in memory**: the company server may restart or run several processes; an
  in-memory counter would reset or be split between them.
- **Unknown emails are treated exactly like real ones** (same 401 text, same timing via a stand-in
  hash, same lock), so neither the answer nor its speed tells an attacker which emails exist.
- **Trade-off accepted**: someone who knows a colleague's email could lock their sign-in for 15
  minutes by typing wrong passwords. That is the usual price of account locks; the message tells
  the person to wait or ask IT support, and `reset-demo` / one SQL line clears it.
- **Production mode is opt-in** (`APP_ENV=production`) so development stays exactly as it was;
  in production a weak or missing `JWT_SECRET` stops the app from starting rather than running
  with a secret anyone could know.
- Rejected: a CAPTCHA (needs an outside service; this app must run locally) and locking accounts
  until an admin unlocks them (a lock that never lifts by itself is easy to abuse).

### 2026-11-25 — Company Policies: who manages what, and how changes are kept safe
**Decision** (`backend/app/routers/policies.py`, migration `0013`):
- **HR see and manage only HR policies, IT support only IT policies, admin both**, checked on
  the server for every list / read / search / add / update / remove. The other team's policies
  don't exist for them (404). (First built with "everyone on staff can read all policies"; the
  operator corrected it the same day: IT support must have no access to HR's policies.) The
  assistant still answers anyone from every policy, because it applies to them as employees. Employees don't get the page (operator's choice); they learn policies
  through the assistant, and "Let everyone know" gives them a bell notification with no link.
- **An upload never saves on its own**: `POST /api/kb/extract-text` only returns the text, which
  is shown in the form to check and correct before Save. Scanned PDFs, odd Word layouts and
  wrong files are caught by a person before the assistant ever sees them. Word files are read
  with the standard library (headings become `## ` sections); PDFs with `pypdf`.
- **Update = add to it (default) or replace it.** "Add" puts the new text at the end under
  "## Update (date)", so the existing rules stay and the change is visible and searchable as its
  own section. Every update first copies the current text to `knowledge_article_versions`.
- **Remove hides, doesn't delete** (`archived_at`): the retriever and the page skip it, but the
  text and its versions stay, in case it was removed by mistake.
- **Who changed it is stored as a name, not a link to `users`**: `reset-demo` deletes everyone
  except the demo people, and a foreign key would make that fail (or lose the policy).
- **`refresh-kb` skips anything changed in the app** (`changed_in_app`), so re-running it can't
  silently put back the old text HR replaced.
- **Same title twice in one department is refused** (409): it would give the assistant two
  competing answers; the person is told to update the existing one.
- Known effect: the Evaluation page's 70 golden questions expect some of the original policies.
  Removing or renaming one of those lowers the evaluation score; that's expected.

### 2026-11-23 — Reports: what each number means, and who sees what
**Decision** (`backend/app/routers/reports.py`):
- **Solved by AI** = an agent run with `status='resolved'` AND `outcome='resolved'`. Runs the
  privacy guard stopped are also stored as `resolved` (outcome `blocked`), as are `moved_on`
  runs; counting those would inflate the AI's score. **Escalated** = `status='escalated'` (a
  ticket was raised). **AI-solved rate** = solved / (solved + escalated), i.e. of the questions
  that ended in an answer or a ticket. Clarifying questions and errors are in neither. When
  there is nothing to measure the rate is `null` (shown "—"), never 0%: an empty month must not
  look like the AI failed.
- **Overdue** reuses `agents/ticketing.py` `SLA_HOURS` (the SQL `CASE` is generated from it), so
  the Reports page and the Tickets page can never disagree.
- **Every figure counts items created in the chosen period**, including open/overdue (tickets
  raised in the period that are still open/overdue). One rule for all numbers is easier to read
  than a mix of "in the period" and "right now".
- **Teams** follow the existing ticket rules (`TEAM_CATEGORY_SQL`): IT = categories IT + General
  and chats routed IT or OTHER; HR = category HR, chats routed HR, and leave requests. Chats the
  guard blocked before routing have no route, so they only count under "All teams" (that's why
  IT + HR can be less than All).
- **Access**: HR and admin only, enforced by the `report_scope` dependency. HR are forced to HR
  data; asking for `team=all` or `team=it` is a 403, not a silent switch, so a wrong request is
  visible. `days` must be 30/90/180/365 (422 otherwise).
- **Private HR cases are never in reports**: they're HR-only and admins must not see them, and a
  report is downloadable by admins.
- **Exports**: one `build_sections` feeds both CSV and Excel so they always match. Text cells
  starting with `= + - @` (plus tab/CR, per OWASP) get a leading `'` against formula injection;
  numbers stay numbers. The Tickets section has no employee names (not needed for a report).
  Excel drops control characters openpyxl can't store.
- **Read-only**: no audit-log row is written for a report view or download (the operator asked
  for no data changes); can be added later if wanted.
**Alternatives rejected**: counting all `resolved` runs as AI-solved (counts blocked requests as
wins); a separate SLA definition in SQL (would drift from the Tickets page); including hr_cases
counts (breaks the HR-only rule).

### 2026-11-04 — Rebrand colors/logo pulled from the real amperadei.com site, not invented
**Decision**: `src/design/tokens.css`'s primary accent and agent colors were changed twice in
one session. First pass: an original "robotics-industrial" palette invented from scratch
(graphite + signal-orange). Second pass, after explicit operator correction ("remove that
color... extract colors from my company"): replaced with the real Ampera brand colors — purple
`#7C70AF` and steel-blue `#BDCFD6` — found by `curl`-ing `amperadei.com`'s raw HTML/CSS and
counting hex occurrences (`#7C70AF` appears 53 times, including as the literal `fill` color
inside the logo's own inline SVG paths, confirming it's the real brand mark color, not a
coincidental page color). The real logo PNG was downloaded from the site's own asset URL
(`wp-content/uploads/2024/03/Ampera-logo-2.png`) and used directly rather than recreated.
**Reason**: `amperatech.ai` (the first URL given) redirects to `amperadei.com`, a different
domain — confirmed genuine via `AskUserQuestion` before fetching, since a 301 to an unrelated
domain name warranted checking rather than assuming. `WebFetch`'s HTML→markdown conversion
strips CSS entirely, returning no usable colors — raw `curl` + grep on the actual HTML/CSS was
needed to get real hex values; a tool that summarizes page content isn't the right one for
pulling exact brand colors.
**Alternatives rejected**: continuing with an invented palette — explicitly rejected by the
operator ("that is not at all by watching, it's not at all good... clumsiness") in favor of the
company's actual brand identity, which is objectively unambiguous once the real CSS is in hand.

### 2026-11-04 — `other_reply` greets a plain "hello" instead of reusing the clarifying template
**Decision**: `app/agents/graph.py::node_other_reply` now checks the message against a
`GREETING_RE` pattern (hi/hello/hey/howdy/good morning etc., optionally with trailing
punctuation) and replies with a short, friendly greeting addressed by first name instead of the
"I'm not totally sure how to help with..." clarifying template every other `OTHER`-routed
message gets. Also added `"computer"`/`"desktop"`/`"hardware"` to `app/agents/supervisor.py`'s
`IT_KEYWORDS` (deliberately *not* `"pc"` — too short, collides with common substrings like
"upcoming").
**Reason**: live operator testing found two real UX problems: (1) saying "hello" produced the
identical confusing clarifying-question template as any other low-confidence message, which
reads as broken for something this simple; (2) "i have a problem with my computer" scored zero
IT/HR keyword hits (the keyword list had "laptop" but not "computer") and triggered the *same*
clarifying question a second time even though the user had just answered it, which reads as the
bot not listening. Confirmed live after the fix: "hello" gets a real greeting, and the computer
complaint now correctly routes to Iris (IT), honestly admits low retrieval confidence, and
creates a real ticket — taking real action instead of repeating itself.
**Alternatives rejected**: making the clarifying-question wording "smarter" by tracking
conversation turn count to vary its phrasing — more complex for unclear benefit; the two
concrete, reported problems were a missing greeting case and a missing keyword, not a need for
generally varied phrasing. Also considered widening `IT_KEYWORDS` further (e.g. `"pc"`,
`"screen"`, `"device"`) but rejected those specific tokens as too prone to false-positive
substring matches in the existing naive `kw in query` matching.

### 2026-11-03 — Phase 10B (Demo experience layer / HR showcase) skipped entirely
**Decision**: Phase 10B — a guided, bespoke on-screen showcase layer (confirmation modals,
progress animations, a hard-coded script around the 7 scenarios referenced in
`docs/phases/PHASE_03.md`) — was not built. `docs/09_DEMO_SCRIPT.md` (Phase 12) was written
entirely around the real, already-shipped dashboard pages (Phases 8-11) and the same 7
scenarios run live through the actual AI Assistant/Approvals/Tickets/Audit Log pages, instead of
any bespoke showcase-only UI.
**Reason**: explicit operator instruction ("no need any demo cover") — not needed for this
project. `POST /api/admin/reset-demo`'s backend (Phase 4) remains unused by any frontend button
as a direct consequence; it's still fully functional via direct API call (`docs/05_RUNBOOK.md`).
**Alternatives rejected**: building a trimmed-down version of Phase 10B anyway "just in case" —
rejected as scope the operator explicitly said wasn't wanted; the real dashboard pages already
demonstrate every scenario Phase 10B would have scripted, just without a guided wrapper around
them.

### 2026-11-03 — Manual SSE parsing must normalize `\r\n`, never assume `\n\n`
**Decision**: `frontend/src/api/sse.ts` decodes each chunk and replaces `\r\n` with `\n` before
splitting on the blank-line frame separator, rather than splitting on `\n\n` (or `\r\n\r\n`)
directly.
**Reason**: found live, by instrumenting chunk-by-chunk logging in Phase 9's first AI Assistant
implementation. sse-starlette (the backend's SSE library) terminates every line with `\r\n` —
the SSE spec's canonical line ending — not the bare `\n` the first version of this parser
assumed. The practical effect was total silent failure: `fetch`'s `ReadableStream` delivered
every byte correctly and the stream closed cleanly (confirmed via `reader.read()` logging
showing all chunks and a final `done: true`), but `buffer.indexOf("\n\n")` never matched a
single frame in the entire stream, so `onEvent` was never called once — no captions, no
streamed text, no final answer, no error, just silent nothing. Chrome's network panel reporting
`net::ERR_ABORTED` on the connection's eventual close was a complete red herring that cost real
debugging time before the actual cause (frame-separator mismatch) was found by bisecting from
"the fetch resolves and the bytes are all there" down to "the parser's own split logic never
fires." Any future hand-written text-protocol parser in this codebase should assume `\r\n` by
default and verify against raw bytes before assuming `\n`.
**Alternatives rejected**: splitting on `\r\n\r\n` instead of normalizing first — works for this
specific backend but is more fragile if a proxy or future backend change ever emits mixed line
endings within one stream; normalizing once up front is strictly safer for the same cost.

### 2026-11-03 — Reduced motion must branch the render tree, not neuter motion props in place
**Decision**: when a component needs to skip animation under `uiStore.reduceMotion`, it must
render a genuinely different tree — a plain `<div>` instead of `motion.div`, or reuse
`src/components/Reveal.tsx`, which already does this — rather than conditionally passing
`undefined` for a `motion.*` component's `initial`/`animate`/`variants` props while leaving
child components with their own unconditional `variants={...}`.
**Reason**: found live, by screenshotting Phase 6's landing-page hero with Reduce-motion toggled
on (see `docs/phases/PHASE_06.md`) — the entire hero headline, subtext, and CTA button were
invisible. Framer Motion child components that only carry a `variants` map, with no actively
resolving `initial`/`animate` state from a parent (because the parent's own `variants` had been
set to `undefined`), get stuck at their `"hidden"` variant's styles (`opacity: 0`) and never
recover. This is **not** an edge case specific to one page — the same pattern was used in three
separate places in the same file before being caught, and would have shipped visibly broken
(literally invisible page content) to anyone with reduced-motion preferences, undercutting the
entire point of the toggle.
**Alternatives rejected**: passing `initial={false}` instead of `undefined` — closer, but still
leaves per-child `variants={fadeUp}` able to apply hidden styles if the component is ever
re-mounted rather than re-rendered (e.g. inside a list with changing `key`s), and is a subtler
rule to remember correctly every time versus a tree-level branch that's impossible to get wrong
the same way. Keeping the conditional-props version and "fixing it in place" by chasing every
instance — rejected in favor of refactoring the two scroll-revealed grids to reuse `Reveal` per
item, which removes the parent/child variants-coupling pattern entirely rather than patching
each occurrence of it.

### 2026-11-03 — `POST /api/conversations` added beyond Phase 4's literal "list/get" spec
**Decision**: added a `POST /api/conversations` endpoint (and that's it — no update/delete)
alongside the `list`/`get` the master prompt's Phase 4 plan named.
**Reason**: `app/agents/runs_store.py::save_message` (Phase 3) inserts into `messages` with a
`NOT NULL` FK to `conversations.id`. There was no endpoint anywhere that could create that row —
`chat.py` only ever received a `conversation_id` it assumed already existed. Without a create
endpoint, the frontend has no way to start a persisted conversation thread, which breaks the
"list/get" endpoints too (there'd be nothing to list). This is the same kind of forward-pull as
Phase 2's bandit code: building the one piece an already-committed later piece depends on.
**Alternatives rejected**: having `chat.py` silently auto-create a conversation row when
`conversation_id` is omitted — rejected because it hides a meaningful user action (starting a
new thread) inside a side effect of an unrelated endpoint, and still wouldn't have let the
frontend show a conversation list before the first message.

### 2026-11-03 — `reset_and_reseed()` truncates every seeded table, not just a subset
**Decision**: the admin "reset demo" backend (`app/seed/seed.py::reset_and_reseed`) issues one
`TRUNCATE ... CASCADE` across every table `poetry run seed` populates (including `users`), then
re-runs the normal seed script.
**Reason**: a presenter resetting between demo runs wants the exact pristine state Phase 2's
seed script produces — partial resets (e.g. only `agent_runs`/`feedback`) would leave behind
whatever the previous run's live chat created (new tickets, approvals, access requests, leave
requests) while silently keeping stale bandit learning from the decayed state, which would make
the Reinforcement Lab dashboard tell an inconsistent story. `CASCADE` handles the FK ordering
correctly in one statement; `schema_migrations` is deliberately excluded since the schema itself
never changes on a reset.
**Alternatives rejected**: `DELETE FROM` row-by-row in dependency order — functionally
equivalent but slower and more failure-prone to get the ordering right by hand; `TRUNCATE
CASCADE` is the standard Postgres idiom for "wipe this data graph."

### 2026-11-03 — `NodeInterrupt` + a module-level `MemorySaver` for the approval pause/resume
**Decision**: `request_access` pauses the LangGraph flow by raising
`langgraph.errors.NodeInterrupt`, with a single process-wide `MemorySaver()` checkpointer
instance (keyed by `thread_id=run_id`) shared by every graph build.
**Reason**: verified directly (see `docs/phases/PHASE_03.md`) that `NodeInterrupt` + a shared
checkpointer across two separately-compiled `StateGraph` objects correctly resumes from the
interrupted node via `update_state()` + `ainvoke(None, config)`. The langgraph version pinned
(`0.2.34`) predates the newer functional `interrupt()`/`Command(resume=...)` API, so the static
`NodeInterrupt` exception is the correct mechanism for this version. `MemorySaver` is in-memory
only (not persisted to disk/Postgres), which is fine for a local demo where the backend process
stays up between a pause and its resume, but means a server restart loses any run that's
mid-approval — acceptable for this project's scope; a real deployment would swap in a
Postgres-backed checkpointer.
**Alternatives rejected**: implementing the pause/resume as fully custom application logic with
no LangGraph interrupt primitive at all — would satisfy the demo's behavior but contradicts the
master prompt's explicit instruction ("request_access must pause the graph (LangGraph
interrupt)").

### 2026-11-03 — Graph nodes are closures over a per-run context, not state-embedded
**Decision**: `app/agents/graph.py::build_graph(ctx)` builds all node functions as closures
capturing a `RunContext` (the user dict + an `EventSink`), rather than putting the `EventSink`
or a DB handle inside the LangGraph `AgentState` TypedDict.
**Reason**: `AgentState` needs to stay a plain, update-mergeable TypedDict (LangGraph requires
every node to return a dict of state updates); stuffing a non-trivial object like an
`asyncio.Queue`-backed `EventSink` into it works with `MemorySaver` (which holds Python objects
in memory, not JSON) but conflates "data that describes this conversation turn" with "plumbing
for event delivery," and `resume_after_approval` needs a *fresh* `EventSink` anyway (continuing
the `seq` counter from where it left off) — so the closure approach, rebuilding the graph with a
new context each time `start_chat`/`resume_after_approval` is called, is simpler and keeps the
state schema honest.
**Alternatives rejected**: embedding `EventSink` in state — works but means the state schema and
the event-delivery plumbing would be the same object, with no clean seam for resuming with a
fresh `EventSink`.

### 2026-11-03 — Added Priya Sharma as a specific named seed employee
**Decision**: `app/seed/generators/users.py` seeds one specific employee, Priya Sharma
(`priya.sharma@acme.test`, Finance), rather than leaving all 48 users randomly generated.
**Reason**: master prompt section 0.7's showcase scenario 5 is literally "Show me Priya's
payslip" (the privacy-guard "wow moment") — the Guard-block demo needs a real person by that
exact first name to exist in the seed, or the scenario can't be run as written.
**Alternatives rejected**: rewriting the showcase scenario text to use a randomly-generated
name — rejected, since the scenario wording comes directly from the master prompt and future
phases (10B) will hard-code this scenario's script.

### 2026-11-03 — Pulled `app/bandit/features.py` and `app/bandit/linucb.py` forward into Phase 2
**Decision**: built the 12-dim context feature vector and a small, self-contained disjoint
LinUCB implementation (`LinUCBArm.score`/`update`, `select_arm`, `compute_reward`) during Phase
2 instead of waiting for Phase 4 ("Implement LinUCB, the feedback endpoint, and the simulator").
**Reason**: the master prompt's section 11 seed-data spec wants "300 historical runs with
events and feedback so every chart looks alive from the first launch" — including implicitly,
the Reinforcement Lab (Phase 10). Seeding plausible `bandit_decisions`/`bandit_rewards` for
those 300 runs needs *some* arm-selection logic, and writing the real LinUCB math once (reused
later by Phase 4's live agents) is simpler and more honest than inventing throwaway random arm
picks in the seed script that Phase 4 would then have to replace anyway.
**Alternatives rejected**: random arm assignment in `seed.py` with no real selection logic —
would have to be thrown away in Phase 4, and wouldn't demonstrate the "lexical wins for
error-code queries, semantic wins for vague ones" pattern the master prompt explicitly wants
visible in the simulator/dashboard.

### 2026-11-03 — Added `leave_requests` seed data (150 rows) beyond the master prompt's spec
**Decision**: seeded 150 historical `leave_requests` even though master prompt section 11 only
explicitly calls for "leave balances for everyone" with no `leave_requests` count specified.
**Reason**: the `leave_requests` table exists in the Phase 1 schema and the Phase 10 "My
Requests" page needs populated history to avoid an empty-looking screen — consistent with the
"no empty screens (everything pre-seeded)" rule in master prompt section 0.7.
**Alternatives rejected**: leaving `leave_requests` empty until a later phase populates it —
would contradict "no empty screens" once that page is built.

### 2026-11-03 — Chunker prefixes each chunk with its article title (and section heading)
**Decision**: `app/rag/chunker.py` prepends `"{title} — {heading}"` to every chunk's stored
text, not just the raw body text.
**Reason**: chunks are retrieved and shown standalone (as citation sources in the UI, and as
cross-encoder rerank input) — a chunk that just says "Disconnect and reconnect the VPN client…"
with no title context is much weaker signal for both lexical/semantic retrieval and for a human
reading a cited source than one that says "VPN Error 619: causes and fix — Quick fixes…".
**Alternatives rejected**: storing raw body text only and relying on a UI-side join back to the
parent article's title — works for display, but weakens the chunk's own retrieval signal, which
matters more since ranking operates on `kb_chunks.text`/`tsv`/`embedding` directly.

### 2026-11-03 — Plain SQL migration files instead of Alembic
**Decision**: schema changes live in `backend/migrations/*.sql`, applied in order by a small
Python runner (`app/cli.py::migrate`) that tracks applied versions in a `schema_migrations`
table.
**Reason**: the master prompt explicitly allows "SQLAlchemy 2 + Alembic (or plain SQL migration
files)". Plain SQL is simpler to review, has zero extra dependency surface, and makes the
`vector(384)`/HNSW-specific DDL (which Alembic's autogenerate handles poorly) trivial to write
by hand.
**Alternatives rejected**: Alembic — adds a second source of migration truth and autogenerate
diffing that fights custom pgvector DDL for little benefit at this project's scale.

### 2026-11-03 — HNSW index with automatic ivfflat fallback
**Decision**: `kb_chunks.embedding` gets an `hnsw (embedding vector_cosine_ops)` index; if the
server's pgvector build doesn't support the `hnsw` access method, the migration runner catches
that specific error and retries with `ivfflat (embedding vector_cosine_ops) WITH (lists = 100)`.
**Reason**: HNSW is the faster, more accurate default (pgvector ≥0.5.0), but we don't control
which pgvector version is installed on the operator's Postgres server and must not fail the
whole Phase 1 setup over it.
**Alternatives rejected**: requiring HNSW unconditionally — too fragile across environments for
a demo that "must never fail on stage" (master prompt §0.7).

### 2026-11-03 — `.env` is filled in by the operator directly, never by the assistant
**Decision**: the assistant creates `.env.example` and a blank `.env` with placeholder values,
but never asks the user to paste credentials into chat and never reads `.env`'s contents back
into a response.
**Reason**: explicit operator instruction — database credentials are confidential and should not
pass through the chat transcript. This is stricter than, but compatible with, the master
prompt's "never write secrets into any MD file or the repo" rule.
**Alternatives rejected**: asking for credentials in chat to type them into `.env` directly —
rejected by the operator.

### 2026-11-03 — Pause for confirmation between phases
**Decision**: unlike the master prompt's default ("do not stop to ask for confirmation between
phases"), this session asks the operator before starting each new phase.
**Reason**: explicit operator instruction in the first message of the session, which takes
precedence per the master prompt's own meta-rule that explicit user instructions can override
its defaults.
**Alternatives rejected**: running all 12 phases unattended — would contradict a direct,
unambiguous operator request.

### 2026-11-03 — Poetry `packages = [{ include = "app" }]` instead of `package-mode = false`
**Decision**: `backend/pyproject.toml` declares the project as a real installable package
(`packages = [{ include = "app" }]`) rather than `package-mode = false`.
**Reason**: `package-mode = false` tells Poetry there is nothing to build/install for this
project, which silently disables `[tool.poetry.scripts]` entry points — `poetry run migrate`
failed with "No file/folder found for package helpdesk-ai-agents" until this was fixed. The
master prompt requires `poetry run migrate`/`seed`/`simulate-feedback`/`eval`/`dev` to work as
named commands, which needs the project packaged normally.
**Alternatives rejected**: invoking everything as `poetry run python -m app.cli <cmd>` —
works, but doesn't match the exact command names the master prompt and `docs/05_RUNBOOK.md`
specify.

### 2026-11-03 — `tenacity` pinned as `>=8.1.0,<9.0.0` instead of `9.0.0`
**Decision**: loosened from the master prompt's implicit "pin exact versions" preference.
**Reason**: `langchain-core==0.3.10` requires `tenacity<9.0.0`; pinning `tenacity==9.0.0` made
Poetry's resolver report the dependency set unsatisfiable. `>=8.1.0,<9.0.0` is still a narrow,
pinned range, just not a single exact version.
**Alternatives rejected**: pinning `tenacity==9.0.0` and dropping `langchain-core` — rejected,
`langchain-core` is required by the tech stack spec for LangGraph's typed state/graph primitives.
