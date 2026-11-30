import { motion } from "framer-motion";
import { KeyRound, LifeBuoy, MessageCircle, PlaneTakeoff } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Area, AreaChart, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { apiGet } from "../../api/client";
import type { ConversationSummary, Kpis, Role, TicketSummary, TimeseriesPoint } from "../../api/types";
import { AdminHealth, AdminHelpRequests, HrOverview, ItSupportOverview, ManagerOverview } from "../../components/dashboard/RoleOverviews";
import Badge from "../../components/ui/Badge";
import ChartTable from "../../components/ui/ChartTable";
import InfoBanner from "../../components/ui/InfoBanner";
import InfoTooltip from "../../components/ui/InfoTooltip";
import Panel from "../../components/ui/Panel";
import StatCard from "../../components/ui/StatCard";
import DashboardHeader from "../../components/dashboard/DashboardHeader";
import RecentChats from "../../components/dashboard/RecentChats";
import { fadeUp, staggerContainer } from "../../design/motion";
import PageTransition from "../../design/pageTransition";
import hover from "../../design/hoverEffects.module.css";
import { useAuthStore } from "../../store/authStore";

type QuickAction = { label: string; icon: LucideIcon; to: string };

const ask = (query: string) => `/app/assistant?q=${encodeURIComponent(query)}`;

/** One line of a chat's last message for the Recent activity preview (markdown marks removed). */
function previewText(text: string | null): string {
  if (!text) return "";
  return text.replace(/[*_`#>]+/g, "").replace(/\[([^\]]+)\]\([^)]*\)/g, "$1").replace(/\s+/g, " ").trim();
}

// Each role has its own Overview: employees get a self-service home; managers, IT support, HR and admins
// get a layout built around their own work (components/dashboard/RoleOverviews.tsx).
const ROLE_OVERVIEW: Record<Role, { title: (firstName: string) => string; subtitle: string }> = {
  employee: { title: (n) => `Welcome back, ${n}`, subtitle: "A quick look at your own recent activity." },
  manager: { title: () => "Team overview", subtitle: "Requests waiting for your decision, and who in your team is away." },
  it_support: { title: () => "IT support", subtitle: "IT problems the AI couldn't solve. Start with the one at the top." },
  hr: { title: () => "HR overview", subtitle: "What's waiting for HR today. Pick a tile to see its list." },
  admin: { title: () => "System health", subtitle: "How the AI agents are running, what changed recently, and company-wide results." },
};

const EMPLOYEE_BANNER = "This page shows your own recent tickets and conversations with the AI assistant.";
const EMPLOYEE_ACTIONS: QuickAction[] = [
  { label: "Ask a question", icon: MessageCircle, to: "/app/assistant" },
  { label: "Apply for leave", icon: PlaneTakeoff, to: ask("I'd like to apply for leave") },
  { label: "Forgot a password", icon: KeyRound, to: ask("I forgot my password") },
  { label: "Request access", icon: LifeBuoy, to: ask("I need access to a system") },
];

// "User asked: "X". The assistant's best attempt: ..." -> just X, for a clean card title instead
// of the raw multi-paragraph ticket summary.
function ticketTitle(summary: string): string {
  const match = summary.match(/"([^"]+)"/);
  const text = match ? match[1] : summary;
  return text.length > 72 ? `${text.slice(0, 72)}…` : text;
}

/** Status in plain words for the employee: "waiting on you" when IT/HR asked them something;
 * a question to an admin is staff-only, so it just reads "in progress". */
function employeeStatus(t: TicketSummary): string {
  if (t.status === "waiting") return t.waiting_on === "employee" ? "waiting on you" : "in progress";
  return t.status.replace(/_/g, " ");
}

function statusTone(status: string): "success" | "warning" | "info" | "danger" {
  if (status === "resolved" || status === "closed") return "success";
  if (status === "waiting") return "warning";
  if (status === "urgent") return "danger";
  return "info";
}

function timeAgo(iso: string): string {
  const ms = Date.now() - new Date(iso).getTime();
  const mins = Math.round(ms / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.round(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.round(hours / 24)}d ago`;
}

export default function Overview() {
  const user = useAuthStore((s) => s.user);
  if (!user) return null;
  const view = ROLE_OVERVIEW[user.role] ?? ROLE_OVERVIEW.employee;

  return (
    <PageTransition routeKey="overview">
      <div>
        <DashboardHeader title={view.title(user.name.split(" ")[0])} subtitle={view.subtitle} hero={user.role === "employee"} />
        {user.role === "employee" ? (
          <EmployeeHome />
        ) : user.role === "admin" ? (
          <div style={{ display: "grid", gap: "var(--space-5)" }}>
            <AdminHelpRequests />
            <AdminHealth />
            <StaffOverview />
            <RecentChats />
          </div>
        ) : user.role === "manager" ? (
          <div style={{ display: "grid", gap: "var(--space-5)" }}>
            <ManagerOverview />
            <RecentChats />
          </div>
        ) : user.role === "hr" ? (
          <div style={{ display: "grid", gap: "var(--space-5)" }}>
            <HrOverview />
            <RecentChats />
          </div>
        ) : (
          <div style={{ display: "grid", gap: "var(--space-5)" }}>
            <ItSupportOverview />
            <RecentChats />
          </div>
        )}
      </div>
    </PageTransition>
  );
}

/** The employee's home: welcome banner text, self-service shortcuts and their own activity. */
function EmployeeHome() {
  const navigate = useNavigate();
  return (
    <>
        <InfoBanner id="overview">{EMPLOYEE_BANNER}</InfoBanner>

        <motion.div
          initial="hidden"
          animate="visible"
          variants={staggerContainer()}
          style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))", gap: "var(--space-3)", marginBottom: "var(--space-5)" }}
        >
          {EMPLOYEE_ACTIONS.map((action) => {
            const Icon = action.icon;
            return (
              <motion.button
                key={action.label}
                variants={fadeUp}
                className={hover.liftOnHover}
                onClick={() => navigate(action.to)}
                style={{
                  display: "flex", alignItems: "center", gap: "var(--space-3)",
                  padding: "var(--space-4)", borderRadius: "var(--radius-lg)", border: "1px solid var(--border-subtle)",
                  background: "var(--bg-panel)", backdropFilter: "blur(16px)", cursor: "pointer", textAlign: "left",
                  fontFamily: "var(--font-body)",
                }}
              >
                <span
                  style={{
                    display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0,
                    width: 38, height: 38, borderRadius: "var(--radius-md)",
                    background: "var(--brand-tint)", color: "var(--accent-primary)",
                  }}
                >
                  <Icon size={18} />
                </span>
                <span style={{ fontSize: "0.8438rem", fontWeight: 600, color: "var(--text-primary)" }}>{action.label}</span>
              </motion.button>
            );
          })}
        </motion.div>

        <EmployeeOverview />
    </>
  );
}

