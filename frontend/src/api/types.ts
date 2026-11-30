/** Shapes mirrored from the backend's Pydantic response models (see docs/03_BACKEND.md's
 * endpoint table). Kept minimal — only the fields pages built so far actually read. */
/** There is no manager role: IT support only works IT tickets; admins approve system access. */
export type Role = "employee" | "manager" | "it_support" | "hr" | "admin";

export type User = {
  id: string;
  name: string;
  email: string;
  role: Role;
  department: string;
  title: string;
  manager_id: string | null;
  /** Signed in with a temporary password: only the "choose a new password" screen is allowed. */
  must_change_password?: boolean;
};

export type LoginResponse = {
  access_token: string;
  token_type: string;
  user: User;
};


// GET /api/analytics/kpis (hr/admin only)
export type Kpis = {
  total_runs: number;
  resolved_runs: number;
  escalated_runs: number;
  resolved_rate: number;
  escalation_rate: number;
  avg_latency_ms: number;
  total_cost_usd: number;
  avg_rating: number;
  total_feedback: number;
  open_tickets: number;
  pending_approvals: number;
};

// GET /api/analytics/timeseries (hr/admin only)
export type TimeseriesPoint = {
  day: string;
  total_runs: number;
  resolved_runs: number;
  escalated_runs: number;
  avg_rating: number | null;
};

// GET /api/tickets
export type TicketSummary = {
  id: string;
  number: string;
  user_id: string;
  user_name: string;
  category: string;
  priority: string;
  status: string;
  summary: string;
  assignee_id: string | null;
  assignee_name: string | null;
  /** Set while status is "waiting": who the ticket is waiting on. */
  waiting_on: "employee" | "admin" | null;
  resolved_at: string | null;
  created_at: string;
  /** Response-time target from the priority (urgent 4h, high 8h, medium 24h, low 72h). */
  due_at: string;
  overdue: boolean;
  user_department?: string;
  open_consults?: number;
  run_id?: string | null;
  /** True when this person follows the ticket (CC) rather than raising or working it. */
  following?: boolean;
};

// GET /api/conversations
export type ConversationSummary = {
  id: string;
  /** Named after the person's first question. */
  title: string;
  status: string;
  created_at: string;
  /** The newest message's time (or created_at when there are none). The list is sorted by it. */
  last_activity_at: string;
  last_message: string | null;
  /** The assistant's latest message: what the Overview previews. */
  last_reply: string | null;
  message_count: number;
  /** The chat ended in a support ticket. */
  has_ticket: boolean;
  /** Staff got help with their work (a ticket or an employee's problem) in this chat. */
  work_help?: boolean;
};

// POST /api/conversations
export type Conversation = {
  id: string;
  user_id: string;
  title: string;
  status: string;
  created_at: string;
};

// GET /api/conversations/{id}
export type StoredMessage = {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  routed_to: string | null;
  sources: ChatSource[];
  created_at: string;
};
export type ConversationDetail = { conversation: Conversation; messages: StoredMessage[] };

// POST /api/staff-assistant/ask: second-level help for IT support, HR and admins
export type StaffSource = { label: string; kind: "guide" | "solved_ticket" | "ticket"; title: string; id: string; dept?: string };
export type StaffAnswer = {
  /** Markdown. Every step ends with its label ([G1], [S1], [T], [P]) and, when written by the AI,
   * is followed by the exact words it is based on (checked by the server). */
  answer: string;
  /** Only the guides / past tickets the answer actually uses. */
  sources: StaffSource[];
  grounded: boolean;
  /** False when the company's data had nothing on this. */
  found: boolean;
  /** AI suggestions left out because they weren't backed by a source. */
  dropped?: number;
  used: { guides: number; solved_tickets: number; ticket: boolean; records: boolean };
  model?: string;
  dept: "IT" | "HR" | null;
};

// POST /api/chat/stream — SSE event schema, see docs/01_ARCHITECTURE.md.
export type ChatSource = { chunk_id: string; article_id: string; title: string; score: number };

export type AgentEventPayload = {
  type: "agent_event";
  run_id: string;
  seq: number;
  agent: string;
  status: "started" | "working" | "tool_call" | "retrieving" | "completed" | "handoff" | "error";
  action: string | null;
  caption: string;
  detail: Record<string, unknown>;
  model: string | null;
  latency_ms: number | null;
  tokens_in: number;
  tokens_out: number;
  ts: string;
};

