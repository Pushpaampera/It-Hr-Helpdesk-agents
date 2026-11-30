/** Tickets: where a person takes over from the AI.
 *
 * Employees see their own tickets: who is working on it, any question IT/HR asked them (they
 * answer in the reply box), and what fixed it. Replying to a resolved ticket reopens it.
 *
 * IT support (IT tickets only) / HR (HR tickets) / admin (all) see their queue (backend:
 * routers/tickets.py::_visible). Opening a ticket shows what the AI already tried and the
 * conversation behind it, and lets them: take it, change status / priority / assignee, reply to or
 * ask the employee, write an internal note, ask an admin for help, and resolve it with a note of
 * what fixed it. Admins answer those questions. `?ticket=<id>` opens a ticket directly (links in
 * notifications use it).
 *
 * Raise a ticket: anyone can raise an IT or HR ticket themselves with a short form, without the AI
 * assistant (`?new=1` opens it). Staff can also raise one for an employee who phoned or came to the
 * desk. Same routing, deadline and follow-up as a ticket the AI raises (POST /api/tickets).
 *
 * Files: whoever can write a message can attach up to 5 files to it (pictures, PDF, Word, Excel,
 * text; 10 MB each; the server checks them again). Pictures show as small previews, other files as
 * a card with Download. The person who added a file, or an admin, can remove it. */
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Download, FileText, Paperclip, Plus, Trash2, X } from "lucide-react";

import { apiBlob, apiDelete, apiGet, apiPatch, apiPost, apiUploadFiles, saveBlob } from "../../api/client";
import type {
  AgentEventPayload, FollowerCandidate, Paged, Role, RunEventsResponse, StaffMember, TemporaryPasswordResponse, TicketAttachment,
  TicketDetail, TicketEvent, TicketSummary,
} from "../../api/types";
import AgentAvatar from "../../components/ui/AgentAvatar";
import Badge from "../../components/ui/Badge";
import Button from "../../components/ui/Button";
import ConfirmModal from "../../components/ui/ConfirmModal";
import InfoBanner from "../../components/ui/InfoBanner";
import Pager from "../../components/ui/Pager";
import Panel from "../../components/ui/Panel";
import DashboardHeader from "../../components/dashboard/DashboardHeader";
import { AGENTS, isAgentKey } from "../../design/agents";
import PageTransition from "../../design/pageTransition";
import hover from "../../design/hoverEffects.module.css";
import { useAuthStore } from "../../store/authStore";

const STAFF_ROLES: Role[] = ["it_support", "hr", "admin"];

// What each role's ticket list contains (the backend filters it the same way).
const TICKET_COPY: Record<Role, { subtitle: string; banner: string }> = {
  employee: {
    subtitle: "Your IT and HR tickets.",
    banner: "Raise a ticket yourself with \"Raise a ticket\", or ask the AI assistant, which raises one for you when it can't fix something. Either way a person from IT or HR takes over. If they ask you a question, answer it here. If a fix didn't work, reply and the ticket reopens.",
  },
  // A manager sees only their own tickets, like an employee (never their team's).
  manager: {
    subtitle: "Your IT and HR tickets.",
    banner: "Raise a ticket yourself with \"Raise a ticket\", or ask the AI assistant, which raises one for you when it can't fix something. Either way a person from IT or HR takes over. If they ask you a question, answer it here. If a fix didn't work, reply and the ticket reopens.",
  },
  it_support: {
    subtitle: "IT problems the AI couldn't solve.",
    banner: "Your own requests (leave, pay, HR) are under \"My own requests\". When the AI can't fix an IT problem, the ticket lands here and in your bell. Take it, ask the employee if you need details, ask an admin if you're stuck (e.g. a licence), and write what fixed it when you resolve it — the employee is told each step.",
  },
  hr: {
    subtitle: "HR tickets from across the company.",
    banner: "Questions about leave, pay, benefits and policies that the AI couldn't fully answer. Pick one up and update it as you work on it.",
  },
  admin: {
    subtitle: "Every ticket raised across the company.",
    banner: "Every support ticket the AI couldn't fully resolve on its own, so a human could take over.",
  },
};
const STATUSES = ["open", "in_progress", "waiting", "resolved", "closed"];
const PRIORITIES = ["low", "medium", "high", "urgent"];
const SCOPES: { key: string; label: string; roles: Role[] }[] = [
  { key: "", label: "My tickets", roles: ["employee", "manager"] },
  { key: "", label: "Everything", roles: ["it_support", "hr", "admin"] },
  { key: "mine", label: "Assigned to me", roles: ["it_support", "hr"] },
  { key: "own", label: "My own requests", roles: ["it_support"] },
  { key: "overdue", label: "Overdue", roles: ["it_support", "hr", "admin"] },
  { key: "asked", label: "Asked for my help", roles: ["admin"] },
  // Tickets someone added me to (CC): read only, never HR tickets.
  { key: "following", label: "Following", roles: ["employee", "manager", "it_support", "hr", "admin"] },
];

// The same limits the server enforces (backend/app/ticket_files.py), checked here first so people
// hear about a problem before they send.
const MAX_FILES = 5;
const MAX_FILE_BYTES = 10 * 1024 * 1024;
const FILE_TYPES = [".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf", ".docx", ".xlsx", ".txt", ".log", ".csv"];

// "Raise a ticket": the same topics and limits as the server (backend/app/agents/ticketing.py
// FORM_TOPICS, routers/tickets.py raise_ticket).
const FORM_TOPICS: Record<"IT" | "HR", string[]> = {
  IT: ["Laptop or hardware", "Software or apps", "Network or Wi-Fi", "Email or accounts", "Access or permissions", "Something else"],
  HR: ["Leave", "Pay or payslips", "Benefits", "Policies", "Letters or documents", "Something else"],
};
const SUBJECT_MAX = 120;
const DESCRIPTION_MAX = 4000;
// How soon each priority is due (agents/ticketing.py SLA_HOURS).
const PRIORITY_HINT: Record<string, string> = {
  low: "due within 3 days", medium: "due within 1 day", high: "due within 8 hours", urgent: "due within 4 hours",
};

const nice = (s: string) => s.replace(/_/g, " ");
const fileSize = (bytes: number) =>
  bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
const question = (summary: string) => summary.match(/"([^"]+)"/)?.[1] ?? summary;

function statusTone(status: string): "success" | "warning" | "danger" | "info" {
  if (status === "resolved" || status === "closed") return "success";
  if (status === "waiting") return "warning";
  if (status === "in_progress") return "info";
  return "danger";
}

function priorityTone(priority: string): "success" | "warning" | "danger" | "info" {
  if (priority === "urgent") return "danger";
  if (priority === "high") return "warning";
  if (priority === "medium") return "info";
  return "success";
}

function statusLabel(t: TicketSummary, viewerIsRequester: boolean): string {
  if (t.status === "waiting" && t.waiting_on) {
    if (t.waiting_on === "employee") return viewerIsRequester ? "waiting on you" : "waiting on employee";
    // Questions to an admin are staff-only, so the employee just sees that work continues.
    return viewerIsRequester ? "in progress" : "waiting on admin";
  }
  return nice(t.status);
}

