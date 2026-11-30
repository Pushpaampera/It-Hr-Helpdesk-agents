/** Approvals page (admins and managers). A manager sees and decides only the requests from the
 * people who report to them (the backend lists only what is addressed to them); admins see every
 * request and can step in on any. Decides the real `access_request` approvals employees raise
 * through the AI Assistant (Phase 9's the Task Action Agent agent) — this gives that pause/
 * resume flow a real UI instead of the direct-API calls Phase 9 verified it with. Deciding
 * resumes the paused agent run server-side (app/agents/graph.py::resume_after_approval). */
import { motion } from "framer-motion";
import { useEffect, useState } from "react";

import { apiGet, apiPost } from "../../api/client";
import type { Approval } from "../../api/types";
import Badge from "../../components/ui/Badge";
import Button from "../../components/ui/Button";
import ConfirmModal from "../../components/ui/ConfirmModal";
import InfoBanner from "../../components/ui/InfoBanner";
import DashboardHeader from "../../components/dashboard/DashboardHeader";
import Panel from "../../components/ui/Panel";
import UndoToast from "../../components/ui/UndoToast";
import { fadeUp, staggerContainer } from "../../design/motion";
import PageTransition from "../../design/pageTransition";
import hover from "../../design/hoverEffects.module.css";
import { useAuthStore } from "../../store/authStore";

function statusTone(status: string): "success" | "warning" | "danger" {
  if (status === "approved") return "success";
  if (status === "rejected") return "danger";
  return "warning";
}