function StaffOverview() {
  const [kpis, setKpis] = useState<Kpis | null>(null);
  const [series, setSeries] = useState<TimeseriesPoint[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([apiGet<Kpis>("/analytics/kpis"), apiGet<TimeseriesPoint[]>("/analytics/timeseries?days=30")])
      .then(([k, s]) => {
        setKpis(k);
        setSeries(s);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load analytics"));
  }, []);

  if (error) {
    return (
      <Panel style={{ padding: "var(--space-5)", color: "var(--danger)" }}>{error}</Panel>
    );
  }
  if (!kpis) {
    return <Panel style={{ padding: "var(--space-5)" }}>Loading...</Panel>;
  }

  return (
    <div style={{ display: "grid", gap: "var(--space-5)" }}>
      <motion.div
        initial="hidden"
        animate="visible"
        variants={staggerContainer()}
        style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: "var(--space-4)" }}
      >
        <StatCard
          label="Questions asked"
          value={kpis.total_runs}
          sparklineData={series.length >= 2 ? series.map((p) => p.total_runs) : undefined}
          infoText="How many times someone asked the AI assistant something, in the last 30 days."
        />
        <StatCard
          label="Solved by the Assistant"
          value={Math.round(kpis.resolved_rate * 100)}
          unit="%"
          infoText="The share of conversations the AI fully answered, without needing a ticket or a human."
        />
        <StatCard
          label="Needed a ticket"
          value={Math.round(kpis.escalation_rate * 100)}
          unit="%"
          infoText="The share of conversations that needed a support ticket because the AI couldn't fully resolve them."
        />
        <StatCard
          label="Average rating"
          value={kpis.avg_rating}
          unit="/5"
          infoText="The average 1-5 star rating people gave the AI's answers."
        />
        <StatCard
          label="Open tickets"
          value={kpis.open_tickets}
          infoText="Support tickets that are still waiting on a human, company-wide."
        />
        <StatCard
          label="Pending approvals"
          value={kpis.pending_approvals}
          infoText="Access requests waiting on a decision, from a manager or an admin."
        />
      </motion.div>

      <Panel style={{ padding: "var(--space-5)" }}>
        <h2 style={{ fontSize: "0.9375rem", marginBottom: "var(--space-4)", color: "var(--text-secondary)", display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
          Questions asked over the last 30 days
          <InfoTooltip text="Each day's total number of AI conversations, company-wide." />
        </h2>
        {series.length === 0 ? (
          <p style={{ fontSize: "0.8125rem" }}>No run activity yet.</p>
        ) : (
          <div style={{ height: 220 }}>
            {/* Chart colours use the theme variables (tokens.css) so they follow light/dark; gradient stops set them through `style`, which SVG resolves reliably. */}
            <ChartTable caption="Questions asked per day, last 30 days" columns={["Day", "Questions asked"]} rows={series.map((p) => [p.day, p.total_runs])} />
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={series} accessibilityLayer>
                <defs>
                  <linearGradient id="runsGradient" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" style={{ stopColor: "var(--accent-secondary)" }} stopOpacity={0.5} />
                    <stop offset="100%" style={{ stopColor: "var(--accent-secondary)" }} stopOpacity={0} />
                  </linearGradient>
                </defs>
                <XAxis
                  dataKey="day"
                  tickFormatter={(d: string) => d.slice(5)}
                  tick={{ fill: "var(--text-secondary)", fontSize: "0.8125rem" }}
                  axisLine={false}
                  tickLine={false}
                />
                <YAxis
                  tick={{ fill: "var(--text-secondary)", fontSize: "0.8125rem" }}
                  axisLine={false}
                  tickLine={false}
                  width={52}
                  allowDecimals={false}
                  label={{ value: "Questions", angle: -90, position: "insideLeft", fill: "var(--text-secondary)", fontSize: "0.8125rem" }}
                />
                <Tooltip
                  contentStyle={{ background: "var(--bg-elevated)", color: "var(--text-primary)", border: "1px solid var(--border-subtle)", borderRadius: 8, fontSize: "0.8125rem" }}
                  labelStyle={{ color: "var(--text-secondary)" }}
                />
                <Legend wrapperStyle={{ fontSize: "0.8125rem", color: "var(--text-secondary)" }} />
                <Area type="monotone" dataKey="total_runs" name="Questions asked" stroke="var(--accent-primary)" fill="url(#runsGradient)" strokeWidth={2} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        )}
      </Panel>
    </div>
  );
}

function EmployeeOverview() {
  const [tickets, setTickets] = useState<TicketSummary[] | null>(null);
  const [conversations, setConversations] = useState<ConversationSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([apiGet<TicketSummary[]>("/tickets"), apiGet<ConversationSummary[]>("/conversations")])
      .then(([t, c]) => {
        setTickets(t);
        setConversations(c);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load your activity"));
  }, []);

  if (error) {
    return (
      <Panel style={{ padding: "var(--space-5)", color: "var(--danger)" }}>{error}</Panel>
    );
  }
  if (!tickets || !conversations) {
    return <Panel style={{ padding: "var(--space-5)" }}>Loading...</Panel>;
  }

  const openTickets = tickets.filter((t) => t.status !== "resolved" && t.status !== "closed");

  // Every row opens what it describes. A chat that ended in a ticket is shown once, as the ticket;
  // chats are named after their first question, with the last message as a preview.
  const timeline = [
    ...tickets.slice(0, 6).map((t) => ({
      id: `t-${t.id}`, kind: "ticket" as const, at: t.created_at,
      text: `Ticket opened: ${ticketTitle(t.summary)}`, preview: "", to: `/app/tickets?ticket=${t.id}`,
    })),
    ...conversations.filter((c) => !c.has_ticket && c.message_count > 0).slice(0, 6).map((c) => ({
      id: `c-${c.id}`, kind: "conversation" as const, at: c.last_activity_at,
      // The AI's last answer says most about the chat; older chats (from before answers were
      // saved) fall back to the person's last message when it isn't just the title again.
      text: c.title, preview: previewText(c.last_reply ?? (c.last_message !== c.title ? c.last_message : null)),
      to: `/app/assistant?c=${c.id}`,
    })),
  ]
    .sort((a, b) => new Date(b.at).getTime() - new Date(a.at).getTime())
    .slice(0, 6);

  return (
    <div style={{ display: "grid", gap: "var(--space-5)" }}>
      <motion.div
        initial="hidden"
        animate="visible"
        variants={staggerContainer()}
        style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: "var(--space-4)" }}
      >
        <StatCard label="Open tickets" value={openTickets.length} />
        <StatCard label="Recent chats" value={conversations.length} />
      </motion.div>

      <Panel style={{ padding: "var(--space-5)" }}>
        <h2 style={{ fontSize: "0.9375rem", marginBottom: "var(--space-4)", color: "var(--text-secondary)" }}>Your open tickets</h2>
        {openTickets.length === 0 ? (
          <p style={{ fontSize: "0.8125rem" }}>Nothing open right now — ask the Assistant if something comes up.</p>
        ) : (
          <motion.div
            initial="hidden"
            animate="visible"
            variants={staggerContainer()}
            style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: "var(--space-3)" }}
          >
            {openTickets.slice(0, 6).map((t) => (
              <motion.div
                key={t.id}
                variants={fadeUp}
                className={hover.liftOnHover}
                style={{
                  display: "flex", flexDirection: "column", gap: "var(--space-2)",
                  padding: "var(--space-4)", borderRadius: "var(--radius-md)",
                  background: "var(--bg-elevated)", border: "1px solid var(--border-subtle)",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "var(--space-2)" }}>
                  <span style={{ fontSize: "0.8125rem", color: "var(--text-muted)", fontFamily: "var(--font-mono)" }}>{t.number}</span>
                  <Badge label={employeeStatus(t)} tone={statusTone(t.status)} />
                </div>
                <span style={{ fontSize: "0.8438rem", lineHeight: 1.4 }}>{ticketTitle(t.summary)}</span>
              </motion.div>
            ))}
          </motion.div>
        )}
      </Panel>

      <Panel style={{ padding: "var(--space-5)" }}>
        <h2 style={{ fontSize: "0.9375rem", marginBottom: "var(--space-1)", color: "var(--text-secondary)" }}>Recent activity</h2>
        <p style={{ fontSize: "0.8125rem", color: "var(--text-muted)", marginBottom: "var(--space-4)" }}>
          Select a chat to open it again. Your 10 most recent chats are kept.
        </p>
        {timeline.length === 0 ? (
          <p style={{ fontSize: "0.8125rem" }}>Nothing yet — ask the Assistant something to get started.</p>
        ) : (
          <motion.ul initial="hidden" animate="visible" variants={staggerContainer()} style={{ display: "grid", gap: "var(--space-1)", listStyle: "none", margin: 0, padding: 0 }}>
            {timeline.map((item) => (
              <motion.li key={item.id} variants={fadeUp}>
                <Link to={item.to} className={hover.rowLink}>
                  <span
                    style={{
                      display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0,
                      width: 28, height: 28, borderRadius: "50%",
                      background: "var(--brand-tint)",
                      color: "var(--accent-primary)",
                    }}
                  >
                    {item.kind === "ticket" ? <LifeBuoy size={13} /> : <MessageCircle size={13} />}
                  </span>
                  <span style={{ flex: 1, minWidth: 0, display: "grid", gap: 2 }}>
                    <span className={hover.rowTitle} style={{ fontSize: "0.8125rem", color: "var(--text-primary)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{item.text}</span>
                    {item.preview && (
                      <span style={{ fontSize: "0.75rem", color: "var(--text-muted)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{item.preview}</span>
                    )}
                  </span>
                  <span style={{ fontSize: "0.8125rem", color: "var(--text-muted)", flexShrink: 0 }}>{timeAgo(item.at)}</span>
                </Link>
              </motion.li>
            ))}
          </motion.ul>
        )}
      </Panel>
    </div>
  );
}