/** The deadline as a date and time, e.g. "Fri 28 Nov, 10:00". */
function dueDate(iso: string): string {
  return new Date(iso).toLocaleString([], { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

// How much more time "Extend deadline" offers (the server allows 1 hour to 90 days at a time).
const EXTEND_OPTIONS: { hours: number; label: string }[] = [
  { hours: 4, label: "4 hours" }, { hours: 8, label: "8 hours" }, { hours: 24, label: "1 day" },
  { hours: 48, label: "2 days" }, { hours: 72, label: "3 days" }, { hours: 168, label: "1 week" },
  { hours: 336, label: "2 weeks" }, { hours: 720, label: "30 days" }, { hours: 2160, label: "90 days" },
];

function dueText(t: TicketSummary): string {
  if (t.status === "resolved" || t.status === "closed") return "—";
  const hours = Math.round((new Date(t.due_at).getTime() - Date.now()) / 3600000);
  if (hours < 0) return `${Math.abs(hours) < 48 ? `${Math.abs(hours)}h` : `${Math.round(Math.abs(hours) / 24)}d`} overdue`;
  return hours < 48 ? `in ${hours}h` : `in ${Math.round(hours / 24)}d`;
}

export default function Tickets() {
  const user = useAuthStore((s) => s.user);
  const role: Role = user?.role ?? "employee";
  const isStaff = STAFF_ROLES.includes(role);
  const [params, setParams] = useSearchParams();

  const [list, setList] = useState<Paged<TicketSummary> | null>(null);
  const [page, setPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [scope, setScope] = useState<string>("");
  const [error, setError] = useState<string | null>(null);
  const selectedId = params.get("ticket");
  const raising = !selectedId && params.get("new") === "1";

  function select(id: string | null) {
    const next = new URLSearchParams(params);
    next.delete("new");
    if (id) next.set("ticket", id);
    else next.delete("ticket");
    setParams(next, { replace: true });
  }

  function openForm() {
    const next = new URLSearchParams(params);
    next.delete("ticket");
    next.set("new", "1");
    setParams(next, { replace: true });
  }

  /** Loads the current page (25 tickets). If a change emptied it (e.g. the last ticket on the last
   * page was resolved while filtering by "open"), it moves back to the new last page. */
  function load() {
    const qs = new URLSearchParams();
    if (statusFilter) qs.set("status", statusFilter);
    if (scope) qs.set("scope", scope);
    qs.set("page", String(page));
    apiGet<Paged<TicketSummary>>(`/tickets/paged?${qs}`)
      .then((res) => {
        if (res.items.length === 0 && res.total > 0 && page > 1) setPage(Math.ceil(res.total / res.page_size));
        else setList(res);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load tickets"));
  }

  useEffect(load, [statusFilter, scope, page]);

  // A new filter starts again from page 1.
  const pickScope = (key: string) => { setScope(key); setPage(1); };
  const pickStatus = (key: string) => { setStatusFilter(key); setPage(1); };

  if (error) return <Panel style={{ padding: "var(--space-5)", color: "var(--danger)" }}>{error}</Panel>;
  if (!list) return <Panel style={{ padding: "var(--space-5)" }}>Loading...</Panel>;
  const tickets = list.items;
  const copy = TICKET_COPY[role];
  // With a ticket open, the list keeps only the columns needed to pick the next one.
  const compact = !!selectedId || raising;

  return (
    <PageTransition routeKey="tickets">
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "var(--space-3)", flexWrap: "wrap" }}>
        <DashboardHeader title="Tickets" subtitle={copy.subtitle} />
        {!raising && (
          <Button onClick={openForm} style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
            <Plus size={18} aria-hidden="true" /> Raise a ticket
          </Button>
        )}
      </div>
      <InfoBanner id={`tickets-${role}`}>{copy.banner}</InfoBanner>

      {SCOPES.filter((s) => s.roles.includes(role)).length > 1 && (
        <div role="group" aria-label="Which tickets" style={{ display: "flex", gap: "var(--space-2)", marginBottom: "var(--space-3)", flexWrap: "wrap" }}>
          {SCOPES.filter((s) => s.roles.includes(role)).map((s) => (
            <FilterChip key={s.key || "all"} label={s.label} active={scope === s.key} onClick={() => pickScope(s.key)} />
          ))}
        </div>
      )}
      <div role="group" aria-label="Status" style={{ display: "flex", gap: "var(--space-2)", marginBottom: "var(--space-4)", flexWrap: "wrap" }}>
        <FilterChip label="Any status" active={statusFilter === ""} onClick={() => pickStatus("")} />
        {STATUSES.map((s) => (
          <FilterChip key={s} label={nice(s)} active={statusFilter === s} onClick={() => pickStatus(s)} />
        ))}
      </div>

      <div style={{ display: "grid", gridTemplateColumns: selectedId || raising ? "repeat(auto-fit, minmax(min(380px, 100%), 1fr))" : "1fr", gap: "var(--space-5)", alignItems: "start" }}>
        <Panel style={{ padding: 0, overflowX: "auto" }}>
          {tickets.length === 0 ? (
            <p style={{ fontSize: "0.8125rem", padding: "var(--space-5)" }}>No tickets match this filter.</p>
          ) : (
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.8125rem" }}>
              <thead>
                <tr style={{ textAlign: "left", borderBottom: "1px solid var(--border-subtle)" }}>
                  <Th>Ticket</Th>
                  {isStaff && !compact && <Th>Requester</Th>}
                  <Th>Priority</Th>
                  <Th>Status</Th>
                  {!compact && <Th>{isStaff ? "Assigned to" : "Who has it"}</Th>}
                  {isStaff && !compact && <Th>Due</Th>}
                </tr>
              </thead>
              <tbody>
                {tickets.map((t) => (
                  <tr
                    key={t.id}
                    onClick={() => select(t.id)}
                    className={hover.glowOnHover}
                    style={{
                      cursor: "pointer",
                      borderBottom: "1px solid var(--border-subtle)",
                      background: selectedId === t.id ? "var(--bg-elevated)" : "transparent",
                    }}
                  >
                    <Td>
                      <button
                        onClick={(e) => { e.stopPropagation(); select(t.id); }}
                        aria-label={`Open ticket ${t.number}`}
                        aria-expanded={selectedId === t.id}
                        style={{ background: "none", border: "none", padding: 0, minHeight: 24, fontWeight: 700, color: "var(--accent-primary)", textDecoration: "underline", cursor: "pointer", fontSize: "inherit" }}
                      >
                        {t.number}
                      </button>
                      <span style={{ color: "var(--text-muted)" }}> · {t.category}{t.following ? " · following" : ""}</span>
                      <div style={{ color: "var(--text-secondary)", maxWidth: compact ? 220 : 320, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                        {question(t.summary)}
                      </div>
                    </Td>
                    {isStaff && !compact && <Td>{t.user_name}</Td>}
                    <Td><Badge label={t.priority} tone={priorityTone(t.priority)} /></Td>
                    <Td>
                      <Badge label={statusLabel(t, t.user_id === user?.id)} tone={statusTone(t.status)} />
                      {!!t.open_consults && isStaff && <div style={{ color: "var(--text-muted)", marginTop: 2 }}>asked an admin</div>}
                    </Td>
                    {!compact && <Td>{t.assignee_name ?? <span style={{ color: "var(--text-muted)" }}>{isStaff ? "Nobody yet" : "Being assigned"}</span>}</Td>}
                    {isStaff && !compact && (
                      <Td>
                        {t.overdue ? <Badge label={dueText(t)} tone="danger" /> : <span style={{ color: "var(--text-muted)" }}>{dueText(t)}</span>}
                      </Td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {list.total > 0 && <Pager page={list.page} pageSize={list.page_size} total={list.total} onPage={setPage} label="Ticket pages" />}
        </Panel>

        {selectedId && (
          <TicketDetailPanel key={selectedId} ticketId={selectedId} onClose={() => select(null)} onUpdated={load} />
        )}
        {raising && (
          <RaiseTicketPanel onClose={() => select(null)} onRaised={(id) => { setPage(1); load(); select(id); }} />
        )}
      </div>
    </div>
    </PageTransition>
  );
}

function FilterChip({ label, active, onClick }: { label: string; active: boolean; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      aria-pressed={active}
      style={{
        fontSize: "0.875rem", fontWeight: 600, fontFamily: "var(--font-body)", padding: "0 var(--space-4)", minHeight: 44, borderRadius: "var(--radius-full)",
        border: `2px solid ${active ? "var(--accent-primary)" : "var(--border-strong)"}`,
        background: active ? "var(--accent-primary)" : "var(--bg-elevated)",
        color: active ? "var(--text-on-accent)" : "var(--text-primary)", cursor: "pointer", textTransform: "capitalize",
      }}
    >
      {label}
    </button>
  );
}

function Th({ children }: { children: React.ReactNode }) {
  return <th scope="col" style={{ padding: "var(--space-3) var(--space-4)", fontWeight: 600, color: "var(--text-muted)", fontSize: "0.8125rem", textTransform: "uppercase" }}>{children}</th>;
}

function Td({ children }: { children: React.ReactNode }) {
  return <td style={{ padding: "var(--space-3) var(--space-4)", verticalAlign: "top" }}>{children}</td>;
}

const fieldStyle: React.CSSProperties = {
  display: "block", width: "100%", marginTop: 4, padding: "var(--space-2)", minHeight: 44, borderRadius: "var(--radius-sm)",
  background: "var(--bg-elevated)", border: "1px solid var(--border-strong)", color: "var(--text-primary)",
  fontFamily: "var(--font-body)", fontSize: "0.875rem",
};
const labelStyle: React.CSSProperties = { fontSize: "0.8125rem", color: "var(--text-secondary)", fontWeight: 600 };
const sectionTitle: React.CSSProperties = { fontSize: "0.8125rem", textTransform: "uppercase", color: "var(--text-muted)", margin: "var(--space-5) 0 var(--space-3)" };
const box: React.CSSProperties = { padding: "var(--space-3)", borderRadius: "var(--radius-md)", background: "var(--bg-elevated)", border: "1px solid var(--border-subtle)", fontSize: "0.8125rem" };

/** "Raise a ticket": IT or HR, a topic, a subject, what's happening, how urgent, and optional files.
 * Staff can raise it for someone else (IT support: IT tickets, HR: HR tickets, admins: either).
 * The server checks everything again and saves the ticket and its files together. */
function RaiseTicketPanel({ onClose, onRaised }: { onClose: () => void; onRaised: (ticketId: string) => void }) {
  const user = useAuthStore((s) => s.user);
  const role: Role = user?.role ?? "employee";
  const isStaff = STAFF_ROLES.includes(role);
  const [team, setTeam] = useState<"IT" | "HR">(role === "hr" ? "HR" : "IT");
  const [topic, setTopic] = useState("");
  const [subject, setSubject] = useState("");
  const [description, setDescription] = useState("");
  const [priority, setPriority] = useState("medium");
  const [files, setFiles] = useState<File[]>([]);
  const [forPerson, setForPerson] = useState<FollowerCandidate | null>(null);
  const [query, setQuery] = useState("");
  const [matches, setMatches] = useState<FollowerCandidate[]>([]);
  const [searched, setSearched] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const subjectRef = useRef<HTMLInputElement>(null);

  // Who may raise a ticket for someone else (the server checks the same).
  const mayRaiseForOthers = role === "admin" || (role === "it_support" && team === "IT") || (role === "hr" && team === "HR");
  const priorities = isStaff ? PRIORITIES : PRIORITIES.filter((p) => p !== "urgent");

  useEffect(() => { subjectRef.current?.focus(); }, []);

  // Switching team: the topic list changes, and someone else's ticket may no longer be allowed.
  useEffect(() => {
    setTopic("");
    if (!mayRaiseForOthers) { setForPerson(null); setQuery(""); }
  }, [team]);

  useEffect(() => {
    const term = query.trim();
    if (!mayRaiseForOthers || forPerson || term.length < 2) {
      setMatches([]);
      setSearched(false);
      return;
    }
    const timer = window.setTimeout(() => {
      apiGet<FollowerCandidate[]>(`/tickets/requesters?q=${encodeURIComponent(term)}`)
        .then((found) => { setMatches(found); setSearched(true); })
        .catch(() => { setMatches([]); setSearched(true); });
    }, 250);
    return () => window.clearTimeout(timer);
  }, [query, mayRaiseForOthers, forPerson]);

  const ready = !!topic && subject.trim().length >= 3 && !!description.trim();

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!ready || saving) return;
    setSaving(true);
    setError(null);
    try {
      const fields: Record<string, string> = { team, topic, subject, description, priority };
      if (forPerson) fields.for_user_id = forPerson.id;
      const detail = await apiUploadFiles<TicketDetail>("/tickets", files, fields);
      onRaised(detail.ticket.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "That didn't work. Please try again.");
      setSaving(false);
    }
  }

  const teamButton = (value: "IT" | "HR", label: string) => (
    <button
      type="button"
      onClick={() => setTeam(value)}
      aria-pressed={team === value}
      style={{
        flex: 1, minHeight: 44, borderRadius: "var(--radius-sm)", fontFamily: "var(--font-body)", fontSize: "0.875rem", fontWeight: 600,
        border: `2px solid ${team === value ? "var(--accent-primary)" : "var(--border-strong)"}`,
        background: team === value ? "var(--accent-primary)" : "var(--bg-elevated)",
        color: team === value ? "var(--text-on-accent)" : "var(--text-primary)", cursor: "pointer",
      }}
    >
      {label}
    </button>
  );

  return (
    <Panel
      aria-label="Raise a ticket"
      style={{ padding: "var(--space-5)", position: "sticky", top: "var(--space-4)", maxHeight: "calc(100vh - 2 * var(--space-4))", overflowY: "auto" }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "var(--space-3)" }}>
        <div>
          <h2 style={{ fontSize: "1.0625rem" }}>Raise a ticket</h2>
          <p style={{ fontSize: "0.8125rem", color: "var(--text-muted)", marginTop: 2 }}>
            Goes straight to a person in IT or HR. No AI involved.
          </p>
        </div>
        <Button variant="ghost" onClick={onClose}>Close</Button>
      </div>

      <form onSubmit={submit} style={{ display: "grid", gap: "var(--space-4)", marginTop: "var(--space-4)" }}>
        <div role="group" aria-label="Which team">
          <span style={labelStyle}>Which team?</span>
          <div style={{ display: "flex", gap: "var(--space-2)", marginTop: 4 }}>
            {teamButton("IT", "IT support")}
            {teamButton("HR", "HR")}
          </div>
        </div>

        <label style={labelStyle}>
          What is it about?
          <select value={topic} onChange={(e) => setTopic(e.target.value)} style={fieldStyle} required>
            <option value="" disabled>Choose a topic</option>
            {FORM_TOPICS[team].map((t) => <option key={t} value={t}>{t}</option>)}
          </select>
        </label>

        <label style={labelStyle}>
          Subject
          <input ref={subjectRef} value={subject} maxLength={SUBJECT_MAX} onChange={(e) => setSubject(e.target.value)} style={fieldStyle}
            placeholder={team === "IT" ? "e.g. Laptop won't charge" : "e.g. Payslip for October is missing"} required />
        </label>

        <label style={labelStyle}>
          What's happening?
          <textarea rows={5} value={description} maxLength={DESCRIPTION_MAX} onChange={(e) => setDescription(e.target.value)} style={fieldStyle}
            placeholder="What you see, since when, and anything you already tried." required />
        </label>

        <label style={labelStyle}>
          How urgent is it?
          <select value={priority} onChange={(e) => setPriority(e.target.value)} style={{ ...fieldStyle, textTransform: "capitalize" }}>
            {priorities.map((p) => <option key={p} value={p}>{p} ({PRIORITY_HINT[p]})</option>)}
          </select>
        </label>

        {mayRaiseForOthers && (
          <div style={{ display: "grid", gap: "var(--space-2)" }}>
            {forPerson ? (
              <div style={{ ...box, display: "flex", alignItems: "center", justifyContent: "space-between", gap: "var(--space-2)" }}>
                <span>For <strong>{forPerson.name}</strong> <span style={{ color: "var(--text-muted)" }}>· {forPerson.department}</span></span>
                <Button variant="ghost" onClick={() => { setForPerson(null); setQuery(""); }} style={iconButton}>For myself instead</Button>
              </div>
            ) : (
              <>
                <label style={labelStyle}>
                  Raising it for someone else? (optional, type their name)
                  <input value={query} onChange={(e) => setQuery(e.target.value)} style={fieldStyle} placeholder="Leave empty if it's for you" autoComplete="off" />
                </label>
                <p aria-live="polite" style={{ margin: 0, fontSize: "0.8125rem", color: "var(--text-muted)" }}>
                  {searched && (matches.length === 0 ? "Nobody found with that name." : `${matches.length} ${matches.length === 1 ? "person" : "people"} found.`)}
                </p>
                {matches.length > 0 && (
                  <ul aria-label="People found" style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: "var(--space-1)" }}>
                    {matches.map((m) => (
                      <li key={m.id}>
                        <Button variant="ghost" onClick={() => { setForPerson(m); setMatches([]); }} style={{ ...iconButton, width: "100%", justifyContent: "flex-start" }}>
                          {m.name}
                          <span style={{ fontWeight: 400, color: "var(--text-muted)" }}>· {m.department}{m.title ? `, ${m.title}` : ""}</span>
                        </Button>
                      </li>
                    ))}
                  </ul>
                )}
              </>
            )}
          </div>
        )}

        <FilePicker files={files} onChange={setFiles} disabled={saving} />

        {error && <p role="alert" style={{ margin: 0, fontSize: "0.8125rem", color: "var(--danger)" }}>{error}</p>}
        <div style={{ display: "flex", gap: "var(--space-2)", flexWrap: "wrap" }}>
          <Button type="submit" disabled={!ready || saving}>{saving ? "Raising..." : forPerson ? `Raise ticket for ${forPerson.name.split(" ")[0]}` : "Raise ticket"}</Button>
          <Button variant="ghost" onClick={onClose} disabled={saving}>Cancel</Button>
        </div>
        <p style={{ margin: 0, fontSize: "0.8125rem", color: "var(--text-muted)" }}>
          {forPerson ? `${forPerson.name.split(" ")[0]} will be told, and can follow and reply on it.` : "You'll be told in the bell when someone replies."}{" "}
          Quicker fix?{" "}
          <Link to="/app/assistant" style={{ color: "var(--accent-primary)", fontWeight: 600 }}>Ask the assistant</Link> first.
        </p>
      </form>
    </Panel>
  );
}

function TicketDetailPanel({ ticketId, onClose, onUpdated }: { ticketId: string; onClose: () => void; onUpdated: () => void }) {
  const user = useAuthStore((s) => s.user);
  const [detail, setDetail] = useState<TicketDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    apiGet<TicketDetail>(`/tickets/${ticketId}`)
      .then(setDetail)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load ticket"));
  }, [ticketId]);

  /** Runs one change, shows the updated ticket and refreshes the list. */
  async function run(action: () => Promise<TicketDetail>, done: string): Promise<boolean> {
    setSaving(true);
    setError(null);
    try {
      setDetail(await action());
      setNotice(done);
      onUpdated();
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : "That didn't work. Please try again.");
      return false;
    } finally {
      setSaving(false);
    }
  }

  if (!detail) {
    return (
      <Panel style={{ padding: "var(--space-5)" }}>
        {error ? <p style={{ color: "var(--danger)", fontSize: "0.8125rem" }}>{error}</p> : <p style={{ fontSize: "0.8125rem" }}>Loading...</p>}
        <Button variant="ghost" onClick={onClose} style={{ marginTop: "var(--space-3)" }}>Close</Button>
      </Panel>
    );
  }

  const { ticket, permissions, consults } = detail;
  const manage = permissions.can_manage;
  const finished = ticket.status === "resolved" || ticket.status === "closed";
  const mineToWork = ticket.assignee_id === user?.id;

  return (
    <Panel
      aria-label={`Ticket ${ticket.number}`}
      style={{ padding: "var(--space-5)", position: "sticky", top: "var(--space-4)", maxHeight: "calc(100vh - 2 * var(--space-4))", overflowY: "auto" }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "var(--space-3)" }}>
        <div>
          <h2 style={{ fontSize: "1.0625rem" }}>{ticket.number}</h2>
          <p style={{ fontSize: "0.8125rem", color: "var(--text-muted)", marginTop: 2 }}>
            {ticket.category} · raised {new Date(ticket.created_at).toLocaleString()}
            {permissions.staff_view && ` · ${ticket.user_name}${ticket.user_department ? `, ${ticket.user_department}` : ""}`}
          </p>
        </div>
        <Button variant="ghost" onClick={onClose}>Close</Button>
      </div>

      <p style={{ fontSize: "0.9375rem", fontWeight: 600, margin: "var(--space-3) 0" }}>“{question(ticket.summary)}”</p>

      <div style={{ display: "flex", gap: "var(--space-2)", flexWrap: "wrap", alignItems: "center" }}>
        <Badge label={statusLabel(ticket, permissions.is_requester && !manage)} tone={statusTone(ticket.status)} />
        <Badge label={`${ticket.priority} priority`} tone={priorityTone(ticket.priority)} />
        {permissions.staff_view && !finished && (
          <>
            {ticket.overdue ? <Badge label={dueText(ticket)} tone="danger" /> : <span style={{ fontSize: "0.8125rem", color: "var(--text-muted)" }}>Due {dueText(ticket)}</span>}
            <span style={{ fontSize: "0.8125rem", color: "var(--text-muted)" }}>({dueDate(ticket.due_at)})</span>
          </>
        )}
      </div>
      <p style={{ fontSize: "0.8125rem", color: "var(--text-secondary)", marginTop: "var(--space-2)" }}>
        {ticket.assignee_name ? <><strong>{ticket.assignee_name}</strong> {finished ? "handled this ticket." : ticket.status === "open" ? "has this ticket (not started yet)." : "is working on this ticket."}</> : "Not assigned to anyone yet."}
      </p>

      {notice && <p role="status" style={{ fontSize: "0.8125rem", color: "var(--accent-primary)", marginTop: "var(--space-2)" }}>{notice}</p>}
      {error && <p role="alert" style={{ fontSize: "0.8125rem", color: "var(--danger)", marginTop: "var(--space-2)" }}>{error}</p>}

      {ticket.status === "resolved" && ticket.resolution && (
        <div style={{ ...box, marginTop: "var(--space-4)", borderLeft: "4px solid var(--success)" }}>
          <strong>What fixed it:</strong> {ticket.resolution}
          {permissions.is_requester && <div style={{ color: "var(--text-muted)", marginTop: 4 }}>Still not working? Reply below and the ticket reopens.</div>}
        </div>
      )}

      {permissions.staff_view && <AiHandover ticket={ticket} />}

      {manage && <StaffHelp ticketId={ticket.id} />}

      {manage && !finished && ticket.context?.kind === "helpdesk_password" && ticket.user_id !== user?.id &&
        (user?.role === "it_support" || user?.role === "admin") && (
        <PasswordResetSection detail={detail} saving={saving} run={run} />
      )}

      {manage && (
        <ManageControls detail={detail} saving={saving} mineToWork={mineToWork} run={run} />
      )}

      {permissions.staff_view && (consults.length > 0 || (manage && user?.role !== "admin")) && (
        <ConsultSection detail={detail} saving={saving} run={run} />
      )}

      {ticket.category !== "HR" && (
        <FollowersSection detail={detail} saving={saving} run={run} onStoppedFollowing={() => { onUpdated(); onClose(); }} />
      )}

      <Thread events={detail.events} staffView={permissions.staff_view} ticketId={ticket.id} saving={saving} run={run} />

      <Composer detail={detail} saving={saving} run={run} />
    </Panel>
  );
}

type RunFn = (action: () => Promise<TicketDetail>, done: string) => Promise<boolean>;

/** A "can't sign in" ticket from the sign-in page (Forgot password? -> "I can't open my email"):
 * once IT support has confirmed it's really the person, they issue a temporary HelpDesk password
 * here and pass it on themselves. It's shown once and never stored on the ticket. Other passwords
 * (Outlook, Teams, Windows, Git...) are reset in those systems, not here. */
function PasswordResetSection({ detail, saving, run }: { detail: TicketDetail; saving: boolean; run: RunFn }) {
  const { ticket } = detail;
  const [confirmed, setConfirmed] = useState(false);
  const [issued, setIssued] = useState<{ password: string; expires: string } | null>(null);
  const [copied, setCopied] = useState(false);
  const firstName = ticket.user_name.split(" ")[0];

  async function issue() {
    await run(async () => {
      const res = await apiPost<TemporaryPasswordResponse>(`/tickets/${ticket.id}/temporary-password`);
      setIssued({
        password: res.temporary_password,
        expires: new Date(res.expires_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
      });
      return res.ticket;
    }, `Temporary password issued. ${firstName} was told you'll give it to them directly.`);
  }

  async function copy() {
    if (!issued) return;
    try {
      await navigator.clipboard.writeText(issued.password);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  return (
    <>
      <h3 style={sectionTitle}>HelpDesk password</h3>
      <div style={box}>
        {issued ? (
          <>
            <p style={{ margin: 0 }}>
              Temporary HelpDesk password for {ticket.user_name}:{" "}
              <code style={{ fontSize: "1rem", fontWeight: 700 }}>{issued.password}</code>
            </p>
            <p style={{ margin: "var(--space-2) 0 0", color: "var(--text-muted)" }}>
              Shown only once. It works until {issued.expires} (15 minutes), and {firstName} must choose a new password when
              they sign in. Give it to them directly, never by email or on this ticket.
            </p>
            <Button variant="ghost" onClick={copy} style={{ marginTop: "var(--space-2)" }}>
              {copied ? "Copied" : "Copy password"}
            </Button>
          </>
        ) : (
          <>
            <p style={{ margin: 0 }}>
              {firstName} asked for help from the sign-in page because they can't open their work email to get a reset
              code. Anyone could have typed their email there, so first confirm it's really them (for example by phone or
              in person), then issue a temporary password.
            </p>
            <label style={{ display: "flex", alignItems: "center", gap: 8, marginTop: "var(--space-3)" }}>
              <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
              I've confirmed this is really {ticket.user_name}
            </label>
            <Button variant="primary" disabled={!confirmed || saving} onClick={issue} style={{ marginTop: "var(--space-3)" }}>
              Issue temporary password
            </Button>
          </>
        )}
      </div>
    </>
  );
}

/** What the AI tried before it handed over, so nobody has to ask the employee to start again. */
/** Opens "Ask the Assistant" with this ticket attached: for the team, the assistant then helps
 * solve it from the company guides, past tickets, the ticket and the person's records. */
function StaffHelp({ ticketId }: { ticketId: string }) {
  return (
    <p style={{ margin: "var(--space-4) 0 0", fontSize: "0.8125rem" }}>
      <Link to={`/app/assistant?ticket=${ticketId}`} style={{ color: "var(--accent-primary)", fontWeight: 600 }}>
        Ask the Assistant how to solve this ticket →
      </Link>
    </p>
  );
}

function AiHandover({ ticket }: { ticket: TicketDetail["ticket"] }) {
  const ctx = ticket.context ?? {};
  if (ctx.source === "form") {
    const byOther = ctx.raised_by_name && ctx.raised_by_name !== ticket.user_name;
    return (
      <>
        <h3 style={sectionTitle}>How it was raised</h3>
        <div style={box}>
          <p style={{ margin: 0 }}>
            {byOther ? <>{ctx.raised_by_name} raised it for {ticket.user_name}</> : <>{ticket.user_name} raised it</>} with the
            form, without the AI assistant{ctx.topic ? <>. Topic: <strong>{ctx.topic}</strong></> : null}.
          </p>
          <p style={{ margin: "var(--space-2) 0 0", color: "var(--text-muted)" }}>What they wrote is the first line under "Updates and messages".</p>
        </div>
      </>
    );
  }
  const sources = (ctx.sources ?? []).map((s) => s.title || s.source_name).filter(Boolean);
  return (
    <>
      <h3 style={sectionTitle}>What the AI already tried</h3>
      <div style={box}>
        {ctx.summary_note ? <p style={{ margin: 0 }}>{ctx.summary_note}</p> : <p style={{ margin: 0 }}>{ticket.summary}</p>}
        {sources.length > 0 && <p style={{ margin: "var(--space-2) 0 0", color: "var(--text-muted)" }}>Guides it used: {sources.join(", ")}</p>}
      </div>
      {ticket.run_id && <TicketConversation runId={ticket.run_id} />}
    </>
  );
}

function ManageControls({ detail, saving, mineToWork, run }: { detail: TicketDetail; saving: boolean; mineToWork: boolean; run: RunFn }) {
  const { ticket } = detail;
  const user = useAuthStore((s) => s.user);
  const [staff, setStaff] = useState<StaffMember[]>([]);
  const [resolving, setResolving] = useState(false);
  const [resolution, setResolution] = useState("");
  const [extending, setExtending] = useState(false);
  const [extraHours, setExtraHours] = useState(24);
  const [reason, setReason] = useState("");
  const newDue = new Date(new Date(ticket.due_at).getTime() + extraHours * 3600000);
  const stillPast = newDue.getTime() <= Date.now();
  const finished = ticket.status === "resolved" || ticket.status === "closed";
  const team = ticket.category === "HR" ? "hr" : "it_support";

  useEffect(() => {
    apiGet<StaffMember[]>("/tickets/staff").then(setStaff).catch(() => setStaff([]));
  }, []);
  const assignable = useMemo(() => staff.filter((s) => s.role === team || s.role === "admin"), [staff, team]);
  const patch = (body: Record<string, string>, done: string) => run(() => apiPatch<TicketDetail>(`/tickets/${ticket.id}`, body), done);

  return (
    <>
      <h3 style={sectionTitle}>Work on this ticket</h3>
      {!mineToWork && !finished && (
        <Button disabled={saving} onClick={() => run(() => apiPost<TicketDetail>(`/tickets/${ticket.id}/claim`, {}), "It's yours now. The employee was told you're on it.")}
          style={{ marginBottom: "var(--space-3)" }}>
          Take this ticket
        </Button>
      )}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: "var(--space-3)" }}>
        <label style={labelStyle}>
          Status
          <select value={ticket.status === "resolved" ? "resolved" : ticket.status} disabled={saving}
            onChange={(e) => (e.target.value === "resolved" ? setResolving(true) : patch({ status: e.target.value }, `Status changed to ${nice(e.target.value)}.`))}
            style={fieldStyle}>
            {STATUSES.map((s) => <option key={s} value={s}>{nice(s)}</option>)}
          </select>
        </label>
        <label style={labelStyle}>
          Priority
          <select value={ticket.priority} disabled={saving} onChange={(e) => patch({ priority: e.target.value }, `Priority changed to ${e.target.value}. The deadline restarts from now.`)} style={fieldStyle}>
            {PRIORITIES.map((p) => <option key={p} value={p}>{p}</option>)}
          </select>
        </label>
        <label style={labelStyle}>
          Assigned to
          <select value={ticket.assignee_id ?? ""} disabled={saving || assignable.length === 0}
            onChange={(e) => e.target.value && patch({ assignee_id: e.target.value }, "Ticket reassigned; they've been notified.")} style={fieldStyle}>
            {!ticket.assignee_id && <option value="">Nobody yet</option>}
            {assignable.map((s) => (
              <option key={s.id} value={s.id}>{s.name}{s.id === user?.id ? " (me)" : ""} · {s.open_tickets} open</option>
            ))}
          </select>
        </label>
      </div>

      {!finished && (
        <div style={{ display: "flex", gap: "var(--space-2)", flexWrap: "wrap", marginTop: "var(--space-3)" }}>
          <Button disabled={saving} onClick={() => setResolving(true)}>Resolve…</Button>
          <Button variant="ghost" disabled={saving} onClick={() => setExtending(true)}>Extend deadline…</Button>
        </div>
      )}

      {extending && !finished && (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (await run(() => apiPost<TicketDetail>(`/tickets/${ticket.id}/extend`, { hours: extraHours, reason }), "Deadline extended. The employee was told why.")) {
              setExtending(false);
              setReason("");
            }
          }}
          style={{ ...box, marginTop: "var(--space-3)", display: "grid", gap: "var(--space-2)" }}
        >
          <label style={labelStyle}>
            How much more time?
            <select value={extraHours} onChange={(e) => setExtraHours(Number(e.target.value))} style={fieldStyle}>
              {EXTEND_OPTIONS.map((o) => <option key={o.hours} value={o.hours}>{o.label}</option>)}
            </select>
          </label>
          <p style={{ margin: 0, color: stillPast ? "var(--danger)" : "var(--text-secondary)" }}>
            {stillPast
              ? `That would still be in the past (${dueDate(newDue.toISOString())}). Please choose more time.`
              : `New deadline: ${dueDate(newDue.toISOString())}`}
          </p>
          <label style={labelStyle}>
            Why does it need more time? (the employee will see this)
            <textarea required value={reason} onChange={(e) => setReason(e.target.value)} rows={2} style={fieldStyle}
              placeholder="e.g. Waiting for a replacement part from the supplier." />
          </label>
          <div style={{ display: "flex", gap: "var(--space-2)" }}>
            <Button type="submit" disabled={saving || !reason.trim() || stillPast}>Extend deadline</Button>
            <Button variant="ghost" onClick={() => setExtending(false)}>Cancel</Button>
          </div>
        </form>
      )}

      {resolving && (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (await patch({ status: "resolved", resolution }, "Resolved. The employee was told what fixed it.")) { setResolving(false); setResolution(""); }
          }}
          style={{ ...box, marginTop: "var(--space-3)", display: "grid", gap: "var(--space-2)" }}
        >
          <label style={labelStyle}>
            What fixed it? (the employee will see this)
            <textarea required value={resolution} onChange={(e) => setResolution(e.target.value)} rows={3} style={fieldStyle}
              placeholder="e.g. Reset the VPN profile and updated the client to 5.2." />
          </label>
          <div style={{ display: "flex", gap: "var(--space-2)" }}>
            <Button type="submit" disabled={saving || !resolution.trim()}>Mark as resolved</Button>
            <Button variant="ghost" onClick={() => setResolving(false)}>Cancel</Button>
          </div>
        </form>
      )}

    </>
  );
}

