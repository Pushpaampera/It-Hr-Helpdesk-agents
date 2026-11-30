/** My requests: track everything I asked for in one place (GET /api/track): tickets, access
 * requests and leave, like Request Hub's tracking. Each row shows what it is, a small step bar and
 * the current status; opening it shows a dated timeline (who did what), a link to the full ticket,
 * and, for a rejected access request, "Send again with more detail"
 * (POST /api/approvals/{id}/resubmit: once per rejection, up to 3 attempts). Private HR cases stay
 * on Talk to HR. Every role has it; the bell and email for a decision link here.
 *
 * Accessibility: the filter is a group of pressed buttons; each row's details are a disclosure
 * (aria-expanded / aria-controls); the step bar is an ordered list that says each step's state in
 * words; the timeline is an ordered list with <time>. */
import { CalendarDays, Check, ChevronDown, KeyRound, Ticket, X } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { apiGet, apiPost } from "../../api/client";
import type { MyAccessRequest, TrackItem, TrackResponse, TrackStep } from "../../api/types";
import DashboardHeader from "../../components/dashboard/DashboardHeader";
import Badge from "../../components/ui/Badge";
import Button from "../../components/ui/Button";
import InfoBanner from "../../components/ui/InfoBanner";
import Panel from "../../components/ui/Panel";
import PageTransition from "../../design/pageTransition";

const LEVELS = [
  { value: "read", label: "Read (view only)" },
  { value: "write", label: "Write (view and change)" },
  { value: "admin", label: "Admin (full control)" },
];
const MAX_ATTEMPTS = 3;

const KIND: Record<TrackItem["kind"], { label: string; icon: LucideIcon }> = {
  ticket: { label: "Ticket", icon: Ticket },
  access: { label: "Access request", icon: KeyRound },
  leave: { label: "Leave", icon: CalendarDays },
};

type Filter = "open" | "finished" | "all";

const fieldStyle: React.CSSProperties = {
  display: "block", width: "100%", marginTop: 4, padding: "var(--space-2)", minHeight: 44, borderRadius: "var(--radius-sm)",
  background: "var(--bg-elevated)", border: "1px solid var(--border-strong)", color: "var(--text-primary)",
  fontFamily: "var(--font-body)", fontSize: "0.875rem",
};
const labelStyle: React.CSSProperties = { fontSize: "0.8125rem", color: "var(--text-secondary)", fontWeight: 600 };
const muted: React.CSSProperties = { fontSize: "0.8125rem", color: "var(--text-muted)" };

