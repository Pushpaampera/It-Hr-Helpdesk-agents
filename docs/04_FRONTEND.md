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
| `/` | `Landing` | public | Navy hero with the 3D orbit (`HeroOrbit`), At a glance, About, How it works, What you can do, Meet the AI agents, "Ready to try it?" call to action. |
| `/login` | `Login` | public | Email/password + demo-account picker. One session per browser (localStorage), shared by every tab; a sign-in / sign-out in one tab reloads the others. |
| `/change-password` | `ChangePassword` | signed in | Choose a new password; forced after signing in with a temporary password. |
| `/app/overview` | `Overview` | all | Different per role (`pages/dashboard/Overview.tsx` + `components/dashboard/RoleOverviews.tsx`): employee self-service home; IT support queue (`ItSupportOverview`); HR tiles + who's away (`HrOverview`); admin help requests + system health (`AdminHelpRequests`, `AdminHealth`). |
| `/app/assistant` | `Assistant` | all | Chat with the agent team (`POST /api/chat/stream`, SSE), live agent panel, Markdown answers, voice input + read-aloud, role welcome + side panel. |
| `/app/tickets` | `Tickets` | all | Role-scoped lists; take, reply, ask an admin, internal notes, resolve; temporary passwords on password tickets; files on messages (Attach files in the message box, picture previews, Download, Remove with a confirm dialog); Extend deadline (staff) and the exact due date; the list is 25 at a time (`Pager`, `/api/tickets/paged`); "Following" filter and People following (CC). |
| `/app/password-resets` | `PasswordResets` | it_support, admin | Company account password resets (`/api/it/accounts`). |
| `/app/hr-support` | `TalkToHr` | employee, it_support | Private channel to HR (`/api/hr-cases`). |
| `/app/hr-cases` | `HrCases` | hr | Private Cases (HR only, not admin). |
| `/app/people` | `People` | admin | Add people (temporary password shown once, 7 days), edit details and role, Reset password (opens Password Resets on them via `?q=<email>`), Deactivate / Reactivate (`/api/admin/users`). |
| `/app/approvals` | `Approvals` | admin | Access requests (`POST /api/approvals/{id}/decide`; **POST**, not PATCH). "Waiting for me" / "All admins"; a resent request shows its attempt and the earlier reason. |
| `/app/my-requests` | `MyRequests` | all | My access requests: status, approver, reason if rejected; "Send again with more detail" (`/api/approvals/mine`, `/resubmit`). |
| `/app/hr-insights` | `HrInsights` | hr | "HR Dashboard": leave approvals, who's away. |
| `/app/kb` | `KnowledgeBase` | hr, it_support, admin | "Company Policies": HR see only HR policies and IT support only IT policies (no department choice for them); admin sees both. List, search/compare/read, Add a policy, Update (add to it / replace it), Remove and earlier versions (`/api/kb/articles*`). `?article=<id>` opens a policy (notification links). |
| `/app/reports` | `Reports` | hr, admin | Period filter (30/90/180/365 days), team filter (admin only; HR always HR), summary cards, monthly charts (solved by AI vs needed a person, AI-solved rate, AI cost), tickets by team/status/priority/category, month-by-month table, Download CSV / Excel (`/api/reports/*`). |
| `/app/control-room` | `ControlRoom` | admin | Live feed of agent activity (`GET /api/agents/live`), recent runs + replay. |
| `/app/reinforcement-lab` | `ReinforcementLab` | admin | The strategy learner's state (`GET /api/bandit/stats`). |
| `/app/evaluation` | `Evaluation` | admin | Run and inspect the 70-question golden set. |
| `/app/costs` | `Costs` | admin | Token/$ spend (`GET /api/costs`). |
| `/app/audit-log` | `AuditLog` | admin | The `audit_log` table, 25 at a time (`Pager`, `/api/admin/audit-log/paged`). |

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
- `src/design/motion.ts` — shared Framer Motion variants (`fadeUp`, `fadeIn`, `scaleIn`,
  `staggerContainer`, `slideInRight`) and `prefersReducedMotion()` (reads the same
  `data-reduce-motion` flag `uiStore` sets).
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
- `src/three/Scene.tsx` (Phase 5; `bloom` option added Phase 6) — shared `<Canvas>` wrapper:
  `dpr={[1, 2]}`, `frameloop` switches to `"demand"` when the tab is hidden, base lighting, and
  an opt-in `bloom` prop (`@react-three/postprocessing`'s `EffectComposer`/`Bloom`) for scenes
  worth the extra render pass — the landing hero is the first to use it.
- `src/three/AgentOrb.tsx` (Phase 5) — one agent's glowing sphere in its identity color
  (`AGENT_COLORS`, kept in sync by hand with `tokens.css`'s `--agent-*` values); idle rotation +
  an `active` pulse, both skipped under reduced motion.
- `src/three/DataPulse.tsx` (Phase 5) — a beam with a travelling particle fired by incrementing
  a `trigger` prop; the primitive behind the `handoff` → beam mapping below.
- `src/three/ParticleField.tsx` (Phase 5) — ambient background starfield, one `THREE.Points`
  draw call, hard-capped at 500 particles.
- `src/components/ReduceMotionToggle.tsx` (Phase 5) — the on-screen control for `uiStore`'s
  `reduceMotion` flag.
- `src/components/ui/{Button,Badge,Panel}.tsx` (Phase 5) — hand-rolled UI atoms (no UI kit, no
  Tailwind), styled from the CSS variable tokens.
- `src/components/ui/TextField.tsx` (Phase 7) — hand-rolled labeled input.
- `src/components/Reveal.tsx` (Phase 6) — scroll-triggered fade-up wrapper (`whileInView`,
  once). Renders a plain `<div>` with no Framer Motion component at all under reduced motion —
  see the Phase 6 decision log entry on why this is the pattern to copy, not the conditional-
  prop approach that briefly shipped broken.
- `src/components/RequireAuth.tsx` (Phase 7) — route guard; redirects to `/login` (remembering
  the attempted destination in router state) when `authStore.isAuthenticated` is false. Every
  real dashboard route Phase 8+ adds should wrap in this the same way `/app` does.
- `src/layouts/DashboardLayout.tsx` + `.module.css` (Phase 8) — the persistent `/app/*` shell:
  sidebar (nav + user card), top bar (`ReduceMotionToggle`), `<Outlet>`. Collapses to an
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
- `src/components/chat/AgentActivityPanel.tsx` (Phase 9) — live 3D visualization: all 7
  `AgentOrb`s in a row (tight `1.05` spacing — a wider spacing clipped the two outermost orbs
  outside this panel's narrow frustum, caught via a live screenshot), the in-flight agent's orb
  `active`, a `DataPulse` on each `handoff`, and a scrolling plain-English caption log.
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
- `src/components/ui/Pager.tsx` (2026-11-27) — "Showing 26–50 of 340" (announced to screen
  readers) with Previous / Next and "Page 2 of 14", shown under a long list (Tickets, Audit Log).
- `src/pages/dashboard/Approvals.tsx` (Phase 10) — approval list by status, decide
  (approve/reject) via `POST /api/approvals/{id}/decide`.
- `src/pages/dashboard/Team.tsx` (Phase 10) — a manager's direct reports as cards, each showing
  real open-ticket/pending-leave/last-activity signal.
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
- `src/three/RoboCompanion.tsx` (2026-11-04, post-Phase-12 rebrand) — a procedural low-poly
  robot built from Three.js primitives (no model file), with a real idle animation loop (bob,
  sway, head-turn, pulsing eye glow), respecting `reduceMotion`. Used in the Landing hero and
  twice on the AI Assistant page (the activity panel and the empty-chat state). Materials use
  low `metalness` with a faint emissive tint deliberately — high metalness with no environment
  map renders a body nearly invisible in a dim scene, found live.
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
- `handoff` events → `DataPulse` beams between the two agents' `AgentOrb`s (`AgentActivityPanel`
  increments that beam's `trigger` prop on each event). **Live.**
- Every `AgentOrb` toggles `active` (and its pulse) while that agent has an in-flight
  `agent_event` (`started`/`working`/`retrieving`/`tool_call`) for the current run. **Live.**
- `token` events stream into the assistant message bubble live; the `final` event replaces it
  with the canonical answer + sources + ticket number. **Live.**
- `approval_required` → a visible "waiting on a human" banner; the still-open SSE connection
  delivers `final` automatically once a manager decides elsewhere. **Live** — Phase 10's
  Approvals page (`/app/approvals`) now gives that decision a real in-app UI too.
- `final` + a 1-5 star rating → `FeedbackWidget`, posts to `POST /api/feedback`. **Live.**
- `agent_event` with `status: "retrieving"` highlighting a specific KB chunk (a dedicated
  `KnowledgeCore` visual, not just the caption log) is **not** built — deferred, not required for
  the current demo script.
