/** Audit Log (admin): who did what, and when, in plain words.
 *
 * Every entry comes from the server already written as a sentence (backend/app/audit_text.py),
 * with who did it (name + role, as they were then), the area, and what it affected. 25 at a time,
 * newest first (GET /api/admin/audit-log/paged), filterable by area, name / ticket and period.
 *
 * Live: on the first page, every 15 seconds while the tab is visible, the page asks
 * GET /api/admin/audit-log/new whether anything newer arrived (one small count) and only then
 * reloads; new entries are marked "New" and announced to screen readers. Older pages don't move.
 */
import { AlertTriangle, ChevronDown, ChevronRight, Clock, FileText, HelpCircle, MapPin, Search, User } from "lucide-react";
import { Fragment, useCallback, useEffect, useRef, useState } from "react";

import { apiGet } from "../../api/client";
import type { AuditCategory, AuditLogEntry, Paged } from "../../api/types";
import InfoBanner from "../../components/ui/InfoBanner";
import Pager from "../../components/ui/Pager";
import Panel from "../../components/ui/Panel";
import DashboardHeader from "../../components/dashboard/DashboardHeader";
import PageTransition from "../../design/pageTransition";

const LIVE_EVERY_MS = 15_000;
const NEW_FOR_MS = 60_000;

const PERIODS = [
  { key: "today", label: "Today", phrase: "today" },
  { key: "7d", label: "Last 7 days", phrase: "in the last 7 days" },
  { key: "30d", label: "Last 30 days", phrase: "in the last 30 days" },
  { key: "90d", label: "Last 90 days", phrase: "in the last 90 days" },
  { key: "all", label: "All time", phrase: "in all" },
] as const;

const fieldStyle: React.CSSProperties = {
  fontFamily: "var(--font-body)", fontSize: "0.875rem", padding: "var(--space-2) var(--space-3)",
  borderRadius: "var(--radius-md)", border: "1px solid var(--border-strong)",
  background: "var(--bg-elevated)", color: "var(--text-primary)",
};
const labelStyle: React.CSSProperties = {
  display: "grid", gap: "var(--space-1)", fontSize: "0.8125rem", color: "var(--text-secondary)", fontWeight: 600,
};
const cell: React.CSSProperties = { padding: "var(--space-3) var(--space-4)", verticalAlign: "top" };

function timeAgo(iso: string): string {
  const s = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  const d = Math.floor(s / 86400);
  return d === 1 ? "yesterday" : `${d} days ago`;
}

function exactTime(iso: string, seconds = false): string {
  return new Date(iso).toLocaleString(undefined, {
    day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
    ...(seconds ? { second: "2-digit" } : {}),
  });
}

function Section({ icon: Icon, label, children }: { icon: typeof User; label: string; children: React.ReactNode }) {
  return (
    <div style={{ display: "grid", gridTemplateColumns: "minmax(88px, max-content) 1fr", gap: "var(--space-3)", padding: "var(--space-2) 0" }}>
      <dt style={{ display: "flex", alignItems: "center", gap: 6, color: "var(--text-secondary)", fontWeight: 600, alignSelf: "start" }}>
        <Icon size={14} aria-hidden="true" /> {label}
      </dt>
      <dd style={{ margin: 0, color: "var(--text-primary)", display: "grid", gap: 4, minWidth: 0, overflowWrap: "anywhere" }}>{children}</dd>
    </div>
  );
}

const muted: React.CSSProperties = { color: "var(--text-muted)", fontSize: "0.75rem" };

