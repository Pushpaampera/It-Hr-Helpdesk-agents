/** Audit Log (admin): every action people take in the HelpDesk, in plain words.
 *
 * Laid out like the recruitment tool's audit screen (operator, 2026-11-29):
 *   - four summary cards (GET /api/admin/audit-log/overview)
 *   - filters: time range (24 hours / 7 days / 30 days / all / custom dates), who, event type
 *     (grouped by area), search (name, ticket number or id), "Clear filters"
 *   - the event table: When | Who | Event (a coloured badge + the sentence) | Target | Details,
 *     25 at a time with "Load more" (GET /api/admin/audit-log/paged)
 *   - Details opens a side panel: who, when, where, what was affected, before → after, why
 *   - Refresh and Export CSV (GET /api/admin/audit-log/export.csv, the same filters)
 * Routine sign-ins, sign-outs and failed sign-ins are still recorded but not shown (the server
 * leaves them out). Live: every 15 seconds while the tab is visible it asks whether anything newer
 * arrived and offers "Show new events" instead of moving the list under the reader.
 *
 * Accessibility: real table with headers; filters are labelled; the time range is a group of
 * pressed buttons; the side panel is a modal dialog (focus moves in, Esc closes, focus returns). */
import {
  ArrowDownToLine, Clock, FileText, HelpCircle, Info, MapPin, RefreshCw, ScrollText, Search, ShieldCheck, Target,
  User, Users, X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { apiDownload, apiGet } from "../../api/client";
import type { AuditLogEntry, AuditOverview, Paged } from "../../api/types";
import DashboardHeader from "../../components/dashboard/DashboardHeader";
import Badge from "../../components/ui/Badge";
import Button from "../../components/ui/Button";
import InfoBanner from "../../components/ui/InfoBanner";
import Panel from "../../components/ui/Panel";
import PageTransition from "../../design/pageTransition";

const LIVE_EVERY_MS = 15_000;

type Range = "24h" | "7d" | "30d" | "all" | "custom";
const RANGES: { key: Range; label: string }[] = [
  { key: "24h", label: "24 hours" },
  { key: "7d", label: "7 days" },
  { key: "30d", label: "30 days" },
  { key: "all", label: "All time" },
  { key: "custom", label: "Custom" },
];

const num = (n: number) => n.toLocaleString();

function timeAgo(iso: string): string {
  const s = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  const d = Math.floor(s / 86400);
  return d === 1 ? "yesterday" : `${d} days ago`;
}

const exact = (iso: string, seconds = false) =>
  new Date(iso).toLocaleString(undefined, {
    day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", ...(seconds ? { second: "2-digit" } : {}),
  });

/** yyyy-mm-dd from a date box → that local midnight as ISO; plusDays 1 = the end of that day. */
const dayStart = (d: string, plusDays = 0) => {
  const [y, m, day] = d.split("-").map(Number);
  return new Date(y, m - 1, day + plusDays).toISOString();
};

const initials = (name: string) => name.split(" ").map((w) => w[0]).filter(Boolean).slice(0, 2).join("").toUpperCase();

function StatCard({ icon, label, value, hint }: { icon: ReactNode; label: string; value: number | undefined; hint: string }) {
  return (
    <Panel style={{ padding: "var(--space-4) var(--space-5)", display: "flex", alignItems: "center", gap: "var(--space-4)" }}>
      <span className="audit__stat-icon" aria-hidden="true">{icon}</span>
      <span style={{ display: "grid", gap: 2, minWidth: 0 }}>
        <span style={{ fontSize: "1.625rem", fontWeight: 700, lineHeight: 1.1 }}>{value === undefined ? "—" : num(value)}</span>
        <span style={{ fontSize: "0.875rem", fontWeight: 600 }}>{label}</span>
        <span style={{ fontSize: "0.8125rem", color: "var(--text-muted)" }}>{hint}</span>
      </span>
    </Panel>
  );
}

export default function AuditLog() {
  const [overview, setOverview] = useState<AuditOverview | null>(null);
  const [range, setRange] = useState<Range>("7d");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [actorId, setActorId] = useState("");
  const [action, setAction] = useState("");
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState(""); // `search`, applied 300 ms after typing stops
  const [rows, setRows] = useState<AuditLogEntry[] | null>(null);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loadingMore, setLoadingMore] = useState(false);
  const [newCount, setNewCount] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const [exportNote, setExportNote] = useState<string | null>(null);
  const [opened, setOpened] = useState<AuditLogEntry | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);
  const openerRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    const t = setTimeout(() => setQuery(search.trim()), 300);
    return () => clearTimeout(t);
  }, [search]);

  const loadOverview = useCallback(
    () => apiGet<AuditOverview>("/admin/audit-log/overview").then(setOverview).catch(() => undefined),
    [],
  );
  useEffect(() => {
    loadOverview();
  }, [loadOverview]);

  // The filters as a query string (shared by the list, the live check and the export).
  const filterQs = useMemo(() => {
    const qs = new URLSearchParams();
    if (range === "custom") {
      if (from) qs.set("start", dayStart(from));
      if (to) qs.set("end", dayStart(to, 1));
    } else {
      qs.set("period", range);
    }
    if (actorId) qs.set("actor_id", actorId);
    if (action) qs.set("action", action);
    if (query) qs.set("q", query);
    return qs.toString();
  }, [range, from, to, actorId, action, query]);

  const loadFirst = useCallback(() => {
    setError(null);
    return apiGet<Paged<AuditLogEntry>>(`/admin/audit-log/paged?${filterQs}&page=1`)
      .then((d) => {
        setRows(d.items);
        setTotal(d.total);
        setPage(1);
        setNewCount(0);
        setUpdatedAt(new Date());
      })
      .catch((err) => setError(err instanceof Error ? err.message : "The audit log couldn't be loaded."));
  }, [filterQs]);
  useEffect(() => {
    loadFirst();
  }, [loadFirst]);

  async function loadMore() {
    setLoadingMore(true);
    try {
      const d = await apiGet<Paged<AuditLogEntry>>(`/admin/audit-log/paged?${filterQs}&page=${page + 1}`);
      setRows((r) => [...(r ?? []), ...d.items.filter((e) => !(r ?? []).some((x) => x.id === e.id))]);
      setTotal(d.total);
      setPage(page + 1);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't load more.");
    } finally {
      setLoadingMore(false);
    }
  }

  // Live: ask whether anything newer arrived; offer to show it rather than moving the list.
  const newest = rows?.[0]?.ts;
  useEffect(() => {
    if (!newest) return;
    const id = setInterval(() => {
      if (document.visibilityState !== "visible") return;
      apiGet<{ count: number }>(`/admin/audit-log/new?${filterQs}&since=${encodeURIComponent(newest)}`)
        .then((d) => setNewCount(d.count))
        .catch(() => undefined);
    }, LIVE_EVERY_MS);
    return () => clearInterval(id);
  }, [filterQs, newest]);

  // Reloads the list and the cards; the button spins meanwhile and the time it finished is shown,
  // so a refresh with nothing new still visibly happened.
  async function refresh() {
    setRefreshing(true);
    try {
      await Promise.all([loadFirst(), loadOverview()]);
    } finally {
      setRefreshing(false);
    }
  }

  async function exportCsv() {
    setExporting(true);
    setExportNote(null);
    try {
      await apiDownload(`/admin/audit-log/export.csv?${filterQs}`, "audit-log.csv");
      setExportNote(total > 10_000 ? "Exported the newest 10,000 events. Narrow the filters to export older ones." : "CSV downloaded.");
    } catch (err) {
      setExportNote(err instanceof Error ? `Export failed: ${err.message}` : "Export failed.");
    } finally {
      setExporting(false);
    }
  }

  const filtered = Boolean(actorId || action || query || range !== "7d");
  function clearFilters() {
    setRange("7d");
    setFrom("");
    setTo("");
    setActorId("");
    setAction("");
    setSearch("");
  }

  // Event types grouped by area for the dropdown.
  const groups = useMemo(() => {
    const map = new Map<string, AuditOverview["events"]>();
    for (const e of overview?.events ?? []) map.set(e.category_label, [...(map.get(e.category_label) ?? []), e]);
    return [...map.entries()];
  }, [overview]);

  const s = overview?.summary;

  return (
    <PageTransition routeKey="audit-log">
      <div>
        <DashboardHeader title="Audit Log" subtitle="Every action people take in the HelpDesk, recorded by the server as it happens." />
        <InfoBanner id="audit-log-v2">
          Tickets, leave, access requests, passwords, people and policy changes: who did it, what changed, where and why.
          Routine sign-ins and sign-outs are left out. What people wrote is never copied here, and private HR cases are never included.
        </InfoBanner>

        <div className="audit__stats">
          <StatCard icon={<ScrollText size={20} />} label="Total events" value={s?.total} hint="Since the log began" />
          <StatCard icon={<Clock size={20} />} label="Last 24 hours" value={s?.last_24h} hint="Events today and overnight" />
          <StatCard icon={<Users size={20} />} label="People" value={s?.people} hint="With recorded actions" />
          <StatCard icon={<ShieldCheck size={20} />} label="People & access changes" value={s?.changes} hint="People added or changed, access decisions" />
        </div>

        <Panel style={{ padding: "var(--space-4) var(--space-5)", marginBottom: "var(--space-4)" }}>
          <section aria-label="Filters" style={{ display: "grid", gap: "var(--space-4)" }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "var(--space-3)", flexWrap: "wrap" }}>
              <div role="group" aria-label="Time range" className="audit__segments">
                {RANGES.map((r) => (
                  <button
                    key={r.key}
                    type="button"
                    aria-pressed={range === r.key}
                    className={`audit__segment${range === r.key ? " audit__segment--on" : ""}`}
                    onClick={() => setRange(r.key)}
                  >
                    {r.label}
                  </button>
                ))}
              </div>
              {filtered && <Button variant="ghost" onClick={clearFilters}>Clear filters</Button>}
            </div>
            {range === "custom" && (
              <div className="audit__dates">
                <label className="audit__label">
                  From
                  <input type="date" className="audit__field" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)} />
                </label>
                <label className="audit__label">
                  To
                  <input type="date" className="audit__field" value={to} min={from || undefined} onChange={(e) => setTo(e.target.value)} />
                </label>
              </div>
            )}
            <div className="audit__filters">
              <label className="audit__label">
                Who
                <select className="audit__field" value={actorId} onChange={(e) => setActorId(e.target.value)}>
                  <option value="">Everyone</option>
                  {overview?.actors.map((a) => (
                    <option key={a.id} value={a.id}>{a.name}{a.role ? ` (${a.role})` : ""}</option>
                  ))}
                </select>
              </label>
              <label className="audit__label">
                Event type
                <select className="audit__field" value={action} onChange={(e) => setAction(e.target.value)}>
                  <option value="">All events</option>
                  {groups.map(([area, events]) => (
                    <optgroup key={area} label={area}>
                      {events.map((e) => <option key={e.action} value={e.action}>{e.label}</option>)}
                    </optgroup>
                  ))}
                </select>
              </label>
              <label className="audit__label">
                Search
                <span style={{ position: "relative", display: "block" }}>
                  <Search size={16} aria-hidden="true" style={{ position: "absolute", left: 12, top: 14, color: "var(--text-muted)" }} />
                  <input
                    type="search"
                    className="audit__field"
                    style={{ paddingLeft: 36, width: "100%" }}
                    placeholder="Name, ticket number or ID"
                    value={search}
                    maxLength={100}
                    onChange={(e) => setSearch(e.target.value)}
                  />
                </span>
              </label>
            </div>
          </section>
        </Panel>

        <Panel style={{ padding: 0, overflow: "hidden" }}>
          <div className="audit__head">
            <h2 style={{ fontSize: "1rem", margin: 0, display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
              <span className="live__dot" aria-hidden="true" /> Events
            </h2>
            <span role="status" aria-live="polite" style={{ fontSize: "0.8125rem", color: "var(--text-muted)" }}>
              {rows ? `Showing ${num(rows.length)} of ${num(total)}${filtered ? " matching" : ""} event${total === 1 ? "" : "s"}` : ""}
              {updatedAt && ` · Updated ${updatedAt.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", second: "2-digit" })}`}
            </span>
            <span style={{ display: "flex", gap: "var(--space-2)", marginLeft: "auto", flexWrap: "wrap" }}>
              <Button variant="ghost" onClick={refresh} disabled={refreshing} style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                <RefreshCw size={15} aria-hidden="true" className={refreshing ? "spin" : undefined} /> {refreshing ? "Refreshing…" : "Refresh"}
              </Button>
              <Button onClick={exportCsv} disabled={exporting || !rows?.length} style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                <ArrowDownToLine size={15} aria-hidden="true" /> {exporting ? "Exporting…" : "Export CSV"}
              </Button>
            </span>
          </div>
          {exportNote && <p role="status" style={{ margin: "0 var(--space-5) var(--space-3)", fontSize: "0.8125rem", color: "var(--accent-primary)", fontWeight: 600 }}>{exportNote}</p>}
          {newCount > 0 && (
            <div style={{ padding: "0 var(--space-5) var(--space-3)" }}>
              <button type="button" className="audit__new" onClick={refresh}>
                {newCount} new event{newCount === 1 ? "" : "s"} · Show
              </button>
            </div>
          )}

          {error && !rows ? (
            <p role="alert" style={{ padding: "var(--space-5)", color: "var(--danger)", margin: 0 }}>{error}</p>
          ) : !rows ? (
            <p style={{ padding: "var(--space-5)", margin: 0 }}>Loading...</p>
          ) : rows.length === 0 ? (
            <div style={{ padding: "var(--space-6) var(--space-5)", textAlign: "center", display: "grid", gap: "var(--space-3)", justifyItems: "center" }}>
              <ScrollText size={28} aria-hidden="true" style={{ color: "var(--text-muted)" }} />
              <p style={{ margin: 0, fontWeight: 600 }}>{filtered ? "No matching events" : "No events yet"}</p>
              <p style={{ margin: 0, fontSize: "0.875rem", color: "var(--text-muted)" }}>
                {filtered ? "Try a wider time range or other filters." : "Actions such as approving leave or resolving a ticket appear here."}
              </p>
              {filtered && <Button variant="ghost" onClick={clearFilters}>Clear filters</Button>}
            </div>
          ) : (
            <>
              <div className="audit__scroll">
                <table className="audit__table">
                  <caption className="sr-only">Audit log events, newest first</caption>
                  <thead>
                    <tr>
                      <th scope="col">When</th>
                      <th scope="col">Who</th>
                      <th scope="col">Event</th>
                      <th scope="col">Target</th>
                      <th scope="col"><span className="sr-only">Details</span></th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((e) => (
                      <tr key={e.id}>
                        <td className="audit__when">
                          <time dateTime={e.ts} title={exact(e.ts, true)}>
                            <span style={{ display: "block", fontWeight: 600 }}>{timeAgo(e.ts)}</span>
                            <span style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>{exact(e.ts)}</span>
                          </time>
                        </td>
                        <td>
                          <span style={{ display: "flex", alignItems: "center", gap: "var(--space-3)" }}>
                            <span className="audit__avatar" aria-hidden="true">{e.actor_id ? initials(e.actor_name) : "AI"}</span>
                            <span style={{ display: "grid", minWidth: 0 }}>
                              <span style={{ fontWeight: 600 }}>{e.actor_name}</span>
                              <span style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>{e.actor_role ?? "Automatic"}</span>
                            </span>
                          </span>
                        </td>
                        <td>
                          <span style={{ display: "grid", gap: 4, justifyItems: "start" }}>
                            <Badge label={e.event} tone={e.tone} />
                            <span className="audit__text">{e.text}</span>
                          </span>
                        </td>
                        <td>
                          <span style={{ display: "grid", minWidth: 0 }}>
                            <span style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>{e.target_type_label}</span>
                            <span className="audit__target">{e.target_label ?? "—"}</span>
                          </span>
                        </td>
                        <td style={{ textAlign: "right" }}>
                          <button
                            type="button"
                            className="audit__details"
                            onClick={(ev) => {
                              openerRef.current = ev.currentTarget;
                              setOpened(e);
                            }}
                          >
                            Details<span className="sr-only">: {e.event} by {e.actor_name}, {timeAgo(e.ts)}</span>
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="audit__footer">
                <span>{num(rows.length)} of {num(total)} loaded</span>
                {rows.length < total && (
                  <Button variant="ghost" onClick={loadMore} disabled={loadingMore}>{loadingMore ? "Loading…" : "Load more"}</Button>
                )}
              </div>
            </>
          )}
        </Panel>

        {opened && (
          <DetailsPanel
            e={opened}
            onClose={() => {
              setOpened(null);
              openerRef.current?.focus();
            }}
          />
        )}
      </div>
    </PageTransition>
  );
}

function Row({ icon, label, children }: { icon: ReactNode; label: string; children: ReactNode }) {
  return (
    <div className="audit__drow">
      <dt><span aria-hidden="true">{icon}</span>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

/** The side panel for one entry: who, when, where, what it affected, what changed, why. */
function DetailsPanel({ e, onClose }: { e: AuditLogEntry; onClose: () => void }) {
  const panelRef = useRef<HTMLDivElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const ownAccount = e.target_label && e.target_label === e.actor_name;

  useEffect(() => {
    closeRef.current?.focus();
    function onKey(ev: KeyboardEvent) {
      if (ev.key === "Escape") onClose();
      if (ev.key === "Tab" && panelRef.current) {
        // Keep keyboard focus inside the panel while it is open.
        const items = panelRef.current.querySelectorAll<HTMLElement>("button, a[href], [tabindex]:not([tabindex='-1'])");
        const first = items[0];
        const last = items[items.length - 1];
        if (ev.shiftKey && document.activeElement === first) { ev.preventDefault(); last?.focus(); }
        else if (!ev.shiftKey && document.activeElement === last) { ev.preventDefault(); first?.focus(); }
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="audit__overlay" onMouseDown={(ev) => { if (ev.target === ev.currentTarget) onClose(); }}>
      <div ref={panelRef} role="dialog" aria-modal="true" aria-labelledby="audit-details-title" className="audit__panel">
        <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: "var(--space-3)" }}>
          <div style={{ display: "grid", gap: "var(--space-2)", minWidth: 0 }}>
            <span><Badge label={e.event} tone={e.tone} /></span>
            <h2 id="audit-details-title" style={{ fontSize: "1.125rem", margin: 0, lineHeight: 1.35 }}>{e.text}</h2>
            {e.note && e.changes.length !== 1 && <p style={{ margin: 0, fontSize: "0.875rem", color: "var(--text-secondary)" }}>{e.note}</p>}
          </div>
          <button ref={closeRef} type="button" className="audit__close" onClick={onClose} aria-label="Close details">
            <X size={18} aria-hidden="true" />
          </button>
        </div>

        <dl className="audit__dl">
          <Row icon={<User size={15} />} label="Who">
            <strong>{e.actor_name}</strong>
            {e.actor_role && <> · {e.actor_role}</>}
            {e.actor_email && <span className="audit__sub">{e.actor_email}</span>}
          </Row>
          <Row icon={<Clock size={15} />} label="When">
            {exact(e.ts, true)}
            <span className="audit__sub">{timeAgo(e.ts)}</span>
          </Row>
          <Row icon={<MapPin size={15} />} label="Where">
            {e.where}
            {e.ip && <span className="audit__sub">Computer (IP address): {e.ip}</span>}
          </Row>
          <Row icon={<Target size={15} />} label="Affected">
            {e.target_label ? (ownAccount ? "Their own account" : e.target_label) : "—"}
            <span className="audit__sub">{e.target_type_label} · {e.category_label}</span>
          </Row>
          <Row icon={<HelpCircle size={15} />} label="Why">
            {e.why ?? <span style={{ color: "var(--text-muted)" }}>No reason is asked for this kind of action.</span>}
          </Row>
        </dl>

        {(e.changes.length > 0 || e.changes_missing || e.facts.length > 0) && (
          <section aria-labelledby="audit-changed" style={{ display: "grid", gap: "var(--space-3)" }}>
            <h3 id="audit-changed" style={{ fontSize: "0.9375rem", margin: 0, display: "flex", alignItems: "center", gap: 6 }}>
              <FileText size={15} aria-hidden="true" /> {e.changes.length > 0 ? "What changed" : "More details"}
            </h3>
            {e.changes.length > 0 && (
              <table className="audit__changes">
                <thead>
                  <tr><th scope="col">Field</th><th scope="col">Before</th><th scope="col">After</th></tr>
                </thead>
                <tbody>
                  {e.changes.map((c) => (
                    <tr key={c.field}>
                      <th scope="row">{c.field}</th>
                      <td className="audit__before">{c.before}</td>
                      <td className="audit__after">{c.after}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {e.changes_missing && (
              <p style={{ margin: 0, fontSize: "0.8125rem", color: "var(--text-muted)", display: "flex", gap: 6 }}>
                <Info size={14} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} /> {e.changes_missing}
              </p>
            )}
            {e.facts.length > 0 && (
              <dl className="audit__facts">
                {e.facts.map(([k, v]) => (
                  <div key={k}><dt>{k}</dt><dd>{v}</dd></div>
                ))}
              </dl>
            )}
          </section>
        )}

        <p style={{ margin: 0, paddingTop: "var(--space-3)", borderTop: "1px solid var(--border-subtle)", fontSize: "0.75rem", color: "var(--text-muted)", overflowWrap: "anywhere" }}>
          Entry ID {e.id}
        </p>
      </div>
    </div>
  );
}