export type HandoffEventPayload = {
  type: "handoff";
  run_id: string;
  seq: number;
  from: string;
  to: string;
  reason: string;
  caption: string;
  ts: string;
};

export type TokenEventPayload = { type: "token"; run_id: string; seq: number; text: string; ts: string };

export type ApprovalRequiredEventPayload = {
  type: "approval_required";
  run_id: string;
  seq: number;
  approval_id: string;
  approver_name: string;
  system: string;
  caption: string;
  ts: string;
};

export type FinalEventPayload = {
  type: "final";
  /** null for a private HR matter: those are answered without creating an agent run. */
  run_id: string | null;
  seq: number;
  answer: string;
  sources: ChatSource[];
  /** Which agent authored the answer — "it_support"/"hr_policy"/etc, or null for a guard block
   * or an unanswerable-question ticket with no specialist answer. Used to show that agent's
   * avatar/name on the chat bubble (the AI Assistant "Agent Workroom" redesign). */
  route: string | null;
  resolved: boolean;
  ticket_number: string | null;
  /** Who wrote the answer when it isn't the route's specialist ("action" = the Task Action Agent for a password
   * reset, "ticketing" = the Ticket Agent when a blocked reset became a ticket). */
  agent?: string | null;
  /** Set when the message was a private HR matter (complaint, conflict, personal issue): the
   * chat shows a "Talk to HR privately" card instead of handling it. */
  hr_redirect?: HrRedirect | null;
  /** Set when the assistant asked a clarifying question (a vague "I have an issue with my
   * laptop"): likely answers the chat shows as one-click replies. */
  suggestions?: string[];
  ts: string | null;
};

export type ErrorEventPayload = { type: "error"; run_id: string; seq: number; message: string; ts: string };

export type ConfirmationRequiredEventPayload = {
  type: "confirmation_required";
  run_id: string;
  seq: number;
  prompt: string;
  gate: ConfirmationGate;
  sources: ChatSource[];
  caption: string;
  /** Who is asking ("action" = the Task Action Agent, e.g. "which password?"); null leaves it to the route. */
  agent?: string | null;
  /** One-click answers, e.g. the accounts for "which password did you forget?". */
  options?: string[];
  ts: string;
};

/** resolution_confirm / ticket_offer take a yes or no; password_help_account asks which password
 * the person forgot (options), before the assistant raises an IT ticket for it. */
export type ConfirmationGate =
  | "resolution_confirm"
  | "ticket_offer"
  | "password_help_account"
  | "leave_type"
  | "leave_dates"
  | "leave_reason"
  | "leave_confirm";

export type ChatEvent =
  | AgentEventPayload
  | HandoffEventPayload
  | TokenEventPayload
  | ApprovalRequiredEventPayload
  | ConfirmationRequiredEventPayload
  | FinalEventPayload
  | ErrorEventPayload;

// POST /api/feedback
export type FeedbackResponse = { reward: number; updated_bandit: boolean };

