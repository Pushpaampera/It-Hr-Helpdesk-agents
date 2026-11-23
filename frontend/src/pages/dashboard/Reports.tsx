/** Reports (HR + admin). Read-only figures from GET /api/reports/summary, /monthly and /breakdown:
 * how many questions the AI solved vs how many became tickets for staff, open and overdue
 * tickets, average rating, AI cost per month, and tickets by team / status / priority / category.
 * Period filter (30/90/180/365 days); admins can also pick a team (All / IT / HR). HR always see
 * HR data only — the backend enforces that, this page just doesn't offer the choice.
 * "Download CSV" / "Download Excel" fetch /api/reports/export.csv|.xlsx for the same filters. */
import { motion } from "framer-motion";
import { Download, FileSpreadsheet } from "lucide-react";
import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { apiDownload, apiGet } from "../../api/client";
import type { ReportBreakdown, ReportDays, ReportMonthly, ReportSummary, ReportTeam } from "../../api/types";
import DashboardHeader from "../../components/dashboard/DashboardHeader";
import Button from "../../components/ui/Button";
import ChartTable from "../../components/ui/ChartTable";
import InfoBanner from "../../components/ui/InfoBanner";
import InfoTooltip from "../../components/ui/InfoTooltip";
import Panel from "../../components/ui/Panel";
import StatCard from "../../components/ui/StatCard";
import { staggerContainer } from "../../design/motion";
import PageTransition from "../../design/pageTransition";
import { useAuthStore } from "../../store/authStore";

const PERIODS: ReportDays[] = [30, 90, 180, 365];
const TEAM_OPTIONS: { value: ReportTeam; label: string }[] = [
  { value: "all", label: "All teams" },
  { value: "it", label: "IT" },
  { value: "hr", label: "HR" },
];
const STATUS_LABEL: Record<string, string> = {
  open: "Open", in_progress: "In progress", waiting: "Waiting", resolved: "Resolved", closed: "Closed",
};
const PRIORITY_LABEL: Record<string, string> = { low: "Low", medium: "Medium", high: "High", urgent: "Urgent" };

const AXIS_TICK = { fill: "var(--text-secondary)", fontSize: "0.8125rem" };
const TOOLTIP_STYLE = {
  background: "var(--bg-elevated)", color: "var(--text-primary)", border: "1px solid var(--border-subtle)",
  borderRadius: 8, fontSize: "0.8125rem",
};
const LEGEND_STYLE = { fontSize: "0.8125rem", color: "var(--text-secondary)" };
const H2_STYLE = {
  fontSize: "0.875rem", color: "var(--text-secondary)", marginBottom: "var(--space-4)",
  display: "flex", alignItems: "center", gap: "var(--space-2)",
} as const;

/** "2026-11" -> "Nov 2026" */
function monthLabel(ym: string): string {
  const [y, m] = ym.split("-").map(Number);
  return new Date(y, m - 1, 1).toLocaleDateString(undefined, { month: "short", year: "numeric" });
}

/** null = nothing to measure that month (no question ended in an answer or a ticket). */
function pct(rate: number | null): string {
  return rate === null ? "—" : `${Math.round(rate * 100)}%`;
}

function ChartPanel({ title, info, children }: { title: string; info: string; children: ReactNode }) {
  return (
    <Panel style={{ padding: "var(--space-5)" }}>
      <h2 style={H2_STYLE}>
        {title}
        <InfoTooltip text={info} />
      </h2>
      {children}
    </Panel>
  );
}

function Empty({ children }: { children: ReactNode }) {
  return <p style={{ fontSize: "0.8125rem", color: "var(--text-muted)" }}>{children}</p>;
}