export default function Approvals() {
  const isManager = useAuthStore((s) => s.user?.role === "manager");
  const [approvals, setApprovals] = useState<Approval[] | null>(null);
  const [statusFilter, setStatusFilter] = useState("pending");
  // "Waiting for me": only the requests addressed to me. "All requests" (admins only): everyone's,
  // including those waiting on a manager.
  const [scope, setScope] = useState<"mine" | "all">("mine");
  const [error, setError] = useState<string | null>(null);
  const [decidingId, setDecidingId] = useState<string | null>(null);
  const [pendingDecision, setPendingDecision] = useState<{ approval: Approval; decision: "approved" | "rejected" } | null>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [undoToast, setUndoToast] = useState<{ approvalId: string; message: string } | null>(null);

  function load() {
    apiGet<Approval[]>(`/approvals?status=${statusFilter}${scope === "mine" ? "&scope=mine" : ""}`)
      .then(setApprovals)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load approvals"));
  }

  useEffect(load, [statusFilter, scope]);

  async function confirmDecision() {
    if (!pendingDecision) return;
    const { approval, decision } = pendingDecision;
    if (decision === "rejected" && !rejectReason.trim()) return;
    setDecidingId(approval.id);
    try {
      await apiPost(`/approvals/${approval.id}/decide`, {
        decision, comment: decision === "rejected" ? rejectReason.trim() : undefined,
      });
      setPendingDecision(null);
      setRejectReason("");
      load();
      setUndoToast({
        approvalId: approval.id,
        message: decision === "approved" ? "Access approved. Undo?" : "Request rejected. Undo?",
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to record decision");
    } finally {
      setDecidingId(null);
    }
  }

  async function undoDecision() {
    if (!undoToast) return;
    const { approvalId } = undoToast;
    setUndoToast(null);
    try {
      await apiPost(`/approvals/${approvalId}/undo`, {});
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to undo — the decision may already be final");
    }
  }

  if (error) return <Panel style={{ padding: "var(--space-5)", color: "var(--danger)" }}>{error}</Panel>;

  return (
    <PageTransition routeKey="approvals">
    <div>
      <DashboardHeader
        title="Approvals"
        subtitle={isManager ? "Access requests from your team, waiting for your decision." : "Access requests the AI Assistant escalated for your sign-off."}
      />
      <InfoBanner id={isManager ? "approvals-manager" : "approvals"}>
        {isManager
          ? "When someone in your team asks the AI Assistant for access to a system, the request comes to you. Approving or rejecting tells them right away; a rejection needs a short reason."
          : "Access requests the AI's Assistant paused mid-conversation, waiting on your decision. Approving or rejecting resumes that employee's conversation automatically. Requests from a manager's team go to that manager; you can still decide any of them."}
      </InfoBanner>

      {!isManager && <div role="group" aria-label="Whose requests" style={{ display: "flex", gap: "var(--space-2)", marginBottom: "var(--space-3)", flexWrap: "wrap" }}>
        {([["mine", "Waiting for me"], ["all", "All requests"]] as const).map(([key, label]) => (
          <button
            key={key}
            onClick={() => setScope(key)}
            aria-pressed={scope === key}
            style={{
              fontSize: "0.875rem", fontWeight: 600, padding: "0 var(--space-4)", minHeight: 44, borderRadius: "var(--radius-full)",
              border: `2px solid ${scope === key ? "var(--accent-primary)" : "var(--border-strong)"}`,
              background: scope === key ? "var(--accent-primary)" : "var(--bg-elevated)",
              color: scope === key ? "var(--text-on-accent)" : "var(--text-primary)", cursor: "pointer",
            }}
          >
            {label}
          </button>
        ))}
      </div>}
      <div role="group" aria-label="Status" style={{ display: "flex", gap: "var(--space-2)", marginBottom: "var(--space-4)", flexWrap: "wrap" }}>
        {["pending", "approved", "rejected"].map((s) => (
          <button
            key={s}
            onClick={() => setStatusFilter(s)}
            aria-pressed={statusFilter === s}
            style={{
              fontSize: "0.875rem", fontWeight: 600, padding: "0 var(--space-4)", minHeight: 44, borderRadius: "var(--radius-full)", textTransform: "capitalize",
              border: `2px solid ${statusFilter === s ? "var(--accent-primary)" : "var(--border-strong)"}`,
              background: statusFilter === s ? "var(--accent-primary)" : "var(--bg-elevated)",
              color: statusFilter === s ? "var(--text-on-accent)" : "var(--text-primary)", cursor: "pointer",
            }}
          >
            {s}
          </button>
        ))}
      </div>

      {!approvals ? (
        <Panel style={{ padding: "var(--space-5)" }}>Loading...</Panel>
      ) : approvals.length === 0 ? (
        <Panel style={{ padding: "var(--space-5)" }}>
          <p style={{ fontSize: "0.8125rem" }}>{isManager ? `No ${statusFilter} requests from your team.` : scope === "mine" ? `No ${statusFilter} requests addressed to you.` : `No ${statusFilter} approvals.`}</p>
        </Panel>
      ) : (
        <motion.div initial="hidden" animate="visible" variants={staggerContainer()} style={{ display: "grid", gap: "var(--space-4)" }}>
          {approvals.map((a) => (
            <motion.div key={a.id} variants={fadeUp}>
            <Panel className={hover.liftOnHover} style={{ padding: "var(--space-5)" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "var(--space-4)", flexWrap: "wrap" }}>
                <div style={{ flex: "1 1 220px", minWidth: 0 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: "var(--space-3)", marginBottom: "var(--space-2)" }}>
                    <strong style={{ fontSize: "0.875rem" }}>{a.requester_name}</strong>
                    <Badge label={a.status} tone={statusTone(a.status)} />
                    {a.attempt > 1 && <Badge label={`asked again · attempt ${a.attempt}`} tone="info" />}
                  </div>
                  <p style={{ fontSize: "0.8125rem", color: "var(--text-secondary)", marginBottom: "var(--space-2)" }}>
                    Requesting <strong>{String(a.payload.access_level ?? "access")}</strong> on{" "}
                    <strong>{String(a.payload.system ?? a.type)}</strong>
                    {a.payload.justification ? ` — "${String(a.payload.justification)}"` : ""}
                  </p>
                  {a.attempt > 1 && (
                    <p style={{ fontSize: "0.8125rem", color: "var(--text-secondary)", marginBottom: "var(--space-2)", paddingLeft: "var(--space-3)", borderLeft: "3px solid var(--border-strong)" }}>
                      Last time they asked for <strong>{String(a.previous_payload?.access_level ?? "access")}</strong> access
                      {a.previous_payload?.justification ? ` ("${String(a.previous_payload.justification)}")` : ""} and it was rejected:{" "}
                      "{a.previous_reason ?? "no reason given"}"
                    </p>
                  )}
                  <p style={{ fontSize: "0.8125rem", color: "var(--text-muted)" }}>
                    Requested {new Date(a.created_at).toLocaleString()}
                    {!isManager && scope === "all" && a.approver_name &&
                      ` · ${a.status === "pending" ? "Waiting on" : "Addressed to"} ${a.approver_name}${a.approver_role === "manager" ? " (their manager)" : ""}`}
                    {a.decided_at && ` · Decided ${new Date(a.decided_at).toLocaleString()}`}
                  </p>
                </div>

                {a.status === "pending" && (
                  <div style={{ display: "flex", gap: "var(--space-2)", flexShrink: 0 }}>
                    <Button variant="danger" disabled={decidingId === a.id} onClick={() => setPendingDecision({ approval: a, decision: "rejected" })}>
                      Reject
                    </Button>
                    <Button variant="primary" disabled={decidingId === a.id} onClick={() => setPendingDecision({ approval: a, decision: "approved" })}>
                      Approve
                    </Button>
                  </div>
                )}
              </div>
            </Panel>
            </motion.div>
          ))}
        </motion.div>
      )}

      {pendingDecision && (
        <ConfirmModal
          title={pendingDecision.decision === "approved" ? "Approve this access request?" : "Reject this access request?"}
          description={
            <>
              <strong>{pendingDecision.approval.requester_name}</strong> is requesting{" "}
              <strong>{String(pendingDecision.approval.payload.access_level ?? "access")}</strong> on{" "}
              <strong>{String(pendingDecision.approval.payload.system ?? pendingDecision.approval.type)}</strong>
              {pendingDecision.approval.payload.justification
                ? <> — justified as "{String(pendingDecision.approval.payload.justification)}"</>
                : null}
              .
              {pendingDecision.decision === "approved" ? (
                <p style={{ marginTop: "var(--space-3)" }}>
                  Approving grants them this access immediately and resumes their paused AI Assistant
                  conversation. You'll have a 5-second window to undo right after confirming.
                </p>
              ) : (
                <p style={{ marginTop: "var(--space-3)" }}>
                  Rejecting tells the requester this access was denied and resumes their paused AI Assistant
                  conversation with that outcome. You'll have a 5-second window to undo right after confirming.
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
                  placeholder="e.g. Access level too broad for this role"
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
          busy={decidingId === pendingDecision.approval.id}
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