// GET /api/tickets/{id}
export type TicketEvent = {
  id: string;
  actor: string;
  type: string;
  note: string | null;
  author_id: string | null;
  /** "internal" = staff only; the employee never receives these. */
  visibility: "public" | "internal";
  created_at: string;
  /** Files sent with this message (names and sizes only; the file itself is downloaded on demand). */
  attachments: TicketAttachment[];
};
/** A file on a ticket message. GET /api/tickets/{id}/attachments/{attachment_id} downloads it. */
export type TicketAttachment = {
  id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  uploaded_by_name: string;
  created_at: string;
  /** True for the person who added it, and for admins. */
  can_remove: boolean;
};
/** A question IT support / HR asked an admin about a ticket (staff only). */
export type TicketConsult = {
  id: string;
  target_role: "admin";
  question: string;
  answer: string | null;
  status: "open" | "answered";
  created_at: string;
  answered_at: string | null;
  requested_by: string;
  requested_by_name: string;
  answered_by_name: string | null;
};
export type TicketDetail = {
  ticket: TicketSummary & {
    resolution: string | null;
    /** What the AI tried before handing over (staff only). */
    context?: {
      original_question?: string; summary_note?: string; route?: string; sources?: { title?: string; source_name?: string }[];
      /** "password_help": a forgotten password the assistant raised (IT resets it in that system).
       * "helpdesk_password": "can't sign in" from the sign-in page: IT support can issue a temporary
       * HelpDesk password from the ticket. */
      kind?: string;
      /** For "password_help": which password (microsoft / windows / git / payroll / hr_portal / other). */
      account?: string;
      account_label?: string;
      /** "sign_in_page" when it was asked for without signing in; "form" when it was raised
       * directly with "Raise a ticket" (no AI). */
      source?: string;
      /** Form tickets: the topic picked, the subject, and who filled the form in (staff may raise one
       * for someone else). */
      topic?: string;
      subject?: string;
      raised_by_name?: string;
    };
  };
  events: TicketEvent[];
  consults: TicketConsult[];
  /** People following the ticket (CC): they can read it and get bell updates, nothing more. */
  followers: TicketFollower[];
  permissions: {
    can_manage: boolean; is_requester: boolean; staff_view: boolean; can_answer_consult: boolean;
    /** This person follows the ticket (read only). */
    is_follower: boolean;
    /** The requester or the team, on an IT / General ticket (never HR). */
    can_add_followers: boolean;
  };
};
export type TicketFollower = {
  user_id: string;
  name: string;
  department: string;
  title: string;
  added_by_name: string;
  created_at: string;
};
/** GET /api/tickets/{id}/followers/candidates — colleagues to add (no emails). */
export type FollowerCandidate = { id: string; name: string; department: string; title: string };
// GET /api/tickets/consults — admin: every question asked of an admin; others: the ones they asked
export type ConsultInboxItem = {
  id: string;
  ticket_id: string;
  ticket_number: string;
  ticket_summary: string;
  priority: string;
  target_role: "admin";
  question: string;
  answer: string | null;
  status: "open" | "answered";
  created_at: string;
  requested_by: string;
  requested_by_name: string;
  requested_by_role: Role;
};
// GET /api/tickets/staff
export type StaffMember = { id: string; name: string; role: Role; title: string; open_tickets: number };

// GET /api/approvals
export type Approval = {
  id: string;
  run_id: string | null;
  requester_id: string;
  requester_name: string;
  approver_id: string;
  /** Who it is addressed to: the requester's manager, else an admin. */
  approver_name: string | null;
  approver_role: Role | null;
  type: string;
  payload: Record<string, unknown>;
  status: string;
  comment: string | null;
  decided_at: string | null;
  created_at: string;
  /** Set when this is a resubmitted request: the rejected one it follows. */
  resubmitted_from: string | null;
  /** 1 = first try; 2 or 3 = sent again after a rejection. */
  attempt: number;
  /** For a resubmitted request: why the earlier attempt was rejected, and what it asked for. */
  previous_reason: string | null;
  previous_payload: Record<string, unknown> | null;
};
/** GET /api/approvals/mine — one of my own access requests. */
export type MyAccessRequest = {
  id: string;
  type: string;
  payload: { system?: string; access_level?: string; justification?: string };
  status: "pending" | "approved" | "rejected";
  /** The approver's note, or the reason for rejecting. */
  comment: string | null;
  decided_at: string | null;
  created_at: string;
  resubmitted_from: string | null;
  approver_name: string | null;
  /** This rejected request was already sent again. */
  resubmitted: boolean;
  attempt: number;
  can_resubmit: boolean;
};

// GET /api/hr/overview (hr/admin)
export type HrOverview = {
  headcount_by_department: { department: string; count: number }[];
  leave_requests_by_status: { pending: number; approved: number; rejected: number };
  leave_balances_by_type: { leave_type: string; total_days: number; used_days: number; utilization: number }[];
  upcoming_approved_leave: {
    id: string; user_id: string; user_name: string; leave_type: string;
    start_date: string; end_date: string; days: number;
  }[];
  /** The server's today (YYYY-MM-DD) and who is away on approved leave today. */
  today: string;
  on_leave_today: {
    id: string; user_id: string; user_name: string; department: string; leave_type: string;
    start_date: string; end_date: string; days: number;
  }[];
};

// GET /api/hr/leave-requests
export type LeaveRequest = {
  id: string;
  user_id: string;
  user_name: string;
  department: string;
  leave_type: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string | null;
  status: string;
  created_at: string;
};

// GET /api/kb/search, /api/kb/compare
export type KbResult = {
  chunk_id: string;
  article_id: string;
  title: string;
  dept: string;
  category: string;
  text: string;
  score: number;
};

// GET /api/kb/articles/{id}
export type KbChunk = { id: string; chunk_index: number; text: string; metadata: Record<string, unknown> };
export type KbArticle = {
  id: string;
  dept: string;
  category: string;
  title: string;
  body: string;
  error_codes: string[] | null;
  source_name: string | null;
  version: number;
  updated_at: string;
  created_at: string;
  /** Who last changed it on the Company Policies page; null for the original text. */
  updated_by_name?: string | null;
};
export type KbArticleDetail = { article: KbArticle; chunks: KbChunk[] };