/** The five questions an audit entry answers. */
function EntryDetails({ e }: { e: AuditLogEntry }) {
  const ownAccount = e.target_label && e.target_label === e.actor_name;
  return (
    <div style={{ maxWidth: 900 }}>
    <dl style={{ margin: 0, display: "grid" }}>
      <Section icon={User} label="Who">
        <span>
          <strong>{e.actor_name}</strong>
          {e.actor_role ? ` · ${e.actor_role}` : ""}
          {e.actor_email ? <span style={{ color: "var(--text-secondary)" }}> · {e.actor_email}</span> : null}
        </span>
      </Section>
      <Section icon={FileText} label="What">
        <span>{e.text}{e.note && e.changes.length !== 1 ? ` (${e.note})` : ""}</span>
        {e.target_label && !e.text.includes(e.target_label) && (
          <span style={{ color: "var(--text-secondary)" }}>Affected: {ownAccount ? "their own account" : e.target_label}</span>
        )}
        {e.changes.length > 0 && (
          <table style={{ borderCollapse: "collapse", fontSize: "0.8125rem", marginTop: 4, width: "auto" }}>
            <caption className="sr-only">What changed</caption>
            <thead>
              <tr>
                {["Changed", "Before", "After"].map((h) => (
                  <th key={h} scope="col" style={{ textAlign: "left", padding: "2px 16px 2px 0", ...muted, fontWeight: 600 }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {e.changes.map((c) => (
                <tr key={c.field}>
                  <th scope="row" style={{ textAlign: "left", padding: "2px 16px 2px 0", fontWeight: 600 }}>{c.field}</th>
                  <td style={{ padding: "2px 16px 2px 0", color: "var(--text-secondary)" }}>{c.before}</td>
                  <td style={{ padding: "2px 0" }}>→ {c.after}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {e.changes_missing && <span style={muted}>{e.changes_missing}</span>}
        {e.facts.length > 0 && (
          <span style={{ color: "var(--text-secondary)" }}>
            {e.facts.map(([k, v]) => `${k}: ${v}`).join(" · ")}
          </span>
        )}
      </Section>
      <Section icon={Clock} label="When">
        <span>{exactTime(e.ts, true)} <span style={{ color: "var(--text-secondary)" }}>({timeAgo(e.ts)})</span></span>
      </Section>
      <Section icon={MapPin} label="Where">
        <span>{e.where}</span>
        {e.ip && <span style={{ color: "var(--text-secondary)" }}>Computer (IP address): {e.ip}</span>}
      </Section>
      <Section icon={HelpCircle} label="Why">
        {e.why ? <span>{e.why}</span> : <span style={{ color: "var(--text-secondary)" }}>No reason is asked for this kind of action.</span>}
      </Section>
    </dl>
      <p style={{ ...muted, margin: "var(--space-1) 0 0", paddingTop: "var(--space-2)", borderTop: "1px solid var(--border-subtle)" }}>
        Entry ID {e.id}
      </p>
    </div>
  );
}

export default function AuditLog() {
  const [list, setList] = useState<Paged<AuditLogEntry> | null>(null);
  const [page, setPage] = useState(1);
  const [categories, setCategories] = useState<AuditCategory[]>([]);
  const [category, setCategory] = useState("");
  const [period, setPeriod] = useState<(typeof PERIODS)[number]["key"]>("7d");
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState(""); // `search`, applied 300 ms after typing stops
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [fresh, setFresh] = useState<Set<string>>(new Set());
  const [checkedAt, setCheckedAt] = useState<Date | null>(null);
  const [announce, setAnnounce] = useState("");
  const shownIds = useRef<Set<string>>(new Set());

  useEffect(() => {
    apiGet<AuditCategory[]>("/admin/audit-log/categories").then(setCategories).catch(() => {});
  }, []);

  useEffect(() => {
    const t = setTimeout(() => setQuery(search.trim()), 300);
    return () => clearTimeout(t);
  }, [search]);

  const filters = useCallback(() => {
    const qs = new URLSearchParams({ period });
    if (category) qs.set("category", category);
    if (query) qs.set("q", query);
    return qs;
  }, [category, period, query]);

  const load = useCallback(
    async (markNew: boolean) => {
      const qs = filters();
      qs.set("page", String(page));
      const data = await apiGet<Paged<AuditLogEntry>>(`/admin/audit-log/paged?${qs}`);
      if (markNew) {
        const added = data.items.filter((e) => !shownIds.current.has(e.id)).map((e) => e.id);
        if (added.length) {
          setFresh((f) => new Set([...f, ...added]));
          setAnnounce(`${added.length} new audit ${added.length === 1 ? "entry" : "entries"}.`);
          setTimeout(() => setFresh((f) => new Set([...f].filter((id) => !added.includes(id)))), NEW_FOR_MS);
        }
      }
      shownIds.current = new Set(data.items.map((e) => e.id));
      setList(data);
      setCheckedAt(new Date());
      setError(null);
    },
    [filters, page],
  );

  // A new filter or page: load it (never marked "new").
  useEffect(() => {
    setFresh(new Set());
    load(false).catch((err) => setError(err instanceof Error ? err.message : "Failed to load the audit log"));
  }, [load]);

  // Live: on page 1 only, and only while this tab is visible.
  useEffect(() => {
    if (page !== 1) return;
    const id = setInterval(async () => {
      if (document.visibilityState !== "visible") return;
      const newest = list?.items[0]?.ts ?? checkedAt?.toISOString();
      if (!newest) return;
      try {
        const qs = filters();
        qs.set("since", newest);
        const { count } = await apiGet<{ count: number }>(`/admin/audit-log/new?${qs}`);
        if (count > 0) await load(true);
        else setCheckedAt(new Date());
      } catch {
        // A missed check is fine: the next one tries again.
      }
    }, LIVE_EVERY_MS);
    return () => clearInterval(id);
  }, [page, list, checkedAt, filters, load]);

  function toggle(id: string) {
    setOpen((o) => {
      const next = new Set(o);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function changeFilter(apply: () => void) {
    apply();
    setPage(1);
    setOpen(new Set());
  }

  const entries = list?.items ?? null;
  const periodPhrase = PERIODS.find((p) => p.key === period)?.phrase ?? "";

  return (
    <PageTransition routeKey="audit-log">
    <div>
      <DashboardHeader title="Audit Log" subtitle="Who did what, and when. Newest first." />
      <InfoBanner id="audit-log-v2">
        A permanent record of sign-ins, tickets, leave, access requests, password resets, people and policy changes.
        What people wrote (chat messages, ticket replies and notes) is not copied here, and private HR cases are never included.
      </InfoBanner>

      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "flex-end", gap: "var(--space-3)", marginBottom: "var(--space-4)" }}>
        <label style={{ ...labelStyle, flex: "1 1 240px" }}>
          Search
          <span style={{ position: "relative", display: "block" }}>
            <Search size={14} aria-hidden="true" style={{ position: "absolute", left: 10, top: "50%", transform: "translateY(-50%)", color: "var(--text-muted)" }} />
            <input
              type="search"
              value={search}
              onChange={(e) => changeFilter(() => setSearch(e.target.value))}
              placeholder="A person's name or a ticket number"
              style={{ ...fieldStyle, width: "100%", paddingLeft: 30, boxSizing: "border-box" }}
            />
          </span>
        </label>
        <label style={labelStyle}>
          Area
          <select value={category} onChange={(e) => changeFilter(() => setCategory(e.target.value))} style={fieldStyle}>
            <option value="">All areas</option>
            {categories.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
          </select>
        </label>
        <label style={labelStyle}>
          Period
          <select value={period} onChange={(e) => changeFilter(() => setPeriod(e.target.value as typeof period))} style={fieldStyle}>
            {PERIODS.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
          </select>
        </label>
      </div>

      <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", gap: "var(--space-2)", marginBottom: "var(--space-3)", fontSize: "0.8125rem", color: "var(--text-secondary)" }}>
        <span>
          {list ? `${list.total.toLocaleString()} ${list.total === 1 ? "entry" : "entries"} ${periodPhrase}` : " "}
          {query ? ` matching “${query}”` : ""}
        </span>
        <span>
          {page === 1 ? (
            <>
              <span aria-hidden="true" style={{ display: "inline-block", width: 8, height: 8, borderRadius: "50%", background: "var(--success)", marginRight: 6 }} />
              Live{checkedAt ? ` · checked ${checkedAt.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" })}` : ""}
            </>
          ) : (
            "Live updates pause on older pages. Go to page 1 to see new entries."
          )}
        </span>
      </div>
      <div className="sr-only" role="status" aria-live="polite">{announce}</div>

      <Panel style={{ padding: 0, overflow: "hidden" }}>
        {error ? (
          <p role="alert" style={{ fontSize: "0.8125rem", padding: "var(--space-5)", color: "var(--danger)" }}>{error}</p>
        ) : !entries ? (
          <p style={{ fontSize: "0.8125rem", padding: "var(--space-5)" }}>Loading...</p>
        ) : entries.length === 0 ? (
          <p style={{ fontSize: "0.8125rem", padding: "var(--space-5)" }}>
            Nothing recorded {periodPhrase}{category || query ? " that matches these filters" : ""}.
          </p>
        ) : (
          // position: relative keeps the hidden screen-reader labels inside this scroll box on phones.
          <div style={{ overflowX: "auto", position: "relative" }}>
            <table style={{ width: "100%", minWidth: 760, borderCollapse: "collapse", fontSize: "0.8125rem" }}>
              <caption className="sr-only">Audit log entries, newest first</caption>
              <thead>
                <tr style={{ textAlign: "left", borderBottom: "1px solid var(--border-subtle)" }}>
                  {["When", "Who", "What happened", "Area"].map((h) => (
                    <th key={h} scope="col" style={{ ...cell, fontSize: "0.8125rem", color: "var(--text-muted)" }}>{h}</th>
                  ))}
                  <th scope="col" style={cell}><span className="sr-only">Details</span></th>
                </tr>
              </thead>
              <tbody>
                {entries.map((e) => {
                  const expanded = open.has(e.id);
                  const isNew = fresh.has(e.id);
                  return (
                    <Fragment key={e.id}>
                      <tr style={{ borderBottom: expanded ? "none" : "1px solid var(--border-subtle)", background: isNew ? "var(--brand-tint)" : undefined }}>
                        <td style={{ ...cell, whiteSpace: "nowrap" }}>
                          <time dateTime={e.ts} title={exactTime(e.ts, true)}>
                            <span style={{ display: "block", color: "var(--text-primary)" }}>{timeAgo(e.ts)}</span>
                            <span style={{ display: "block", color: "var(--text-muted)", fontSize: "0.75rem" }}>{exactTime(e.ts)}</span>
                          </time>
                        </td>
                        <td style={cell}>
                          <span style={{ display: "block", fontWeight: 600, color: "var(--text-primary)" }}>{e.actor_name}</span>
                          {e.actor_role && <span style={{ display: "block", color: "var(--text-muted)", fontSize: "0.75rem" }}>{e.actor_role}</span>}
                        </td>
                        <td style={cell}>
                          <span style={{ display: "flex", alignItems: "flex-start", gap: "var(--space-2)", color: "var(--text-primary)" }}>
                            {e.tone === "danger" && (
                              <AlertTriangle size={14} color="var(--danger)" style={{ flexShrink: 0, marginTop: 2 }} aria-label="Needs attention" role="img" />
                            )}
                            <span>
                              {e.text}
                              {isNew && (
                                <span style={{ marginLeft: "var(--space-2)", padding: "0 8px", borderRadius: "var(--radius-full)", border: "1.5px solid var(--accent-primary)", color: "var(--accent-primary)", fontSize: "0.75rem", fontWeight: 600 }}>
                                  New
                                </span>
                              )}
                            </span>
                          </span>
                          {e.note && <span style={{ display: "block", color: "var(--text-muted)", fontSize: "0.75rem", marginTop: 2 }}>{e.note}</span>}
                        </td>
                        <td style={{ ...cell, whiteSpace: "nowrap", color: "var(--text-secondary)" }}>{e.category_label}</td>
                        <td style={{ ...cell, textAlign: "right" }}>
                          <button
                            type="button"
                            onClick={() => toggle(e.id)}
                            aria-expanded={expanded}
                            aria-controls={`audit-${e.id}`}
                            style={{ display: "inline-flex", alignItems: "center", gap: 4, background: "none", border: "none", color: "var(--accent-primary)", fontFamily: "var(--font-body)", fontSize: "0.8125rem", fontWeight: 600, cursor: "pointer", padding: "var(--space-1)" }}
                          >
                            {expanded ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
                            Details<span className="sr-only"> for: {e.actor_name}, {e.text}</span>
                          </button>
                        </td>
                      </tr>
                      {expanded && (
                        <tr id={`audit-${e.id}`} style={{ borderBottom: "1px solid var(--border-subtle)", background: "var(--bg)" }}>
                          <td colSpan={5} style={{ padding: "var(--space-2) var(--space-4) var(--space-4)" }}>
                            <EntryDetails e={e} />
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {list && list.total > 0 && <Pager page={list.page} pageSize={list.page_size} total={list.total} onPage={setPage} label="Audit log pages" />}
      </Panel>
    </div>
    </PageTransition>
  );
}