/** Asking an admin for help (IT support / HR), and answering it (admin). Staff only: the
 * employee never sees these. */
function ConsultSection({ detail, saving, run }: { detail: TicketDetail; saving: boolean; run: RunFn }) {
  const { ticket, consults, permissions } = detail;
  const role = useAuthStore((s) => s.user?.role);
  const [text, setText] = useState("");
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const finished = ticket.status === "resolved" || ticket.status === "closed";

  return (
    <>
      <h3 style={sectionTitle}>Help from an admin</h3>
      <div style={{ display: "grid", gap: "var(--space-2)" }}>
        {consults.length === 0 && <p style={{ fontSize: "0.8125rem", color: "var(--text-muted)", margin: 0 }}>No questions asked yet. The employee never sees these.</p>}
        {consults.map((c) => {
          const canAnswer = c.status === "open" && role === "admin";
          return (
            <div key={c.id} style={{ ...box, borderLeft: `4px solid ${c.status === "open" ? "var(--warning)" : "var(--success)"}` }}>
              <div style={{ color: "var(--text-muted)" }}>{c.requested_by_name} asked an admin · {new Date(c.created_at).toLocaleString()}</div>
              <div style={{ fontWeight: 600, margin: "2px 0" }}>“{c.question}”</div>
              {c.answer ? (
                <div><strong>{c.answered_by_name}:</strong> {c.answer}</div>
              ) : canAnswer ? (
                <form
                  onSubmit={async (e) => {
                    e.preventDefault();
                    if (await run(() => apiPost<TicketDetail>(`/tickets/${ticket.id}/consults/${c.id}/answer`, { answer: answers[c.id] ?? "" }), `Answer sent to ${c.requested_by_name}.`)) {
                      setAnswers((a) => ({ ...a, [c.id]: "" }));
                    }
                  }}
                  style={{ display: "grid", gap: "var(--space-2)", marginTop: "var(--space-2)" }}
                >
                  <label style={labelStyle}>
                    Your answer
                    <textarea required rows={2} value={answers[c.id] ?? ""} onChange={(e) => setAnswers((a) => ({ ...a, [c.id]: e.target.value }))} style={fieldStyle} />
                  </label>
                  <Button type="submit" disabled={saving || !(answers[c.id] ?? "").trim()}>Send answer</Button>
                </form>
              ) : (
                <Badge label="waiting on admin" tone="warning" />
              )}
            </div>
          );
        })}
      </div>

      {permissions.can_manage && role !== "admin" && !finished && (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (await run(() => apiPost<TicketDetail>(`/tickets/${ticket.id}/consult`, { target_role: "admin", question: text }), "Asked an admin. They've been notified.")) setText("");
          }}
          style={{ display: "grid", gap: "var(--space-2)", marginTop: "var(--space-3)" }}
        >
          <label style={labelStyle}>
            Ask an admin
            <input value={text} onChange={(e) => setText(e.target.value)} style={fieldStyle} placeholder="e.g. Do we have a spare Adobe Acrobat Pro licence?" />
          </label>
          <Button type="submit" variant="ghost" disabled={saving || !text.trim()}>Ask for help</Button>
        </form>
      )}
    </>
  );
}