// Managing policies on the Company Policies page (backend/app/routers/policies.py)
export type PolicyDept = "IT" | "HR";
// GET /api/kb/articles (HR, IT support, admin)
export type PolicySummary = {
  id: string;
  dept: PolicyDept;
  category: string;
  title: string;
  source_name: string;
  version: number;
  updated_at: string;
  updated_by_name: string | null;
  changed_in_app: boolean;
};
export type PolicyList = { policies: PolicySummary[]; manage_departments: PolicyDept[] };
// GET /api/kb/articles/{id}/versions
export type PolicyVersion = {
  version: number;
  title: string;
  category: string;
  body: string;
  source_name: string;
  written_by_name: string | null;
  written_at: string;
};
// POST /api/kb/extract-text
export type ExtractedPolicyText = { text: string; file_name: string; suggested_title: string };

// People / user administration (admin): /api/admin/users (backend/app/routers/users.py)
export type ManagedPerson = {
  id: string;
  name: string;
  email: string;
  role: Role;
  department: string;
  title: string;
  is_active: boolean;
  /** Still on a temporary password: hasn't chosen their own yet. */
  first_sign_in_pending: boolean;
  temp_password_expires_at: string | null;
  created_at: string;
  /** Who they report to (a manager, who approves their access requests). */
  manager_id: string | null;
  manager_name: string | null;
};
/** `managers`: the active managers, for the "Reports to" choice. */
export type PeopleResponse = { people: ManagedPerson[]; departments: string[]; managers: { id: string; name: string }[] };
/** Open tickets / HR cases put back in their team's queue (deactivated, or moved to another role). */
export type ReleasedWork = { tickets: string[]; hr_cases: string[] };
export type PersonCreated = { person: ManagedPerson; temporary_password: string; expires_at: string };
/** `requests_moved`: waiting access requests that now go to someone else (a new manager, or an admin). */
export type PersonChanged = { person: ManagedPerson; released: ReleasedWork; requests_moved?: { approval: string; to: string }[] };

// GET /api/agents/status
export type AgentStatus = { agent: string; name: string; job: string; events_24h: number; avg_latency_ms: number; errors_24h: number };

// GET /api/agents/runs (admin)
export type RunSummary = {
  id: string;
  user_id: string;
  user_name: string;
  query: string;
  route: string | null;
  status: string;
  total_latency_ms: number | null;
  cost_usd: number;
  created_at: string;
  /** The agents that handled it, in order (Control Room "Live activity"). */
  agents: string[];
  /** When its last step happened. */
  last_event_at: string | null;
};

// GET /api/runs/{id}/events (replay)
export type RunEventsResponse = { run_id: string; status: string; events: AgentEventPayload[] };

// GET /api/agents/live (SSE payload shape; user_id/user_name only present for admin viewers)
export type LiveAgentEvent = {
  run_id: string;
  seq: number;
  agent: string;
  status: string;
  action: string | null;
  caption: string;
  detail: Record<string, unknown>;
  model: string | null;
  latency_ms: number | null;
  ts: string;
  user_id?: string;
  user_name?: string;
};

// GET /api/bandit/stats (hr/admin)
export type BanditArm = { arm_id: string; name: string; config: Record<string, unknown>; pulls: number; avg_reward: number | null };
export type BanditStats = {
  arms: BanditArm[];
  total_pulls: number;
  best_arm: string | null;
  cumulative_regret: number | null;
  reward_over_time: { day: string; arm: string; avg_reward: number; pulls: number }[];
  context_win_rates: { dept: string | null; has_error_code: boolean; arm: string; n: number }[];
};

// GET /api/eval/runs, GET /api/eval/runs/{id}, POST /api/eval/run (admin)
export type EvalSummary = {
  total: number;
  passed: number;
  pass_rate: number;
  avg_correctness: number;
  by_route: Record<string, { total: number; passed: number }>;
};
export type EvalRun = { id: string; summary: EvalSummary; created_at: string };
export type EvalResult = {
  id: string;
  question_id: string;
  question: string;
  expected_route: string;
  actual_route: string | null;
  correctness: number;
  passed: boolean;
  details: Record<string, unknown>;
};
export type EvalRunDetail = EvalRun & { results: EvalResult[] };