function timeAgo(iso: string): string {
  const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.round(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.round(hours / 24);
  return days < 30 ? `${days}d ago` : new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

const when = (iso: string) => new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

function tone(item: TrackItem): "success" | "danger" | "warning" | "info" {
  if (item.state === "done") return "success";
  if (item.state === "declined") return "danger";
  return item.status_label.startsWith("Waiting for your") ? "warning" : "info";
}

export default function MyRequests() {
  const [data, setData] = useState<TrackResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("open");
  const [chosen, setChosen] = useState(false);

  const load = useCallback(() => {
    apiGet<TrackResponse>("/track")
      .then((d) => {
        setData(d);
        // Nothing in progress: start on "Finished" so the page isn't empty.
        if (!chosen && d.counts.open === 0 && d.counts.finished > 0) setFilter("finished");
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Your requests couldn't be loaded."));
  }, [chosen]);

  useEffect(load, [load]);

  if (error) return <Panel style={{ padding: "var(--space-5)", color: "var(--danger)" }}>{error}</Panel>;

  const items = (data?.items ?? []).filter((i) => filter === "all" || (filter === "open" ? i.state === "open" : i.state !== "open"));
  const FILTERS: { key: Filter; label: string; count?: number }[] = [
    { key: "open", label: "In progress", count: data?.counts.open },
    { key: "finished", label: "Finished", count: data?.counts.finished },
    { key: "all", label: "All" },
  ];

  return (
    <PageTransition routeKey="my-requests">
      <div>
        <DashboardHeader title="My requests" subtitle="Track everything you've asked for: tickets, access and leave." />
        <InfoBanner id="my-requests-track">
          Open a request to see each step and who did what. Access requests go to your manager (or an admin), leave
          goes to HR, and tickets go to IT support or HR. You're notified at every step.
        </InfoBanner>
        {notice && <p role="status" style={{ fontSize: "0.875rem", color: "var(--accent-primary)", margin: "0 0 var(--space-3)", fontWeight: 600 }}>{notice}</p>}

        <div role="group" aria-label="Show" className="track__filters">
          {FILTERS.map((f) => (
            <button
              key={f.key}
              type="button"
              aria-pressed={filter === f.key}
              className={`track__filter${filter === f.key ? " track__filter--on" : ""}`}
              onClick={() => { setChosen(true); setFilter(f.key); }}
            >
              {f.label}
              {f.count !== undefined && <span className="track__count">{f.count}</span>}
            </button>
          ))}
        </div>

        {!data ? (
          <Panel style={{ padding: "var(--space-5)" }}>Loading...</Panel>
        ) : items.length === 0 ? (
          <Panel style={{ padding: "var(--space-5)" }}>
            <p style={{ fontSize: "0.875rem", margin: 0 }}>
              {filter === "open"
                ? "Nothing in progress. When you ask the assistant for something (leave, access, or help that needs a person), it shows up here."
                : "Nothing here yet."}
            </p>
          </Panel>
        ) : (
          <Panel style={{ padding: 0, overflow: "hidden" }}>
            <ul aria-label="Your requests" style={{ listStyle: "none", margin: 0, padding: 0 }}>
              {items.map((item) => (
                <TrackRow
                  key={`${item.kind}-${item.id}`}
                  item={item}
                  onResubmitted={(message) => { setNotice(message); load(); }}
                />
              ))}
            </ul>
          </Panel>
        )}
      </div>
    </PageTransition>
  );
}

function StepBar({ steps }: { steps: TrackStep[] }) {
  return (
    <ol className="track__steps" aria-label="Progress">
      {steps.map((s, i) => (
        <li key={`${s.label}-${i}`} className={`track__step track__step--${s.state}`}>
          <span className="track__dot" aria-hidden="true">
            {s.state === "done" && <Check size={11} strokeWidth={3} />}
            {s.state === "failed" && <X size={11} strokeWidth={3} />}
          </span>
          <span className="track__step-label">{s.label}</span>
          <span className="sr-only">
            {{ done: " (done)", current: " (now)", todo: " (not yet)", failed: " (no)" }[s.state]}
          </span>
        </li>
      ))}
    </ol>
  );
}

function TrackRow({ item, onResubmitted }: { item: TrackItem; onResubmitted: (message: string) => void }) {
  const [open, setOpen] = useState(false);
  const { label: kindLabel, icon: Icon } = KIND[item.kind];
  const detailsId = `track-${item.kind}-${item.id}`;

  return (
    <li style={{ borderBottom: "1px solid var(--border-subtle)" }}>
      <div className="track__row">
        <span className="track__icon" aria-hidden="true"><Icon size={18} /></span>
        <div style={{ minWidth: 0 }}>
          <p style={{ margin: 0, fontSize: "0.9375rem", fontWeight: 600, color: "var(--text-primary)" }}>{item.title}</p>
          <p style={{ ...muted, margin: "2px 0 0" }}>
            {kindLabel} · {item.ref} · updated {timeAgo(item.updated_at)}
          </p>
        </div>
        <StepBar steps={item.steps} />
        <div className="track__side">
          <Badge label={item.status_label} tone={tone(item)} />
          <button
            type="button"
            className="track__toggle"
            aria-expanded={open}
            aria-controls={detailsId}
            onClick={() => setOpen((o) => !o)}
          >
            {open ? "Hide" : "Details"}
            <ChevronDown size={16} aria-hidden="true" style={{ transform: open ? "rotate(180deg)" : undefined, transition: "transform 0.15s" }} />
            <span className="sr-only">: {item.title}</span>
          </button>
        </div>
      </div>

      {open && (
        <div id={detailsId} className="track__details">
          <ol className="track__timeline" aria-label="What happened">
            {item.timeline.map((t, i) => (
              <li key={i}>
                <time dateTime={t.at} style={muted}>{when(t.at)}</time>
                <span style={{ fontSize: "0.875rem" }}>{t.text}</span>
              </li>
            ))}
          </ol>
          {item.link && (
            <Link to={item.link} style={{ fontSize: "0.875rem", fontWeight: 600 }}>
              Open ticket {item.ref} →
            </Link>
          )}
          {item.access && <AccessActions request={item.access} onResubmitted={onResubmitted} />}
        </div>
      )}
    </li>
  );
}

/** A rejected access request: why, and "Send again with more detail" (unchanged rules). */
function AccessActions({ request: r, onResubmitted }: { request: MyAccessRequest; onResubmitted: (message: string) => void }) {
  const [open, setOpen] = useState(false);
  const [level, setLevel] = useState(r.payload.access_level ?? "read");
  const [detail, setDetail] = useState("");
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const tooShort = detail.trim().length < 10;

  async function send(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setProblem(null);
    try {
      const next = await apiPost<MyAccessRequest[]>(`/approvals/${r.id}/resubmit`, { justification: detail.trim(), access_level: level });
      const sent = next.find((n) => n.resubmitted_from === r.id);
      onResubmitted(`Sent again${sent?.approver_name ? ` to ${sent.approver_name}` : ""}. You'll get a notification when they decide.`);
    } catch (err) {
      setProblem(err instanceof Error ? err.message : "That didn't work. Please try again.");
    } finally {
      setSaving(false);
    }
  }

  if (r.status !== "rejected") return null;
  return (
    <div style={{ display: "grid", gap: "var(--space-3)" }}>
      {r.attempt > 1 && <p style={{ ...muted, margin: 0 }}>Attempt {r.attempt} of {MAX_ATTEMPTS}</p>}
      {!r.resubmitted && !r.can_resubmit && (
        <p style={{ ...muted, margin: 0 }}>This was tried {MAX_ATTEMPTS} times. If you still need it, please talk to IT support.</p>
      )}
      {r.can_resubmit && !open && (
        <div><Button onClick={() => setOpen(true)}>Send again with more detail</Button></div>
      )}
      {r.can_resubmit && open && (
        <form onSubmit={send} style={{ display: "grid", gap: "var(--space-3)", maxWidth: 640 }}>
          <label style={labelStyle}>
            Access level
            <select value={level} onChange={(e) => setLevel(e.target.value)} style={fieldStyle}>
              {LEVELS.map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}
            </select>
          </label>
          <label style={labelStyle}>
            What's changed, or what more can you tell them? (at least 10 characters)
            <textarea required rows={3} value={detail} onChange={(e) => setDetail(e.target.value)} maxLength={1000} style={fieldStyle}
              placeholder="e.g. I only need to read the sales dashboards for the Q3 report, for two weeks." />
          </label>
          {problem && <p role="alert" style={{ margin: 0, fontSize: "0.8125rem", color: "var(--danger)" }}>{problem}</p>}
          <div style={{ display: "flex", gap: "var(--space-2)", flexWrap: "wrap" }}>
            <Button type="submit" disabled={saving || tooShort}>Send again</Button>
            <Button variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
          </div>
        </form>
      )}
    </div>
  );
}