/** People following the ticket (CC). The requester and the team add colleagues (search by name)
 * and can remove anyone; a follower reads the ticket, gets bell updates, and can stop following.
 * Never shown on HR tickets (the server refuses them too). */
function FollowersSection({ detail, saving, run, onStoppedFollowing }: {
  detail: TicketDetail; saving: boolean; run: RunFn; onStoppedFollowing: () => void;
}) {
  const { ticket, followers, permissions } = detail;
  const user = useAuthStore((s) => s.user);
  const [query, setQuery] = useState("");
  const [matches, setMatches] = useState<FollowerCandidate[]>([]);
  const [searched, setSearched] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const canRemoveOthers = permissions.is_requester || permissions.can_manage;
  const requesterFirst = ticket.user_name.split(" ")[0];

  // Look people up as the name is typed (2+ letters), a moment after typing stops.
  useEffect(() => {
    const term = query.trim();
    if (!permissions.can_add_followers || term.length < 2) {
      setMatches([]);
      setSearched(false);
      return;
    }
    const timer = window.setTimeout(() => {
      apiGet<FollowerCandidate[]>(`/tickets/${ticket.id}/followers/candidates?q=${encodeURIComponent(term)}`)
        .then((found) => { setMatches(found); setSearched(true); })
        .catch(() => { setMatches([]); setSearched(true); });
    }, 250);
    return () => window.clearTimeout(timer);
  }, [query, ticket.id, permissions.can_add_followers, followers.length]);

  async function add(person: FollowerCandidate) {
    if (await run(() => apiPost<TicketDetail>(`/tickets/${ticket.id}/followers`, { user_id: person.id }),
      `${person.name} is now following this ticket and was told.`)) {
      setQuery("");
    }
  }

  async function stopFollowing() {
    setProblem(null);
    try {
      await apiDelete(`/tickets/${ticket.id}/followers/${user?.id}`);
      onStoppedFollowing();
    } catch (err) {
      setProblem(err instanceof Error ? err.message : "That didn't work. Please try again.");
    }
  }

  if (!permissions.can_add_followers && !permissions.is_follower && followers.length === 0) return null;

  return (
    <>
      <h3 style={sectionTitle}>People following</h3>
      {permissions.is_follower && (
        <div style={{ ...box, marginBottom: "var(--space-3)" }}>
          <p style={{ margin: 0 }}>
            You're following this ticket, so you'll see updates in your bell. Only {requesterFirst} and the team working on it
            can write here.
          </p>
          <Button variant="ghost" disabled={saving} onClick={stopFollowing} style={{ marginTop: "var(--space-2)" }}>Stop following</Button>
          {problem && <p role="alert" style={{ margin: "var(--space-2) 0 0", color: "var(--danger)" }}>{problem}</p>}
        </div>
      )}
      {followers.length === 0 ? (
        <p style={{ fontSize: "0.8125rem", color: "var(--text-muted)", margin: 0 }}>
          Nobody else is following this ticket. Add a colleague who needs to know how it's going: they can read it and get
          updates, but can't change it.
        </p>
      ) : (
        <ul aria-label="People following this ticket" style={{ listStyle: "none", margin: 0, padding: 0, display: "flex", flexWrap: "wrap", gap: "var(--space-2)" }}>
          {followers.map((f) => (
            <li key={f.user_id} style={{ ...box, padding: "var(--space-1) var(--space-1) var(--space-1) var(--space-3)", display: "flex", alignItems: "center", gap: "var(--space-1)" }}>
              <span>
                <strong>{f.name}</strong>
                <span style={{ color: "var(--text-muted)" }}> · {f.department}</span>
              </span>
              {canRemoveOthers && f.user_id !== user?.id && (
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => run(() => apiDelete<TicketDetail>(`/tickets/${ticket.id}/followers/${f.user_id}`), `${f.name} no longer follows this ticket.`)}
                  aria-label={`Remove ${f.name} from the people following`}
                  style={{
                    display: "inline-flex", alignItems: "center", justifyContent: "center", minWidth: 44, minHeight: 44,
                    background: "none", border: "none", color: "var(--text-secondary)", cursor: saving ? "not-allowed" : "pointer",
                  }}
                >
                  <X size={16} aria-hidden="true" />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {permissions.can_add_followers && (
        <div style={{ marginTop: "var(--space-3)", display: "grid", gap: "var(--space-2)" }}>
          <label style={labelStyle}>
            Add a colleague (type a name)
            <input value={query} onChange={(e) => setQuery(e.target.value)} style={fieldStyle} placeholder="e.g. Priya" autoComplete="off" />
          </label>
          <p aria-live="polite" style={{ margin: 0, fontSize: "0.8125rem", color: "var(--text-muted)" }}>
            {searched && (matches.length === 0 ? "Nobody found with that name." : `${matches.length} ${matches.length === 1 ? "person" : "people"} found.`)}
          </p>
          {matches.length > 0 && (
            <ul aria-label="People found" style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: "var(--space-1)" }}>
              {matches.map((m) => (
                <li key={m.id}>
                  <Button variant="ghost" disabled={saving} onClick={() => add(m)} style={{ ...iconButton, width: "100%", justifyContent: "flex-start" }}>
                    <Plus size={16} aria-hidden="true" /> Add {m.name}
                    <span style={{ fontWeight: 400, color: "var(--text-muted)" }}>· {m.department}{m.title ? `, ${m.title}` : ""}</span>
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </>
  );
}

const EVENT_LABEL: Record<string, string> = {
  created: "raised the ticket", assigned: "assignment", message: "replied", question: "asked a question",
  employee_reply: "replied", internal_note: "internal note", resolved: "resolved it", reopened: "reopened it",
  status_change: "status", priority_change: "priority", transferred: "moved the ticket", note: "note",
  consult_asked: "asked an admin", consult_answered: "answered", attachment_removed: "removed a file",
  deadline_extended: "extended the deadline", follower_added: "added a follower", follower_removed: "followers",
  sla_reminder: "sent a reminder", sla_overdue: "sent an overdue reminder", sla_escalated: "escalated it",
};
const CONVERSATION_TYPES = new Set(["message", "question", "employee_reply"]);

function Thread({ events, staffView, ticketId, saving, run }: {
  events: TicketEvent[]; staffView: boolean; ticketId: string; saving: boolean; run: RunFn;
}) {
  return (
    <>
      <h3 style={sectionTitle}>Updates and messages</h3>
      <ol style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: "var(--space-3)" }}>
        {events.length === 0 && <li style={{ fontSize: "0.8125rem", color: "var(--text-muted)" }}>No updates yet.</li>}
        {events.map((e) => {
          const isMessage = CONVERSATION_TYPES.has(e.type);
          const internal = e.visibility === "internal";
          const actor = e.actor === "tess" ? "Ticket Agent (AI)" : e.actor;
          return (
            <li key={e.id} style={{
              fontSize: "0.8125rem", paddingLeft: "var(--space-3)",
              borderLeft: `3px solid ${internal ? "var(--warning)" : isMessage ? "var(--accent-primary)" : "var(--border-subtle)"}`,
              ...(isMessage ? { ...box, borderLeft: "3px solid var(--accent-primary)" } : {}),
            }}>
              <div style={{ color: "var(--text-secondary)", display: "flex", gap: "var(--space-2)", alignItems: "center", flexWrap: "wrap" }}>
                <strong>{actor}</strong> <span>{EVENT_LABEL[e.type] ?? nice(e.type)}</span>
                {internal && staffView && <Badge label="staff only" tone="warning" />}
              </div>
              {e.note && <div style={{ color: isMessage ? "var(--text-primary)" : "var(--text-muted)", whiteSpace: "pre-wrap", marginTop: 2 }}>{e.note}</div>}
              {e.attachments.length > 0 && <Attachments ticketId={ticketId} files={e.attachments} saving={saving} run={run} />}
              <div style={{ color: "var(--text-muted)" }}>{new Date(e.created_at).toLocaleString()}</div>
            </li>
          );
        })}
      </ol>
    </>
  );
}

const iconButton: React.CSSProperties = { display: "inline-flex", alignItems: "center", gap: 6, fontSize: "0.8125rem", padding: "var(--space-1) var(--space-3)" };

/** The files sent with one message. */
function Attachments({ ticketId, files, saving, run }: { ticketId: string; files: TicketAttachment[]; saving: boolean; run: RunFn }) {
  return (
    <ul aria-label="Attached files" style={{ listStyle: "none", margin: "var(--space-2) 0", padding: 0, display: "flex", flexWrap: "wrap", gap: "var(--space-2)" }}>
      {files.map((f) => <AttachmentItem key={f.id} ticketId={ticketId} file={f} saving={saving} run={run} />)}
    </ul>
  );
}

/** One file: a picture shows as a small preview (opens full size in a new tab); anything else is a
 * card with its name and size. Download for both; Remove for the person who added it and admins. */
function AttachmentItem({ ticketId, file, saving, run }: { ticketId: string; file: TicketAttachment; saving: boolean; run: RunFn }) {
  const path = `/tickets/${ticketId}/attachments/${file.id}`;
  const isImage = file.content_type.startsWith("image/");
  const [preview, setPreview] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);

  // Pictures are fetched with the person's sign-in (an <img src> can't send it) and shown from a
  // temporary in-browser link, released again when the preview goes away.
  useEffect(() => {
    if (!isImage) return;
    let url: string | null = null;
    let cancelled = false;
    apiBlob(path)
      .then((blob) => {
        if (cancelled) return;
        url = URL.createObjectURL(blob);
        setPreview(url);
      })
      .catch(() => { if (!cancelled) setProblem("The preview couldn't be loaded."); });
    return () => {
      cancelled = true;
      if (url) URL.revokeObjectURL(url);
    };
  }, [path, isImage]);

  async function download() {
    setProblem(null);
    try {
      saveBlob(await apiBlob(path), file.filename);
    } catch (err) {
      setProblem(err instanceof Error ? err.message : "The file couldn't be downloaded.");
    }
  }

  async function remove() {
    if (await run(() => apiDelete<TicketDetail>(path), `“${file.filename}” was removed.`)) setConfirming(false);
  }

  return (
    <li style={{ ...box, padding: "var(--space-2)", display: "grid", gap: "var(--space-2)", maxWidth: 260 }}>
      {isImage && preview && (
        <a href={preview} target="_blank" rel="noopener noreferrer" aria-label={`Open ${file.filename} full size (new tab)`}
          style={{ display: "block", minHeight: 44 }}>
          <img src={preview} alt={file.filename}
            style={{ display: "block", maxWidth: "100%", maxHeight: 140, objectFit: "contain", borderRadius: "var(--radius-sm)" }} />
        </a>
      )}
      <div style={{ display: "flex", alignItems: "center", gap: "var(--space-2)", minWidth: 0 }}>
        <FileText size={18} aria-hidden="true" style={{ flexShrink: 0, color: "var(--text-muted)" }} />
        <span style={{ minWidth: 0 }}>
          <span title={file.filename} style={{ display: "block", fontWeight: 600, color: "var(--text-primary)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
            {file.filename}
          </span>
          <span style={{ color: "var(--text-muted)" }}>{fileSize(file.size_bytes)}</span>
        </span>
      </div>
      <div style={{ display: "flex", gap: "var(--space-2)", flexWrap: "wrap" }}>
        <Button variant="ghost" onClick={download} aria-label={`Download ${file.filename}`} style={iconButton}>
          <Download size={16} aria-hidden="true" /> Download
        </Button>
        {file.can_remove && (
          <Button variant="ghost" disabled={saving} onClick={() => setConfirming(true)} aria-label={`Remove ${file.filename}`} style={iconButton}>
            <Trash2 size={16} aria-hidden="true" /> Remove
          </Button>
        )}
      </div>
      {problem && <p role="alert" style={{ margin: 0, color: "var(--danger)" }}>{problem}</p>}
      {confirming && (
        <ConfirmModal
          title="Remove this file?"
          description={<>“{file.filename}” will be deleted from this ticket for everyone. The ticket's history will show that you removed it.</>}
          confirmLabel="Remove file"
          confirmVariant="danger"
          busy={saving}
          onConfirm={remove}
          onCancel={() => setConfirming(false)}
        />
      )}
    </li>
  );
}

/** "Attach files" for the message box: checks type, size and count straight away, lists the
 * chosen files, and lets each be taken off again before sending. */
function FilePicker({ files, onChange, disabled }: { files: File[]; onChange: (files: File[]) => void; disabled: boolean }) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    if (files.length === 0) setProblem(null);
  }, [files.length]);

  function add(list: FileList | null) {
    if (!list) return;
    const next = [...files];
    const problems = new Set<string>();
    for (const f of Array.from(list)) {
      const dot = f.name.lastIndexOf(".");
      const ext = dot >= 0 ? f.name.slice(dot).toLowerCase() : "";
      if (!FILE_TYPES.includes(ext)) problems.add(`“${f.name}” can't be attached: only pictures, PDF, Word, Excel or text files.`);
      else if (f.size === 0) problems.add(`“${f.name}” is empty.`);
      else if (f.size > MAX_FILE_BYTES) problems.add(`“${f.name}” is bigger than 10 MB.`);
      else if (next.some((x) => x.name === f.name && x.size === f.size)) continue;
      else if (next.length >= MAX_FILES) problems.add(`You can attach up to ${MAX_FILES} files at a time.`);
      else next.push(f);
    }
    onChange(next);
    setProblem(problems.size ? Array.from(problems).join(" ") : null);
    if (inputRef.current) inputRef.current.value = ""; // so the same file can be chosen again
  }

  return (
    <div style={{ display: "grid", gap: "var(--space-2)" }}>
      <input ref={inputRef} type="file" multiple accept={FILE_TYPES.join(",")} hidden onChange={(e) => add(e.target.files)} />
      <div style={{ display: "flex", alignItems: "center", gap: "var(--space-3)", flexWrap: "wrap" }}>
        <Button variant="ghost" disabled={disabled || files.length >= MAX_FILES} onClick={() => inputRef.current?.click()} style={iconButton}>
          <Paperclip size={16} aria-hidden="true" /> Attach files
        </Button>
        <span style={{ fontSize: "0.8125rem", color: "var(--text-muted)" }}>
          Up to {MAX_FILES} files, 10 MB each: pictures, PDF, Word, Excel or text.
        </span>
      </div>
      {files.length > 0 && (
        <ul aria-label="Files to send" style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: "var(--space-1)" }}>
          {files.map((f, i) => (
            <li key={`${f.name}-${f.size}-${i}`} style={{ display: "flex", alignItems: "center", gap: "var(--space-2)", fontSize: "0.8125rem" }}>
              <FileText size={16} aria-hidden="true" style={{ flexShrink: 0, color: "var(--text-muted)" }} />
              <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", minWidth: 0 }}>{f.name}</span>
              <span style={{ color: "var(--text-muted)", flexShrink: 0 }}>{fileSize(f.size)}</span>
              <button
                type="button"
                onClick={() => onChange(files.filter((_, j) => j !== i))}
                disabled={disabled}
                aria-label={`Take off ${f.name}`}
                style={{
                  display: "inline-flex", alignItems: "center", justifyContent: "center", minWidth: 44, minHeight: 44, flexShrink: 0,
                  background: "none", border: "none", color: "var(--text-secondary)", cursor: disabled ? "not-allowed" : "pointer",
                }}
              >
                <X size={16} aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
      {problem && <p role="alert" style={{ margin: 0, fontSize: "0.8125rem", color: "var(--danger)" }}>{problem}</p>}
    </div>
  );
}

/** Staff: reply, ask the employee a question, or write an internal note. Employee: reply (which
 * answers a question, or reopens a resolved ticket). Either can attach files to the message. */
function Composer({ detail, saving, run }: { detail: TicketDetail; saving: boolean; run: RunFn }) {
  const { ticket, permissions } = detail;
  const [text, setText] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const finished = ticket.status === "resolved" || ticket.status === "closed";
  const ready = !!text.trim() || files.length > 0;
  const send = async (kind: "reply" | "question" | "internal", done: string) => {
    const action = files.length > 0
      ? () => apiUploadFiles<TicketDetail>(`/tickets/${ticket.id}/attachments`, files, { body: text, kind })
      : () => apiPost<TicketDetail>(`/tickets/${ticket.id}/messages`, { body: text, kind });
    if (await run(action, done)) {
      setText("");
      setFiles([]);
    }
  };

  if (permissions.can_manage) {
    return (
      <div style={{ marginTop: "var(--space-5)", display: "grid", gap: "var(--space-2)" }}>
        <label style={labelStyle}>
          Message
          <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} style={fieldStyle}
            placeholder={finished ? "The ticket is finished — only internal notes can be added." : "Write to the employee, or a note for your team"} />
        </label>
        <FilePicker files={files} onChange={setFiles} disabled={saving} />
        <div style={{ display: "flex", gap: "var(--space-2)", flexWrap: "wrap" }}>
          {!finished && !permissions.is_requester && (
            <>
              <Button disabled={saving || !ready} onClick={() => send("reply", "Reply sent. The employee was notified.")}>Reply to employee</Button>
              <Button variant="ghost" disabled={saving || !ready} onClick={() => send("question", "Question sent. The ticket now waits for their answer.")}>Ask employee a question</Button>
            </>
          )}
          <Button variant="ghost" disabled={saving || !ready} onClick={() => send("internal", "Internal note saved (staff only).")}>Add internal note</Button>
        </div>
      </div>
    );
  }

  if (!permissions.is_requester) return null;
  const waitingOnMe = ticket.status === "waiting" && ticket.waiting_on === "employee";
  return (
    <form
      onSubmit={(e) => { e.preventDefault(); send("reply", finished ? "Ticket reopened. The team was told it isn't fixed." : "Reply sent."); }}
      style={{ marginTop: "var(--space-5)", display: "grid", gap: "var(--space-2)" }}
    >
      <label style={labelStyle}>
        {waitingOnMe ? "Answer their question" : finished ? "Still not fixed? Tell us what's happening" : "Add more details"}
        <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} style={fieldStyle} />
      </label>
      <FilePicker files={files} onChange={setFiles} disabled={saving} />
      <Button type="submit" disabled={saving || !ready}>{finished ? "Reopen with this message" : "Send"}</Button>
    </form>
  );
}

/** The real conversation that led to this ticket — every ticket is created automatically from
 * a specific agent run. Fetched lazily (only once expanded) since it's not needed for every
 * ticket view. */
function TicketConversation({ runId }: { runId: string }) {
  const [open, setOpen] = useState(false);
  const [run, setRun] = useState<RunEventsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  function toggle() {
    if (!open && !run) {
      apiGet<RunEventsResponse>(`/runs/${runId}/events`)
        .then(setRun)
        .catch((err) => setError(err instanceof Error ? err.message : "Failed to load the conversation"));
    }
    setOpen((o) => !o);
  }

  return (
    <div style={{ marginTop: "var(--space-2)" }}>
      <button
        onClick={toggle}
        aria-expanded={open}
        style={{
          fontSize: "0.875rem", fontWeight: 600, color: "var(--accent-primary)", background: "none", border: "none",
          textDecoration: "underline", cursor: "pointer", padding: "var(--space-2) 0", minHeight: 44,
        }}
      >
        {open ? "Hide the AI conversation" : "See every step the AI took"}
      </button>

      {open && (
        <div tabIndex={0} style={{ display: "grid", gap: "var(--space-2)", maxHeight: 280, overflowY: "auto", paddingLeft: "var(--space-2)", borderLeft: "2px solid var(--border-subtle)" }}>
          {error && <p style={{ color: "var(--danger)", fontSize: "0.8125rem" }}>{error}</p>}
          {!run && !error && <p style={{ fontSize: "0.8125rem", color: "var(--text-muted)" }}>Loading...</p>}
          {run?.events.map((e: AgentEventPayload, i: number) => (
            <div key={i} style={{ display: "flex", gap: "var(--space-2)", alignItems: "flex-start", fontSize: "0.8125rem" }}>
              {isAgentKey(e.agent) && <AgentAvatar agent={e.agent} size={28} style={{ marginTop: 2 }} />}
              <span>
                <strong style={{ color: "var(--text-secondary)" }}>{isAgentKey(e.agent) ? AGENTS[e.agent].name : e.agent}</strong>{" "}
                <span style={{ color: "var(--text-muted)" }}>{e.caption}</span>
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