// GET /api/costs (hr/admin)
export type CostsResponse = {
  total_cost_usd: number;
  total_tokens_in: number;
  total_tokens_out: number;
  total_runs: number;
  by_day: { day: string; cost_usd: number; tokens_in: number; tokens_out: number }[];
  by_route: { route: string; cost_usd: number; tokens_in: number; tokens_out: number; runs: number }[];
  by_model: { model: string; tokens: number; calls: number }[];
};

/** One page of a long list (GET /api/tickets/paged, /api/admin/audit-log/paged): `page` starts at
 * 1; `total` is the size of the whole (filtered) list. */
export type Paged<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
};

// GET /api/admin/audit-log, /api/admin/audit-log/paged, /api/admin/audit-log/actions (admin)
// GET /api/admin/audit-log(/paged): who did what, and when (backend/app/audit_text.py)
export type AuditLogEntry = {
  id: string;
  ts: string;
  actor_id: string | null;
  /** As they were at the time; "HelpDesk (automatic)" when the system did it. */
  actor_name: string;
  /** "Employee", "IT support", "HR", "Admin"; null for the system or the AI. */
  actor_role: string | null;
  action: string;
  /** A short name for the kind of event (the badge): "Access granted", "Ticket assigned". */
  event: string;
  category: string;
  category_label: string;
  target_type: string;
  /** What kind of thing it affected: "Person", "Ticket", "Access request"… */
  target_type_label: string;
  target_id: string | null;
  /** What it affected: "TCK-1008 · My monitor…", "Emma Employee", "Priya Sharma's read access to Power BI". */
  target_label: string | null;
  /** The sentence, without the subject: "Approved Emma Employee's annual leave, 22 Nov 2026 (1 day)". */
  text: string;
  /** An optional second line. */
  note: string | null;
  /** Badge colour: success (done / granted), danger (refused / blocked), info (hand-overs, edits). */
  tone: "success" | "danger" | "info" | "neutral";
  /** Details: who's email (current), where it happened, why (the reason given or the cause). */
  actor_email: string | null;
  where: string;
  why: string | null;
  /** Before → after (people changes). */
  changes: { field: string; before: string; after: string }[];
  /** Says why old / new values are missing, when they are. */
  changes_missing: string | null;
  /** [label, value] pairs the entry also knows (private words already removed by the server). */
  facts: [string, string][];
  ip: string | null;
};
export type AuditCategory = { key: string; label: string };
/** GET /api/admin/audit-log/overview: the Audit Log's summary cards and filter choices. */
export type AuditOverview = {
  summary: { total: number; last_24h: number; people: number; changes: number };
  actors: { id: string; name: string; role: string | null }[];
  events: { action: string; label: string; category: string; category_label: string }[];
};

// ---------- Confidential HR cases (/api/hr-cases) ----------
// Visible only to the employee who raised the case and to HR. Never to IT support or admins.
export type HrCaseCategory =
  | "harassment" | "discrimination" | "colleague_conflict" | "manager_concern"
  | "misconduct" | "personal_wellbeing" | "safety" | "other";
export type HrCaseStatus = "received" | "in_review" | "waiting_on_employee" | "resolved" | "closed";

export type HrRedirect = {
  category: HrCaseCategory;
  category_label: string;
  urgent: boolean;
  crisis: boolean;
  hr_email: string;
};

export type HrContact = { email: string; phone: string | null; hours: string };

export type HrCase = {
  id: string;
  number: string;
  anonymous: boolean;
  category: HrCaseCategory;
  subject: string;
  description: string;
  people_involved: string | null;
  incident_date: string | null;
  urgency: "normal" | "urgent";
  preferred_contact: "portal" | "email" | "phone" | "in_person";
  status: HrCaseStatus;
  status_label: string;
  assigned_hr_id: string | null;
  assigned_hr_name: string | null;
  resolution_note: string | null;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
  reporter_name: string;
  reporter_email: string | null;
  reporter_department: string | null;
  last_activity_at: string | null;
  last_author_role: "employee" | "hr" | null;
  is_mine: boolean;
};

export type HrCaseMessage = {
  id: string;
  author_role: "employee" | "hr" | "system";
  author_name: string;
  body: string;
  created_at: string;
  is_mine: boolean;
};

export type HrCaseDetail = { case: HrCase; messages: HrCaseMessage[] };

export type AppNotification = {
  id: string;
  kind: string;
  title: string;
  body: string | null;
  link: string | null;
  email_status: "sent" | "failed" | "not_configured" | "not_requested" | "skipped";
  read: boolean;
  created_at: string;
};

