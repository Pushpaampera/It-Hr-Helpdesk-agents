# 04 — Frontend

Routes table updated 2026-11-23 against `src/routes.tsx` and `src/layouts/navItems.ts`. The
"Structure" section below is mostly the Phase 5-11 description and is partly historical: the 3D
robots/orbs/agent desks were removed (2026-11-18, only `src/three/HeroOrbit.tsx` remains), the
colours are now Ampera navy + magenta (`src/design/tokens.css`), and the Team page is gone.
`docs/07_CHANGELOG.md` has every later change.

## Routes
Every role lands on `/app/overview` after signing in. A page a role can't use redirects to
Overview (`RequireAuth.tsx`); the backend enforces the same rules.
| Path | Page | Who | Notes |
|------|------|-----|-------|
| `/` | `Landing` | public | Navy hero with the 3D orbit (`HeroOrbit`), At a glance, About, How it works, What you can do, Meet the AI agents (the "Ready to try it?" card was removed 2026-11-27; Sign in is in the header). |
| `/login` | `Login` | public | Email/password + demo-account picker; **Forgot password?** link (carries the typed email to `/forgot-password`). One session per browser (localStorage), shared by every tab; a sign-in / sign-out in one tab reloads the others. |
| `/change-password` | `ChangePassword` | signed in | Choose a new password; forced after signing in with a temporary password. |
| `/forgot-password` | `ForgotPassword` | public | "Forgot password?" (2026-11-27): work email → 6-digit code → code + new password on the same page (`components/PasswordRules.tsx`, shared with `/change-password`) → back to sign in. "Ask IT support to help me sign in" when the inbox can't be opened. Replies never say whether the account exists; focus moves to each step's heading. |
| `/app/overview` | `Overview` | all | Different per role (`pages/dashboard/Overview.tsx` + `components/dashboard/RoleOverviews.tsx`): IT support / HR / admin Overviews end with "Your recent chats" (`components/dashboard/RecentChats.tsx`: newest 6, "Ticket help" tag, opens `/app/assistant?c=<id>`; a ticket chat reopens with the ticket attached); employee self-service home (its "Recent activity" rows are links: a chat shows its name + a preview of the AI's last answer and opens `/app/assistant?c=<id>`, a ticket opens `/app/tickets?ticket=<id>`); manager: their team, who's away and requests waiting for them (`ManagerOverview`, `/api/manager/overview`); IT support queue (`ItSupportOverview`); HR tiles + who's away (`HrOverview`); admin help requests + system health (`AdminHelpRequests`, `AdminHealth`). |
| `/app/assistant` | `Assistant` | all | Chat with the agent team (`POST /api/chat/stream`, SSE), live agent panel, Markdown answers, voice input + read-aloud, role welcome + side panel. `?c=<id>` reopens one of your own chats (both sides; no feedback stars on past answers) and you can carry on; "New chat" button once a chat has messages; a removed chat (only the 10 most recent are kept) gets a clear message, and a 404 while sending starts a new chat next time. **Staff (IT / HR / admin)**: each message first goes to `/api/staff-assistant/ask` (`auto`); work questions (ticket number, `?ticket=<id>` from a ticket's "Ask the Assistant how to solve this ticket", someone else's problem, follow-ups) are answered there by the IT Support Agent / the HR Support Agent with sources (`WorkSources`), and a named ticket stays attached ("About ticket TCK-… ×"); everything else streams as for employees. Employees never call it. |
| `/app/tickets` | `Tickets` | all | Role-scoped lists; take, reply, ask an admin, internal notes, resolve; "HelpDesk password" box (confirm it's them → Issue temporary password) on "can't sign in" tickets from the sign-in page; files on messages (Attach files in the message box, picture previews, Download, Remove with a confirm dialog); Extend deadline (staff) and the exact due date; the list is 25 at a time (`Pager`, `/api/tickets/paged`); "Following" filter and People following (CC). **Raise a ticket** button (`?new=1`): the form to raise an IT / HR ticket without the AI (`POST /api/tickets`); staff can raise it for someone else. |
| `/app/hr-support` | `TalkToHr` | employee, it_support | Private channel to HR (`/api/hr-cases`). |
| `/app/hr-cases` | `HrCases` | hr | Private Cases (HR only, not admin). |
| `/app/people` | `People` | admin | Add people (temporary password shown once, 7 days), edit details and role (no personal email, no reset button: forgotten passwords go through Forgot password? or an IT ticket), Deactivate / Reactivate (`/api/admin/users`). |
| `/app/approvals` | `Approvals` | manager, admin | Access requests (`POST /api/approvals/{id}/decide`; **POST**, not PATCH). A manager sees only requests addressed to them (their own team); admin has "Waiting for me" / "All admins" and can decide any. A resent request shows its attempt and the earlier reason. |
| `/app/profile` | `Profile` | all | My profile (opened by clicking your name in the sidebar): read-only details with icons, manager / team size, previous sign-in, Change password (form opens on click), Email me switch and desktop pop-ups (`/api/profile`). |
| `/app/my-requests` | `MyRequests` | all | Tracker of everything I asked for: tickets, access requests and leave, with steps and a timeline (`/api/track`); "Send again with more detail" on a refused access request (`/resubmit`). |
| `/app/hr-insights` | `HrInsights` | hr | "HR Dashboard": leave approvals, who's away. |
| `/app/kb` | `KnowledgeBase` | hr, it_support, admin | "Company Policies": HR see only HR policies and IT support only IT policies (no department choice for them); admin sees both. List, search/compare/read, Add a policy, Update (add to it / replace it), Remove and earlier versions (`/api/kb/articles*`). `?article=<id>` opens a policy (notification links). |
| `/app/reports` | `Reports` | hr, admin | Period filter (30/90/180/365 days), team filter (admin only; HR always HR), summary cards, monthly charts (solved by AI vs needed a person, AI-solved rate, AI cost), tickets by team/status/priority/category, month-by-month table, Download CSV / Excel (`/api/reports/*`). |
| `/app/control-room` | `ControlRoom` | admin | Per-agent 24 h health tiles and **Live activity**: one row per question (who, question, the agents that worked on it, outcome), refreshed when the live stream (`GET /api/agents/live`) reports activity; **Replay** opens a run's full timeline. |
| `/app/reinforcement-lab` | `ReinforcementLab` | admin | The strategy learner's state (`GET /api/bandit/stats`). |
| `/app/evaluation` | `Evaluation` | admin | Run and inspect the 70-question golden set. |
| `/app/costs` | `Costs` | admin | Token/$ spend (`GET /api/costs`). |
| `/app/audit-log` | `AuditLog` | admin | Summary cards (total, last 24 h, people, changes; `/audit-log/overview`), filters (time: 24 h / 7 d / 30 d / all / custom; Who; Event type; search; Clear), table When · Who · Event (badge + sentence) · Target · Details, Load more, "N new events · Show", Refresh, Export CSV (`/audit-log/export.csv`). Details panel: who / what / where / why with a Before / After table. Routine sign-ins and sign-outs are recorded but not shown. |

## Structure
- `src/main.tsx` — React root, wraps `<App>` in `<BrowserRouter>`, imports `design/global.css`.
- `src/App.tsx` — renders `<AppRoutes>`.
- `src/routes.tsx` — `react-router-dom` route table.
- `src/design/tokens.css` — CSS variables: base surface colors (`--bg: #05060f` dark "AI
  operations room"), the 8 agent identity colors (Supervisor violet `#8B5CF6`, IT cyan
  `#22D3EE`, HR pink `#F472B6`, Action amber `#FBBF24`, Ticketing coral `#FB7185`, Feedback
  green `#34D399`, Knowledge blue `#60A5FA`, Guard red `#F87171`), typography
  (`--font-heading`/`--font-body`/`--font-mono`), spacing/radius/shadow/motion scales, and a
  `[data-reduce-motion="true"]` global override.
- `src/design/global.css` — font imports (`@fontsource`, installed locally, no network font
  loading), base element resets, `.glass-panel` utility class.
- `src/design/motion.ts` — shared Framer Motion variants (`fadeUp`, `staggerContainer`).
  "Stop animations" turns every framer-motion animation off through `uiStore`
  (`MotionGlobalConfig.skipAnimations`).
- `src/store/uiStore.ts` (Phase 5) — global `reduceMotion` (persisted, syncs
  `<html data-reduce-motion>`) and `tabVisible` (from `visibilitychange`, read by `Scene`).
  Since 2026-11-27 it also sets framer-motion's `MotionGlobalConfig.skipAnimations` from
  `reduceMotion`, so "Stop animations" stops the JavaScript animations too (page fades, cards).
- `src/store/authStore.ts` (Phase 5) — JWT + logged-in `User`, persisted to `localStorage`;
  `login`/`logout`/`refreshMe` call the Phase 4 `/api/auth/*` endpoints via `api/client.ts`.
- `src/api/client.ts` / `src/api/types.ts` (Phase 5) — `apiFetch`/`apiGet`/`apiPost`/`apiPatch`
  (attaches the bearer token, normalizes FastAPI error responses, logs out on `401`) and the
  typed response shapes every later page will reuse. `types.ts` grew the full `ChatEvent`
  discriminated union in Phase 9.
- `src/api/sse.ts` (Phase 9) — manual SSE client for `POST /api/chat/stream` (native
  `EventSource` can't do POST + auth headers). Normalizes `\r\n` → `\n` before splitting frames
  — sse-starlette's actual line ending, found the hard way (see `docs/phases/PHASE_09.md`).
- ~~`src/three/Scene.tsx`, `AgentOrb.tsx`, `DataPulse.tsx`, `ParticleField.tsx`~~ (Phase 5) —
  **removed** with the 3D agent scene. The only 3D left is `src/three/HeroOrbit.tsx` on the
  landing page.
- ~~`src/components/ReduceMotionToggle.tsx`~~ (Phase 5) — **replaced** by
  `src/components/AccessibilityPanel.tsx` ("Stop animations" and the other accessibility
  settings).
- `src/components/ui/{Button,Badge,Panel}.tsx` (Phase 5) — hand-rolled UI atoms (no UI kit, no
  Tailwind), styled from the CSS variable tokens.
- `src/components/ui/TextField.tsx` (Phase 7) — hand-rolled labeled input.
- `src/components/Reveal.tsx` (Phase 6) — scroll-triggered fade-up wrapper (`whileInView`,
  once). Renders a plain `<div>` with no Framer Motion component at all under reduced motion —
  see the Phase 6 decision log entry on why this is the pattern to copy, not the conditional-
  prop approach that briefly shipped broken.
- `src/components/RequireAuth.tsx` (Phase 7) — route guard; redirects to `/login` (remembering
  the attempted destination in router state) when `authStore.isAuthenticated` is false. Since
  2026-11-27 it also sends every role (not only IT support) to the Overview from a page outside
  their sidebar (`NAV_ITEMS[].roles`). `authStore.signOut` (the Sign out button) tells the server
  first so the sign-out is audited; `logout` is the silent version for expired sessions. Every
  real dashboard route Phase 8+ adds should wrap in this the same way `/app` does.
- `src/layouts/DashboardLayout.tsx` + `.module.css` (Phase 8) — the persistent `/app/*` shell:
  sidebar (nav + user card), top bar (notification bell, `AccessibilityPanel`), `<Outlet>`. Collapses to an
  off-canvas drawer under 860px — the first real `@media` breakpoint in the project, hence the
  first `.module.css` file (CLAUDE.md sanctions "CSS variables + CSS modules"; every other page
  still uses inline styles).
- `src/layouts/navItems.ts` (Phase 8) — the role-aware nav table from
  `docs/00_PROJECT_OVERVIEW.md`'s role list. Every entry's `implemented` flag is `true` as of
  Phase 11 — there is no longer a disabled "Soon" row anywhere in the nav.
- `src/api/sse.ts`'s `streamGetSSE` (Phase 11) — a GET sibling of the Phase 9 `streamSSE`
  (POST-only), for `GET /api/agents/live`'s always-on feed; native `EventSource` still can't
  carry the bearer header even on a GET.
- `src/pages/Landing.tsx` (Phase 6) — the real landing page.
- `src/pages/Login.tsx` (Phase 7) — real login form + demo-account quick-picker, calls
  `authStore.login()`, redirects on success/if-already-authenticated.
- `src/pages/dashboard/Overview.tsx` (Phase 8) — the first real dashboard page and the first use
  of `recharts` (a day-one dependency, unused until now).
- `src/pages/dashboard/Assistant.tsx` (Phase 9) — the real chat UI; see the event mapping below.
- `src/components/chat/AgentActivityPanel.tsx` (Phase 9; flat since the 3D scene was removed) —
  "Assistant activity": each of the seven agents (`AgentAvatar` + name) with its state in words
  (Working / Done / Waiting), and a step-by-step log, driven only by real SSE events.
- `src/components/chat/FeedbackWidget.tsx` (Phase 9) — star rating, posts to `POST
  /api/feedback`.
- `src/pages/dashboard/Tickets.tsx` (Phase 10) — role-scoped ticket list with status filter
  chips, a detail side panel with the real event timeline, inline staff status/priority edits.
  Files (2026-11-27): `FilePicker` (Attach files: type / size / count checked before sending, the
  same limits as `backend/app/ticket_files.py`), `Attachments` / `AttachmentItem` (pictures are
  fetched with the sign-in token via `apiBlob` and previewed from a temporary blob URL that is
  released afterwards; Download via `saveBlob`; Remove through `ConfirmModal`).
  Deadlines (2026-11-27): "Extend deadline…" form in `ManageControls` (`EXTEND_OPTIONS` 4 hours
  to 90 days, previews the new date or warns that it's still in the past, reason required),
  `dueDate()` shows the exact deadline next to "Due in …" for staff.
  Pages (2026-11-27): the list loads `/api/tickets/paged` (25 at a time); a new scope or status
  filter goes back to page 1; if a change empties the last page it moves to the new last page.
  Followers (2026-11-27): `FollowersSection` (add by name search, remove, a follower's "Stop
  following"), a "Following" scope chip for every role ("My tickets" for employees), "· following"
  in the list.
  Raise a ticket (2026-11-30): `RaiseTicketPanel` opens beside the list (`?new=1`), with team
  (IT support / HR), topic (`FORM_TOPICS`, the same list as the server), subject, description,
  priority with its deadline ("due within 1 day"; urgent for staff only), files (`FilePicker`), and
  for staff "Raising it for someone else?" (name search, `GET /api/tickets/requesters`). Sent with
  `apiUploadFiles("/tickets", …)`; the new ticket opens straight after. On a form ticket, staff see
  "How it was raised" in place of "What the AI already tried". The assistant's side panel
  (`components/chat/RoleSidePanel.tsx`) links to it: "Raise a ticket yourself".
  Follow-up history lines (2026-11-30): "sent a reminder", "sent an overdue reminder", "escalated it".
- `src/notifications/FollowUpToast.tsx` (2026-11-30) — the in-page pop-up for ticket follow-up
  (`ticket_due_soon`, `ticket_overdue`, `ticket_escalated`, `ticket_flagged`), shown by the bell
  for new ones while HelpDesk is in front (desktop pop-ups cover other tabs / apps). Open ticket /
  Later / ×, "And N more in the bell"; no animation and it never takes focus.
- `src/components/ui/Pager.tsx` (2026-11-27) — "Showing 26–50 of 340" (announced to screen
  readers) with Previous / Next and "Page 2 of 14", shown under a long list (Tickets, Audit Log).
- `src/pages/dashboard/Approvals.tsx` (Phase 10) — approval list by status, decide
  (approve/reject) via `POST /api/approvals/{id}/decide`.
- ~~`src/pages/dashboard/Team.tsx`~~ (Phase 10) — **removed 2026-11-20** with the old manager role.
- **Desktop pop-ups (2026-11-28)**: `notifications/desktopAlerts.ts` + `DesktopAlertsToggle.tsx`;
  the bell calls `showDesktopAlerts` for notifications new since its last check (ids it has seen
  in `knownIds`). Per-browser setting `helpdesk.desktopAlerts`; shown ids `helpdesk.desktopAlerts.shown`.
  Unread count for the tab title: `store/unreadStore.ts`.
- **My requests = tracker (2026-11-28)**: `pages/dashboard/MyRequests.tsx` lists `GET /api/track`
  (tickets, access, leave) with filters In progress / Finished / All, one compact row each (kind
  icon, title, step bar `<ol>` with states in words, status badge, Details disclosure with the
  timeline, "Open ticket" link, and the unchanged "Send again with more detail" for a rejected
  access request). Styles `.track__*` in `global.css`; under 900 px the step bar goes under the title.
- **Audit Log redesign (2026-11-29)**: `pages/dashboard/AuditLog.tsx`, laid out like the recruitment
  tool's audit screen: four summary cards, filters (time range 24 hours / 7 days / 30 days / all /
  custom dates, Who, Event type grouped by area, search, Clear filters), the event table (When,
  Who, Event = coloured badge + sentence, Target, Details), "Load more", Refresh, Export CSV, a
  "N new events · Show" pill from the 15-second live check, and a details side panel (modal dialog:
  Who, When, Where, Affected, Why, What changed Before → After, more details). Styles `.audit__*` in
  `global.css` (the scroll box is `position: relative` so screen-reader-only row text can't widen
  the page). Routine sign-ins are not shown.
- **Back arrow (2026-11-28)**: `DashboardHeader`'s arrow goes back to the previous app page
  (`layouts/appHistory.ts`: `recordAppPage` is called by `DashboardLayout` on each page,
  `canGoBackInApp`), else to Overview. The Assistant keeps the open chat in `?c=` and in
  sessionStorage (`helpdesk.openChat.<userId>`) until "New chat".
- **My profile (2026-11-28)**: `src/pages/dashboard/Profile.tsx`, route `/app/profile`, every
  role; not in `navItems.ts` (so `RequireAuth` lets everyone in). Opened from the name card at the
  bottom of the sidebar (`DashboardLayout.tsx`, a `NavLink` styled `.profileLink`). On one screen
  (redesigned the same day): a header card (initials, name, job, role and what it can do), detail
  tiles with icons (a read-only `<dl>`: email, department, job title, reports to, team for managers,
  member since), then a Password card (form opens on "Change password"; `PasswordRules`,
  `authStore.changePassword`; previous sign-in) and an Email notifications card (a three-way radio
  switch from `EMAIL_CHOICES`, exported by `NotificationBell.tsx`). Styles `.profile__tiles`,
  `.profile__cards`, `.profile__segments` in `global.css`.
- **Manager role (2026-11-28)**: `navItems.ts` gives `manager` the employee pages plus Approvals.
  Their Overview is `ManagerOverview` in `components/dashboard/RoleOverviews.tsx` (four tiles:
  waiting for your approval, away today, away in the next 30 days, people in your team; then
  "Waiting for your approval" with Review buttons, "Your recent decisions", "Who's away" grouped
  Today / Next 7 days / Later, "Your team" cards with In today / Away until), followed by
  `RecentChats`. Tiles go 2 × 2 without icons under 600 px (`.manager-tiles` in `global.css`).
  `Approvals.tsx` hides the "Waiting for me / All requests" switch for managers and shows admins
  who each request waits on. `PersonForm.tsx` has the Manager role and a "Reports to" select.
- `src/pages/dashboard/HrInsights.tsx` (Phase 10) — company-wide headcount/leave-balance/
  upcoming-leave stats plus a live pending-leave-request decide list.
- `src/pages/dashboard/KnowledgeBase.tsx` (Phase 10) — search/compare-strategies/article-reader
  over the real RAG knowledge base; the "Compare strategies" view is the same lexical/semantic/
  hybrid comparison the bandit picks between. Since 2026-11-25 it also lists every policy and
  lets HR / IT support / admin manage theirs (Update, Remove, Earlier versions).
- `src/components/policies/PolicyForm.tsx` (2026-11-25) — the Add a policy / Update form: title,
  category (existing ones suggested), text typed or read from an uploaded file
  (`POST /api/kb/extract-text` fills the box; nothing is saved until Save), "Add to the existing
  policy" or "Replace the whole text", "Let everyone know".
- `src/pages/dashboard/ControlRoom.tsx` (Phase 11) — per-agent 24h health cards, an always-on
  live feed over `GET /api/agents/live` (via `streamGetSSE`), and a recent-runs table with a
  Replay panel (`GET /api/runs/{id}/events`).
- `src/pages/dashboard/ReinforcementLab.tsx` (Phase 11) — the LinUCB bandit's real state: per-
  arm pulls/reward, cumulative regret, a reward-over-time `recharts` line chart, context win
  rates.
- `src/pages/dashboard/Evaluation.tsx` (Phase 11) — triggers a real synchronous 70-question
  golden-set run and drills into any past run's full per-question breakdown.
- `src/pages/dashboard/Costs.tsx` (Phase 11) — token/$ spend totals, a daily chart, by-route/
  by-model breakdowns. Its "by route" list keys rows by array index, not the backend's `route`
  value — two distinct backend groups (`NULL` and literal `'OTHER'`) both display as `"OTHER"`,
  a real duplicate-key bug caught via live browser testing (`docs/phases/PHASE_11.md`).
- `src/pages/dashboard/AuditLog.tsx` (Phase 11) — the real `audit_log` table, filterable by
  action.
- `src/pages/dashboard/Reports.tsx` (2026-11-23) — the Reports page (HR + admin). Every chart has
  a hidden `ChartTable` for screen readers, plus a visible month-by-month table. Downloads use
  `apiDownload` in `src/api/client.ts` (fetch with the bearer token → blob → save under the
  server's filename), because a plain link can't send the Authorization header.
- ~~`src/three/RoboCompanion.tsx`~~ (2026-11-04) — **removed**: the operator rejected the robot
  scene (CLAUDE.md); don't bring it back.
- `src/components/ui/ConfirmModal.tsx` (2026-11-04) — a full-screen confirmation overlay for
  consequential, hard-to-undo actions. Used by Approvals and HR Insights' leave decisions so a
  stray click on Approve/Reject can't fire the real decision without a second, explained
  confirmation step.
- `src/assets/ampera-logo.png` (2026-11-04) — the real Ampera logo, pulled from amperadei.com's
  own asset URL, used in the Landing header and dashboard sidebar next to a "Helpdesk" wordmark
  styled in the same brand purple/weight (see `docs/06_DECISIONS.md` for how the real brand
  colors were extracted, as a correction to an initially-invented palette).

## Design tokens already decided (ahead of Phase 5, so later phases don't redo this)
Dark graphite background, glassmorphism panels (`.glass-panel`: translucent + blurred + 1px
subtle border + panel shadow), agent colors anchored to the real Ampera brand purple/steel-blue
(`--accent-primary: #7C70AF`, `--accent-secondary: #BDCFD6` — see `docs/06_DECISIONS.md`'s
2026-11-04 rebrand entry; this replaced an earlier violet/pink/cyan palette and a brief
orange-"robotics" palette, neither of which is current).

## Frontend ↔ event mapping (live as of Phase 9 — see docs/01_ARCHITECTURE.md and
docs/phases/PHASE_09.md)
- `handoff` events → the receiving agent shows as working in `AgentActivityPanel`, and the
  hand-off is written in the step log. **Live.**
- Each agent shows "Working" while it has an in-flight `agent_event`
  (`started`/`working`/`retrieving`/`tool_call`) for the current run, then "Done". **Live.**
- `token` events stream into the assistant message bubble live; the `final` event replaces it
  with the canonical answer + sources + ticket number. **Live.**
- `approval_required` → a visible "waiting on a human" banner; the still-open SSE connection
  delivers `final` automatically once a manager decides elsewhere. **Live** — Phase 10's
  Approvals page (`/app/approvals`) now gives that decision a real in-app UI too.
- `final` + a 1-5 star rating → `FeedbackWidget`, posts to `POST /api/feedback`. **Live.**
- `agent_event` with `status: "retrieving"` highlighting a specific KB chunk (a dedicated
  `KnowledgeCore` visual, not just the caption log) is **not** built — deferred, not required for
  the current demo script.
