/** HR Insights page (hr/admin). Company-wide headcount/leave posture (GET /api/hr/overview)
 * plus the real pending leave requests HR has to act on, decided via
 * PATCH /api/hr/leave-requests/{id}/decide. */
import { motion } from "framer-motion";
import { useEffect, useState } from "react";
import { Bar, BarChart, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { apiGet, apiPatch, apiPost } from "../../api/client";
import type { HrOverview, LeaveRequest } from "../../api/types";
import Badge from "../../components/ui/Badge";
import ChartTable from "../../components/ui/ChartTable";
import Button from "../../components/ui/Button";
import ConfirmModal from "../../components/ui/ConfirmModal";
import InfoBanner from "../../components/ui/InfoBanner";
import InfoTooltip from "../../components/ui/InfoTooltip";
import Panel from "../../components/ui/Panel";
import StatCard from "../../components/ui/StatCard";
import UndoToast from "../../components/ui/UndoToast";
import DashboardHeader from "../../components/dashboard/DashboardHeader";
import { fadeUp, staggerContainer } from "../../design/motion";
import PageTransition from "../../design/pageTransition";
import hover from "../../design/hoverEffects.module.css";

function statusTone(status: string): "success" | "warning" | "danger" {
  if (status === "approved") return "success";
  if (status === "rejected") return "danger";
  return "warning";
}

export default function HrInsights() {
  const [overview, setOverview] = useState<HrOverview | null>(null);
  const [pending, setPending] = useState<LeaveRequest[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [decidingId, setDecidingId] = useState<string | null>(null);
  const [pendingDecision, setPendingDecision] = useState<{ request: LeaveRequest; decision: "approved" | "rejected" } | null>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [undoToast, setUndoToast] = useState<{ requestId: string; message: string } | null>(null);

  function load() {
    Promise.all([
      apiGet<HrOverview>("/hr/overview"),
      apiGet<LeaveRequest[]>("/hr/leave-requests?status=pending"),
    ])
      .then(([o, p]) => {
        setOverview(o);
        setPending(p);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load HR insights"));
  }

  useEffect(load, []);

  async function confirmDecision() {
    if (!pendingDecision) return;
    const { request, decision } = pendingDecision;
    if (decision === "rejected" && !rejectReason.trim()) return;
    setDecidingId(request.id);
    try {
      await apiPatch(`/hr/leave-requests/${request.id}/decide`, {
        decision, comment: decision === "rejected" ? rejectReason.trim() : undefined,
      });
      setPendingDecision(null);
      setRejectReason("");
      load();
      setUndoToast({
        requestId: request.id,
        message: decision === "approved" ? "Leave approved. Undo?" : "Leave request rejected. Undo?",
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to record decision");
    } finally {
      setDecidingId(null);
    }
  }

  async function undoDecision() {
    if (!undoToast) return;
    const { requestId } = undoToast;
    setUndoToast(null);
    try {
      await apiPost(`/hr/leave-requests/${requestId}/undo`, {});
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to undo — the decision may already be final");
    }
  }

  if (error) return <Panel style={{ padding: "var(--space-5)", color: "var(--danger)" }}>{error}</Panel>;
  if (!overview || !pending) return <Panel style={{ padding: "var(--space-5)" }}>Loading...</Panel>;

  return (
    <PageTransition routeKey="hr-insights">
    <div>
      <DashboardHeader title="HR Dashboard" subtitle="Headcount, leave, and the leave requests waiting for your decision." />
      <InfoBanner id="hr-insights">
        Your daily view: how many people work here, how much leave has been used, and the leave requests that need you to approve or reject them.
      </InfoBanner>

      <OnLeaveToday today={overview.today} people={overview.on_leave_today} />

      <motion.div
        initial="hidden"
        animate="visible"
        variants={staggerContainer()}
        style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: "var(--space-4)", marginBottom: "var(--space-5)" }}
      >
        <StatCard
          label="Headcount"
          value={overview.headcount_by_department.reduce((sum, d) => sum + d.count, 0)}
          infoText="The total number of active employees across every department."
        />
        <StatCard
          label="Pending leave"
          value={overview.leave_requests_by_status.pending}
          infoText="Leave requests still waiting on a decision."
        />
        <StatCard
          label="Approved leave"
          value={overview.leave_requests_by_status.approved}
          infoText="Leave requests that have been approved."
        />
        <StatCard
          label="Rejected leave"
          value={overview.leave_requests_by_status.rejected}
          infoText="Leave requests that were turned down."
        />
      </motion.div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(320px, 100%), 1fr))", gap: "var(--space-5)", marginBottom: "var(--space-5)" }}>
        <Panel style={{ padding: "var(--space-5)" }}>
          <h2 style={{ fontSize: "0.875rem", color: "var(--text-secondary)", marginBottom: "var(--space-4)", display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
            Headcount by department
            <InfoTooltip text="How many active employees are in each department." />
          </h2>
          <div style={{ display: "grid", gap: "var(--space-2)" }}>
            {overview.headcount_by_department.map((d) => (
              <div key={d.department} style={{ display: "flex", justifyContent: "space-between", fontSize: "0.8125rem" }}>
                <span>{d.department}</span>
                <span style={{ color: "var(--text-muted)" }}>{d.count}</span>
              </div>
            ))}
          </div>
        </Panel>

        <Panel style={{ padding: "var(--space-5)" }}>
          <h2 style={{ fontSize: "0.875rem", color: "var(--text-secondary)", marginBottom: "var(--space-4)", display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
            How much leave has been used
            <InfoTooltip text="What share of each leave type's total allowance has already been used, company-wide." />
          </h2>
          {overview.leave_balances_by_type.length === 0 ? (
            <p style={{ fontSize: "0.8125rem", color: "var(--text-muted)" }}>No leave balance data yet.</p>
          ) : (
            <div style={{ height: 220 }}>
              <ChartTable
                caption="Share of each leave type's allowance already used"
                columns={["Leave type", "% used"]}
                rows={overview.leave_balances_by_type.map((b) => [b.leave_type, `${Math.round(b.utilization * 100)}%`])}
              />
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  accessibilityLayer
                  data={overview.leave_balances_by_type.map((b) => ({
                    leave_type: b.leave_type.charAt(0).toUpperCase() + b.leave_type.slice(1),
                    utilization_pct: Math.round(b.utilization * 100),
                  }))}
                  layout="vertical"
                  margin={{ left: 8 }}
                >
                  <XAxis
                    type="number"
                    domain={[0, 100]}
                    tick={{ fill: "var(--text-secondary)", fontSize: "0.8125rem" }}
                    axisLine={false}
                    tickLine={false}
                    label={{ value: "% of balance used", position: "insideBottom", offset: -4, fill: "var(--text-secondary)", fontSize: "0.8125rem" }}
                  />
                  <YAxis type="category" dataKey="leave_type" tick={{ fill: "var(--text-secondary)", fontSize: "0.8125rem" }} axisLine={false} tickLine={false} width={90} />
                  <Tooltip
                    contentStyle={{ background: "var(--bg-elevated)", color: "var(--text-primary)", border: "1px solid var(--border-subtle)", borderRadius: 8, fontSize: "0.8125rem" }}
                    labelStyle={{ color: "var(--text-secondary)" }}
                    formatter={(v: number) => [`${v}%`, "Utilization"]}
                  />
                  <Legend wrapperStyle={{ fontSize: "0.8125rem", color: "var(--text-secondary)" }} />
                  <Bar dataKey="utilization_pct" name="Utilization" fill="var(--accent-primary)" radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Panel>
      </div>

      <Panel style={{ padding: "var(--space-5)", marginBottom: "var(--space-5)" }}>
        <h2 style={{ fontSize: "0.875rem", color: "var(--text-secondary)", marginBottom: "var(--space-4)", display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
          Upcoming approved leave
          <InfoTooltip text="People who are approved to be out soon, so you can plan around it." />
        </h2>
        {overview.upcoming_approved_leave.length === 0 ? (
          <p style={{ fontSize: "0.8125rem", color: "var(--text-muted)" }}>Nothing scheduled.</p>
        ) : (
          <div style={{ display: "grid", gap: "var(--space-2)" }}>
            {overview.upcoming_approved_leave.map((l) => (
              <div key={l.id} style={{ display: "flex", justifyContent: "space-between", fontSize: "0.8125rem" }}>
                <span>{l.user_name} — {l.leave_type} ({l.days}d)</span>
                <span style={{ color: "var(--text-muted)" }}>{l.start_date} → {l.end_date}</span>
              </div>
            ))}
          </div>
        )}
      </Panel>

      <h2 style={{ fontSize: "1rem", marginBottom: "var(--space-4)" }}>Pending leave requests</h2>
      {pending.length === 0 ? (
        <Panel style={{ padding: "var(--space-5)" }}>
          <p style={{ fontSize: "0.8125rem" }}>No pending leave requests.</p>
        </Panel>
      ) : (
        <motion.div initial="hidden" animate="visible" variants={staggerContainer()} style={{ display: "grid", gap: "var(--space-3)" }}>
          {pending.map((r) => (
            <motion.div key={r.id} variants={fadeUp}>
            <Panel className={hover.liftOnHover} style={{ padding: "var(--space-4) var(--space-5)" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "var(--space-4)", flexWrap: "wrap" }}>
                <div style={{ flex: "1 1 220px", minWidth: 0 }}>
                  <div style={{ fontSize: "0.8125rem", marginBottom: 4 }}>
                    <strong>{r.user_name}</strong> ({r.department}) — <Badge label={r.leave_type} tone="info" />
                  </div>
                  <div style={{ fontSize: "0.8125rem", color: "var(--text-muted)" }}>
                    {r.start_date} → {r.end_date} ({r.days}d){r.reason ? ` · ${r.reason}` : ""}
                  </div>
                </div>
                <div style={{ display: "flex", gap: "var(--space-2)", flexShrink: 0 }}>
                  <Button variant="danger" disabled={decidingId === r.id} onClick={() => setPendingDecision({ request: r, decision: "rejected" })}>Reject</Button>
                  <Button variant="primary" disabled={decidingId === r.id} onClick={() => setPendingDecision({ request: r, decision: "approved" })}>Approve</Button>
                </div>
              </div>
            </Panel>
            </motion.div>
          ))}
        </motion.div>
      )}

      {pendingDecision && (
        <ConfirmModal
          title={pendingDecision.decision === "approved" ? "Approve this leave request?" : "Reject this leave request?"}
          description={
            <>
              <strong>{pendingDecision.request.user_name}</strong> ({pendingDecision.request.department}) requested{" "}
              <strong>{pendingDecision.request.leave_type}</strong> leave from{" "}
              <strong>{pendingDecision.request.start_date}</strong> to <strong>{pendingDecision.request.end_date}</strong>{" "}
              ({pendingDecision.request.days} day{pendingDecision.request.days === 1 ? "" : "s"})
              {pendingDecision.request.reason ? <> — "{pendingDecision.request.reason}"</> : null}.
              {pendingDecision.decision === "approved" ? (
                <p style={{ marginTop: "var(--space-3)" }}>
                  Approving immediately deducts {pendingDecision.request.days} day(s) from their{" "}
                  {pendingDecision.request.leave_type} balance. You'll have a 5-second window to undo right
                  after confirming.
                </p>
              ) : (
                <p style={{ marginTop: "var(--space-3)" }}>
                  Rejecting leaves their leave balance unchanged. You'll have a 5-second window to undo right
                  after confirming.
                </p>
              )}
            </>
          }
          extraContent={
            pendingDecision.decision === "rejected" ? (
              <div>
                <label htmlFor="reject-reason" style={{ fontSize: "0.875rem", fontWeight: 600, color: "var(--text-primary)", display: "block", marginBottom: "var(--space-2)" }}>
                  Reason for rejecting (required)
                </label>
                <textarea
                  id="reject-reason"
                  required
                  value={rejectReason}
                  onChange={(e) => setRejectReason(e.target.value)}
                  placeholder="e.g. Conflicts with team coverage during this period"
                  rows={3}
                  style={{
                    width: "100%", resize: "vertical", fontFamily: "var(--font-body)", fontSize: "0.8125rem",
                    padding: "var(--space-3)", borderRadius: "var(--radius-md)",
                    background: "var(--bg-elevated)", border: "1px solid var(--border-subtle)",
                    color: "var(--text-primary)",
                  }}
                />
              </div>
            ) : undefined
          }
          confirmLabel={pendingDecision.decision === "approved" ? "Yes, approve" : "Yes, reject"}
          confirmVariant={pendingDecision.decision === "approved" ? "primary" : "danger"}
          busy={decidingId === pendingDecision.request.id}
          confirmDisabled={pendingDecision.decision === "rejected" && !rejectReason.trim()}
          onConfirm={confirmDecision}
          onCancel={() => {
            setPendingDecision(null);
            setRejectReason("");
          }}
        />
      )}

      {undoToast && (
        <UndoToast
          message={undoToast.message}
          onUndo={undoDecision}
          onExpire={() => setUndoToast(null)}
        />
      )}
    </div>
    </PageTransition>
  );
}


/** Daily reminder at the top of the HR Dashboard: who is away on approved leave today, and when
 * they're back. Dates are the server's (YYYY-MM-DD), shown as "Fri 21 Nov". */
function OnLeaveToday({ today, people }: { today: string; people: HrOverview["on_leave_today"] }) {
  const day = (iso: string) =>
    new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
  const nextDay = (iso: string) => {
    const d = new Date(`${iso}T00:00:00`);
    d.setDate(d.getDate() + 1);
    return d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
  };

  return (
    <Panel aria-labelledby="on-leave-today" style={{ padding: "var(--space-5)", marginBottom: "var(--space-5)" }}>
      <h2
        id="on-leave-today"
        style={{ fontSize: "1rem", marginBottom: "var(--space-3)", display: "flex", alignItems: "center", gap: "var(--space-2)" }}
      >
        On leave today · {day(today)}
        <Badge label={`${people.length} ${people.length === 1 ? "person" : "people"}`} tone={people.length ? "info" : "neutral"} />
      </h2>
      {people.length === 0 ? (
        <p style={{ fontSize: "0.875rem", color: "var(--text-muted)" }}>Everyone is in today. No approved leave covers today.</p>
      ) : (
        <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: "var(--space-2)" }}>
          {people.map((p) => (
            <li
              key={p.id}
              style={{
                display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "var(--space-2)",
                padding: "var(--space-2) var(--space-3)", borderRadius: "var(--radius-md)", border: "1px solid var(--border-subtle)",
                fontSize: "0.875rem",
              }}
            >
              <span>
                <strong>{p.user_name}</strong>
                <span style={{ color: "var(--text-muted)" }}> · {p.department} · {p.leave_type} leave</span>
              </span>
              <span style={{ color: "var(--text-secondary)" }}>
                {p.end_date === today ? "Today only · " : `Until ${day(p.end_date)} · `}
                back {nextDay(p.end_date)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}