export type NotificationList = { unread_count: number; items: AppNotification[] };

export type EmailPreference = "important" | "all" | "off";
export type NotificationPreferences = { email: EmailPreference; email_available: boolean };

// POST /api/tickets/{id}/temporary-password (IT support, "can't sign in" tickets from the sign-in page)
export type TemporaryPasswordResponse = { temporary_password: string; expires_at: string; ticket: TicketDetail };

// POST /api/auth/forgot-password and /it-help (no sign-in): the same reply whatever the email
export type ForgotPasswordReply = { message: string };

// GET /api/reports/summary | /monthly | /breakdown (hr/admin; HR always gets HR data only)
export type ReportTeam = "all" | "it" | "hr";
export type ReportDays = 30 | 90 | 180 | 365;
export type ReportSummary = {
  team: ReportTeam;
  days: ReportDays;
  generated_at: string;
  conversations: number;
  solved_by_ai: number;
  escalated_to_staff: number;
  /** null when no question ended in an answer or a ticket (nothing to measure). */
  ai_solved_rate: number | null;
  tickets_total: number;
  tickets_open: number;
  tickets_overdue: number;
  resolved_by_staff: number;
  avg_rating: number | null;
  ratings_count: number;
  ai_cost_usd: number;
  /** null when the team filter is IT (leave is HR data). */
  leave_requests: { total: number; pending: number; approved: number; rejected: number } | null;
};
export type ReportMonth = {
  month: string; // YYYY-MM
  conversations: number;
  solved_by_ai: number;
  escalated_to_staff: number;
  /** null when no question ended in an answer or a ticket (nothing to measure). */
  ai_solved_rate: number | null;
  tickets_created: number;
  tickets_resolved: number;
  avg_rating: number | null;
  ai_cost_usd: number;
  leave_requests: number | null;
};
export type ReportMonthly = { team: ReportTeam; days: ReportDays; months: ReportMonth[] };
export type ReportBreakdown = {
  team: ReportTeam;
  days: ReportDays;
  by_team: {
    team: string; conversations: number; solved_by_ai: number; escalated_to_staff: number; ai_solved_rate: number | null;
    tickets: number; open: number; overdue: number; resolved_by_staff: number;
  }[];
  by_status: { status: string; count: number }[];
  by_priority: { priority: string; count: number }[];
  by_category: { category: string; count: number }[];
};

/** GET /api/manager/overview: a manager's own team, who of them is away (approved leave only:
 * type and dates, never the reason) and the access requests waiting for their decision. */
export type ManagerTeamMember = {
  id: string; name: string; title: string | null; department: string | null;
  /** Set when they are on approved leave today: the last day of that leave. */
  away_until: string | null;
};
export type ManagerAway = { name: string; leave_type: string; start_date: string; end_date: string; days: number };
export type ManagerRequest = {
  id: string; requester_name: string; system: string | null; access_level: string | null; justification: string | null;
};
export type ManagerOverview = {
  today: string;
  away_days: number;
  team: ManagerTeamMember[];
  away: ManagerAway[];
  waiting: (ManagerRequest & { created_at: string })[];
  recent_decisions: (ManagerRequest & { status: "approved" | "rejected"; decided_at: string })[];
};

/** GET /api/profile: the signed-in person's own details (My profile, every role; read-only). */
export type MyProfile = {
  name: string;
  email: string;
  role: Role;
  department: string;
  title: string;
  joined_at: string;
  /** Who they report to, and whether that person still approves (an active manager). */
  manager_name: string | null;
  manager_approves: boolean;
  /** The sign-in before the current one. */
  previous_sign_in: string | null;
  /** Managers only: how many people report to them. */
  team_size: number | null;
};

/** GET /api/track: everything I asked for (My requests page): tickets, access and leave. */
export type TrackStep = { label: string; state: "done" | "current" | "todo" | "failed" };
export type TrackItem = {
  kind: "ticket" | "access" | "leave";
  id: string;
  title: string;
  /** Ticket number, system name, or number of days. */
  ref: string;
  created_at: string;
  updated_at: string;
  /** open = still going; done = solved / approved; declined = not approved. */
  state: "open" | "done" | "declined";
  status_label: string;
  steps: TrackStep[];
  timeline: { at: string; text: string }[];
  /** Tickets: the ticket page. */
  link: string | null;
  /** Access requests: the row from /approvals/mine (resubmitting a rejected one). */
  access: MyAccessRequest | null;
};
export type TrackResponse = { items: TrackItem[]; counts: { open: number; finished: number } };