function CountBars({ caption, rows, label }: { caption: string; rows: { name: string; count: number }[]; label: string }) {
  if (rows.every((r) => r.count === 0)) return <Empty>No tickets in this period.</Empty>;
  return (
    <div style={{ height: 220 }}>
      <ChartTable caption={caption} columns={[label, "Tickets"]} rows={rows.map((r) => [r.name, r.count])} />
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={rows} accessibilityLayer>
          <CartesianGrid vertical={false} stroke="var(--border-subtle)" />
          <XAxis dataKey="name" tick={AXIS_TICK} axisLine={false} tickLine={false} />
          <YAxis allowDecimals={false} tick={AXIS_TICK} axisLine={false} tickLine={false} width={40} />
          <Tooltip contentStyle={TOOLTIP_STYLE} labelStyle={{ color: "var(--text-secondary)" }} />
          <Bar dataKey="count" name="Tickets" fill="var(--series-1)" radius={[4, 4, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export default function Reports() {
  const role = useAuthStore((s) => s.user?.role);
  const isAdmin = role === "admin";
  const [days, setDays] = useState<ReportDays>(30);
  const [team, setTeam] = useState<ReportTeam>(isAdmin ? "all" : "hr");
  const [summary, setSummary] = useState<ReportSummary | null>(null);
  const [monthly, setMonthly] = useState<ReportMonthly | null>(null);
  const [breakdown, setBreakdown] = useState<ReportBreakdown | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [downloading, setDownloading] = useState<"csv" | "xlsx" | null>(null);
  const [downloadMsg, setDownloadMsg] = useState<string | null>(null);

  // HR only ever ask for HR data (the backend refuses anything else for them).
  const query = `?days=${days}&team=${isAdmin ? team : "hr"}`;

  useEffect(() => {
    let cancelled = false;
    setError(null);
    Promise.all([
      apiGet<ReportSummary>(`/reports/summary${query}`),
      apiGet<ReportMonthly>(`/reports/monthly${query}`),
      apiGet<ReportBreakdown>(`/reports/breakdown${query}`),
    ])
      .then(([s, m, b]) => {
        if (cancelled) return;
        setSummary(s);
        setMonthly(m);
        setBreakdown(b);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Couldn't load the report");
      });
    return () => {
      cancelled = true;
    };
  }, [query]);

  async function download(kind: "csv" | "xlsx") {
    setDownloading(kind);
    setDownloadMsg(null);
    try {
      await apiDownload(`/reports/export.${kind}${query}`, `helpdesk-report.${kind}`);
      setDownloadMsg(kind === "csv" ? "CSV file downloaded." : "Excel file downloaded.");
    } catch (err) {
      setDownloadMsg(err instanceof Error ? `Download failed: ${err.message}` : "Download failed.");
    } finally {
      setDownloading(null);
    }
  }

  const months = (monthly?.months ?? []).map((m) => ({
    ...m,
    label: monthLabel(m.month),
    // null leaves a gap in the line instead of a misleading 0% for a month with no activity.
    rate_pct: m.ai_solved_rate === null ? null : Math.round(m.ai_solved_rate * 100),
  }));
  const hasMonthlyActivity = months.some((m) => m.conversations > 0 || m.tickets_created > 0);
  const showLeave = summary?.leave_requests != null;
  const teamName = TEAM_OPTIONS.find((t) => t.value === (isAdmin ? team : "hr"))?.label ?? "HR";

  return (
    <PageTransition routeKey="reports">
      <div>
        <DashboardHeader
          title="Reports"
          subtitle={isAdmin ? "How the helpdesk is doing, for every team." : "How the helpdesk is doing for HR."}
        />
        <InfoBanner id="reports">
          See how many questions the AI assistant solved on its own, how many needed a person, and how
          tickets are going. Pick a time period{isAdmin ? " and a team" : ""}, then download the same
          report as a CSV or Excel file.
        </InfoBanner>

        {/* Filters + downloads */}
        <Panel style={{ padding: "var(--space-4)", marginBottom: "var(--space-5)", display: "flex", flexWrap: "wrap", gap: "var(--space-4)", alignItems: "flex-end", justifyContent: "space-between" }}>
          <div style={{ display: "flex", flexWrap: "wrap", gap: "var(--space-5)", alignItems: "flex-end" }}>
            <div role="group" aria-labelledby="report-period-label">
              <div id="report-period-label" style={{ fontSize: "0.8125rem", fontWeight: 600, color: "var(--text-secondary)", marginBottom: "var(--space-2)" }}>
                Time period
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: "var(--space-2)" }}>
                {PERIODS.map((d) => (
                  <button
                    key={d}
                    type="button"
                    onClick={() => setDays(d)}
                    aria-pressed={days === d}
                    style={{
                      fontSize: "0.875rem", fontWeight: 600, padding: "0 var(--space-4)", minHeight: 44, borderRadius: "var(--radius-full)",
                      border: `2px solid ${days === d ? "var(--accent-primary)" : "var(--border-strong)"}`,
                      background: days === d ? "var(--accent-primary)" : "var(--bg-elevated)",
                      color: days === d ? "var(--text-on-accent)" : "var(--text-primary)", cursor: "pointer",
                    }}
                  >
                    Last {d} days
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label htmlFor="report-team" style={{ display: "block", fontSize: "0.8125rem", fontWeight: 600, color: "var(--text-secondary)", marginBottom: "var(--space-2)" }}>
                Team
              </label>
              {isAdmin ? (
                <select
                  id="report-team"
                  value={team}
                  onChange={(e) => setTeam(e.target.value as ReportTeam)}
                  style={{ fontSize: "0.875rem", minHeight: 44, padding: "0 var(--space-3)", borderRadius: "var(--radius-md)", background: "var(--bg-elevated)", border: "2px solid var(--border-strong)", color: "var(--text-primary)", fontFamily: "var(--font-body)" }}
                >
                  {TEAM_OPTIONS.map((t) => (
                    <option key={t.value} value={t.value}>{t.label}</option>
                  ))}
                </select>
              ) : (
                <output id="report-team" style={{ display: "flex", alignItems: "center", minHeight: 44, fontSize: "0.875rem", fontWeight: 600 }}>
                  HR
                </output>
              )}
            </div>
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", gap: "var(--space-2)" }}>
            <Button variant="ghost" onClick={() => download("csv")} disabled={downloading !== null} style={{ display: "inline-flex", alignItems: "center", gap: "var(--space-2)" }}>
              <Download size={18} aria-hidden="true" />
              {downloading === "csv" ? "Preparing CSV..." : "Download CSV"}
            </Button>
            <Button onClick={() => download("xlsx")} disabled={downloading !== null} style={{ display: "inline-flex", alignItems: "center", gap: "var(--space-2)" }}>
              <FileSpreadsheet size={18} aria-hidden="true" />
              {downloading === "xlsx" ? "Preparing Excel..." : "Download Excel"}
            </Button>
          </div>
        </Panel>
        <p role="status" aria-live="polite" style={{ fontSize: "0.8125rem", color: downloadMsg?.startsWith("Download failed") ? "var(--danger)" : "var(--text-muted)", marginTop: "calc(-1 * var(--space-3))", marginBottom: "var(--space-4)", minHeight: "1em" }}>
          {downloadMsg}
        </p>

        {error ? (
          <Panel style={{ padding: "var(--space-5)", color: "var(--danger)" }} role="alert">{error}</Panel>
        ) : !summary || !monthly || !breakdown ? (
          <Panel style={{ padding: "var(--space-5)" }}>Loading...</Panel>
        ) : (
          <>
            <h2 className="sr-only">Summary for {teamName}, last {days} days</h2>
            <motion.div
              key={query}
              initial="hidden"
              animate="visible"
              variants={staggerContainer()}
              style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))", gap: "var(--space-4)", marginBottom: "var(--space-5)" }}
            >
              <StatCard label="Questions asked" value={summary.conversations} infoText="Conversations with the AI assistant in this period." />
              <StatCard label="Solved by AI" value={summary.solved_by_ai} infoText="Questions the AI answered without anyone needing to raise a ticket." />
              {summary.ai_solved_rate !== null && (
                <StatCard label="AI-solved rate" value={Math.round(summary.ai_solved_rate * 100)} unit="%" infoText="Of the questions that ended in an answer or a ticket, the share the AI solved on its own." />
              )}
              <StatCard label="Resolved by staff" value={summary.resolved_by_staff} infoText="Tickets raised in this period that a person has resolved or closed." />
              <StatCard label="Open tickets" value={summary.tickets_open} infoText="Tickets raised in this period that aren't finished yet." />
              <StatCard label="Overdue tickets" value={summary.tickets_overdue} infoText="Unfinished tickets past their response-time target (4 hours urgent, 8 high, 24 medium, 72 low)." />
              {summary.avg_rating !== null && (
                <StatCard label="Average rating" value={summary.avg_rating} unit="/ 5" infoText={`Average of ${summary.ratings_count} rating${summary.ratings_count === 1 ? "" : "s"} people gave the AI's answers (1 to 5 stars).`} />
              )}
              <StatCard label="AI cost" value={summary.ai_cost_usd} unit="$" infoText="What the AI assistant cost to run in this period, in US dollars." />
              {showLeave && summary.leave_requests && (
                <StatCard label="Leave requests" value={summary.leave_requests.total} infoText={`${summary.leave_requests.pending} waiting, ${summary.leave_requests.approved} approved, ${summary.leave_requests.rejected} declined.`} />
              )}
            </motion.div>
            {(summary.avg_rating === null || summary.ai_solved_rate === null) && (
              <p style={{ fontSize: "0.8125rem", color: "var(--text-muted)", marginTop: "calc(-1 * var(--space-3))", marginBottom: "var(--space-4)" }}>
                {[
                  summary.ai_solved_rate === null ? "No question ended in an answer or a ticket in this period, so there is no AI-solved rate." : "",
                  summary.avg_rating === null ? "No ratings were given in this period." : "",
                ].filter(Boolean).join(" ")}
              </p>
            )}

            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(380px, 100%), 1fr))", gap: "var(--space-5)", marginBottom: "var(--space-5)" }}>
              <ChartPanel title="Solved by AI vs needed a person, per month" info="Each month: questions the AI solved on its own, and questions that became a ticket for staff.">
                {!hasMonthlyActivity ? (
                  <Empty>No activity in this period.</Empty>
                ) : (
                  <div style={{ height: 240 }}>
                    <ChartTable
                      caption="Questions solved by AI and escalated to staff, per month"
                      columns={["Month", "Solved by AI", "Needed a person"]}
                      rows={months.map((m) => [m.label, m.solved_by_ai, m.escalated_to_staff])}
                    />
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={months} accessibilityLayer>
                        <CartesianGrid vertical={false} stroke="var(--border-subtle)" />
                        <XAxis dataKey="label" tick={AXIS_TICK} axisLine={false} tickLine={false} />
                        <YAxis allowDecimals={false} tick={AXIS_TICK} axisLine={false} tickLine={false} width={40} />
                        <Tooltip contentStyle={TOOLTIP_STYLE} labelStyle={{ color: "var(--text-secondary)" }} />
                        <Legend wrapperStyle={LEGEND_STYLE} />
                        <Bar dataKey="solved_by_ai" name="Solved by AI" stackId="a" fill="var(--series-1)" />
                        <Bar dataKey="escalated_to_staff" name="Needed a person" stackId="a" fill="var(--series-2)" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </ChartPanel>

              <ChartPanel title="AI-solved rate per month" info="Each month: the share of questions the AI solved on its own, out of those that ended in an answer or a ticket.">
                {!hasMonthlyActivity ? (
                  <Empty>No activity in this period.</Empty>
                ) : (
                  <div style={{ height: 240 }}>
                    <ChartTable caption="AI-solved rate per month" columns={["Month", "AI-solved rate"]} rows={months.map((m) => [m.label, pct(m.ai_solved_rate)])} />
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={months} accessibilityLayer>
                        <CartesianGrid vertical={false} stroke="var(--border-subtle)" />
                        <XAxis dataKey="label" tick={AXIS_TICK} axisLine={false} tickLine={false} />
                        <YAxis domain={[0, 100]} tickFormatter={(v: number) => `${v}%`} tick={AXIS_TICK} axisLine={false} tickLine={false} width={48} />
                        <Tooltip contentStyle={TOOLTIP_STYLE} labelStyle={{ color: "var(--text-secondary)" }} formatter={(v: number) => [`${v}%`, "AI-solved rate"]} />
                        <Line type="monotone" dataKey="rate_pct" name="AI-solved rate" stroke="var(--series-2)" strokeWidth={2} dot={{ r: 4 }} />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </ChartPanel>

              <ChartPanel title="AI cost per month" info="What the AI assistant cost to run each month, in US dollars.">
                {!hasMonthlyActivity ? (
                  <Empty>No activity in this period.</Empty>
                ) : (
                  <div style={{ height: 240 }}>
                    <ChartTable caption="AI cost per month in US dollars" columns={["Month", "Cost (USD)"]} rows={months.map((m) => [m.label, `$${m.ai_cost_usd.toFixed(4)}`])} />
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={months} accessibilityLayer>
                        <CartesianGrid vertical={false} stroke="var(--border-subtle)" />
                        <XAxis dataKey="label" tick={AXIS_TICK} axisLine={false} tickLine={false} />
                        <YAxis tickFormatter={(v: number) => `$${v.toFixed(v >= 1 ? 2 : 4)}`} tick={AXIS_TICK} axisLine={false} tickLine={false} width={64} />
                        <Tooltip contentStyle={TOOLTIP_STYLE} labelStyle={{ color: "var(--text-secondary)" }} formatter={(v: number) => [`$${v.toFixed(4)}`, "AI cost"]} />
                        <Bar dataKey="ai_cost_usd" name="AI cost (USD)" fill="var(--series-1)" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </ChartPanel>

              {breakdown.by_team.length > 1 && (
                <ChartPanel title="By team" info="For each team: questions the AI solved, and tickets raised for staff.">
                  <div style={{ height: 240 }}>
                    <ChartTable
                      caption="Questions solved by AI and tickets raised, by team"
                      columns={["Team", "Solved by AI", "Tickets", "Overdue"]}
                      rows={breakdown.by_team.map((t) => [t.team, t.solved_by_ai, t.tickets, t.overdue])}
                    />
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={breakdown.by_team} accessibilityLayer>
                        <CartesianGrid vertical={false} stroke="var(--border-subtle)" />
                        <XAxis dataKey="team" tick={AXIS_TICK} axisLine={false} tickLine={false} />
                        <YAxis allowDecimals={false} tick={AXIS_TICK} axisLine={false} tickLine={false} width={40} />
                        <Tooltip contentStyle={TOOLTIP_STYLE} labelStyle={{ color: "var(--text-secondary)" }} />
                        <Legend wrapperStyle={LEGEND_STYLE} />
                        <Bar dataKey="solved_by_ai" name="Solved by AI" fill="var(--series-1)" radius={[4, 4, 0, 0]} />
                        <Bar dataKey="tickets" name="Tickets" fill="var(--series-2)" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </ChartPanel>
              )}

              <ChartPanel title="Tickets by status" info="Tickets raised in this period, by where they are now.">
                <CountBars caption="Tickets by status" label="Status" rows={breakdown.by_status.map((s) => ({ name: STATUS_LABEL[s.status] ?? s.status, count: s.count }))} />
              </ChartPanel>

              <ChartPanel title="Tickets by priority" info="Tickets raised in this period, by how urgent they were.">
                <CountBars caption="Tickets by priority" label="Priority" rows={breakdown.by_priority.map((p) => ({ name: PRIORITY_LABEL[p.priority] ?? p.priority, count: p.count }))} />
              </ChartPanel>

              <ChartPanel title="Tickets by category" info="Tickets raised in this period, by category (IT, HR or General).">
                <CountBars caption="Tickets by category" label="Category" rows={breakdown.by_category.map((c) => ({ name: c.category, count: c.count }))} />
              </ChartPanel>
            </div>

            <Panel style={{ padding: "var(--space-5)", overflowX: "auto" }}>
              <h2 style={H2_STYLE}>
                Month by month
                <InfoTooltip text="The same figures as the charts, for each month in the period." />
              </h2>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.8125rem" }}>
                <caption className="sr-only">Report figures for {teamName}, month by month</caption>
                <thead>
                  <tr>
                    {["Month", "Questions", "Solved by AI", "Needed a person", "AI-solved rate", "Tickets raised", "Tickets resolved", "Average rating", "AI cost", ...(showLeave ? ["Leave requests"] : [])].map((h, i) => (
                      <th key={h} scope="col" style={{ textAlign: i === 0 ? "left" : "right", padding: "var(--space-2) var(--space-3)", borderBottom: "2px solid var(--border-subtle)", color: "var(--text-secondary)", whiteSpace: "nowrap" }}>
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {months.map((m) => {
                    const cells = [
                      m.conversations, m.solved_by_ai, m.escalated_to_staff, pct(m.ai_solved_rate), m.tickets_created,
                      m.tickets_resolved, m.avg_rating === null ? "—" : m.avg_rating.toFixed(2), `$${m.ai_cost_usd.toFixed(4)}`,
                      ...(showLeave ? [m.leave_requests ?? 0] : []),
                    ];
                    return (
                      <tr key={m.month}>
                        <th scope="row" style={{ textAlign: "left", padding: "var(--space-2) var(--space-3)", borderBottom: "1px solid var(--border-subtle)", fontWeight: 600, whiteSpace: "nowrap" }}>
                          {m.label}
                        </th>
                        {cells.map((c, i) => (
                          <td key={i} style={{ textAlign: "right", padding: "var(--space-2) var(--space-3)", borderBottom: "1px solid var(--border-subtle)", fontVariantNumeric: "tabular-nums" }}>
                            {c}
                          </td>
                        ))}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </Panel>
          </>
        )}
      </div>
    </PageTransition>
  );
}
