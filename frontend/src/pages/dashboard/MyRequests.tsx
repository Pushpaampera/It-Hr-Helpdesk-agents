/** My requests: the access requests I asked for through the assistant (GET /api/approvals/mine),
 * with who decides them, their status and, if rejected, why. A rejected request can be sent again
 * with more detail and, if that was the problem, a different access level
 * (POST /api/approvals/{id}/resubmit): once per rejection, up to 3 attempts. The bell and email for
 * a decision link here. Every role has it: anyone can ask the assistant for access. */
import { useEffect, useState } from "react";

import { apiGet, apiPost } from "../../api/client";
import type { MyAccessRequest } from "../../api/types";
import Badge from "../../components/ui/Badge";
import Button from "../../components/ui/Button";
import InfoBanner from "../../components/ui/InfoBanner";
import Panel from "../../components/ui/Panel";
import DashboardHeader from "../../components/dashboard/DashboardHeader";
import PageTransition from "../../design/pageTransition";

const LEVELS = [
  { value: "read", label: "Read (view only)" },
  { value: "write", label: "Write (view and change)" },
  { value: "admin", label: "Admin (full control)" },
];
const MAX_ATTEMPTS = 3;

const fieldStyle: React.CSSProperties = {
  display: "block", width: "100%", marginTop: 4, padding: "var(--space-2)", minHeight: 44, borderRadius: "var(--radius-sm)",
  background: "var(--bg-elevated)", border: "1px solid var(--border-strong)", color: "var(--text-primary)",
  fontFamily: "var(--font-body)", fontSize: "0.875rem",
};
const labelStyle: React.CSSProperties = { fontSize: "0.8125rem", color: "var(--text-secondary)", fontWeight: 600 };

function statusTone(status: string): "success" | "warning" | "danger" {
  if (status === "approved") return "success";
  if (status === "rejected") return "danger";
  return "warning";
}

const statusText: Record<string, string> = { pending: "waiting for approval", approved: "approved", rejected: "not approved" };

export default function MyRequests() {
  const [requests, setRequests] = useState<MyAccessRequest[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    apiGet<MyAccessRequest[]>("/approvals/mine")
      .then(setRequests)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load your requests"));
  }, []);

  if (error) return <Panel style={{ padding: "var(--space-5)", color: "var(--danger)" }}>{error}</Panel>;

  return (
    <PageTransition routeKey="my-requests">
      <div>
        <DashboardHeader title="My requests" subtitle="Access you've asked for through the assistant." />
        <InfoBanner id="my-requests">
          When you ask the assistant for access (for example "I need access to Jira"), an admin approves or rejects it. If
          it's not approved, you can send it again here with more detail, or ask for a smaller access level.
        </InfoBanner>
        {notice && <p role="status" style={{ fontSize: "0.875rem", color: "var(--accent-primary)", margin: "0 0 var(--space-3)" }}>{notice}</p>}

        {!requests ? (
          <Panel style={{ padding: "var(--space-5)" }}>Loading...</Panel>
        ) : requests.length === 0 ? (
          <Panel style={{ padding: "var(--space-5)" }}>
            <p style={{ fontSize: "0.875rem", margin: 0 }}>
              You haven't asked for any access yet. Ask the assistant, for example "I need access to Jira".
            </p>
          </Panel>
        ) : (
          <ul aria-label="Your access requests" style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: "var(--space-4)" }}>
            {requests.map((r) => (
              <RequestCard key={r.id} request={r} onResubmitted={(next, message) => { setRequests(next); setNotice(message); }} />
            ))}
          </ul>
        )}
      </div>
    </PageTransition>
  );
}

function RequestCard({ request: r, onResubmitted }: {
  request: MyAccessRequest; onResubmitted: (next: MyAccessRequest[], message: string) => void;
}) {
  const system = r.payload.system ?? "a system";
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
      onResubmitted(next, `Sent again${sent?.approver_name ? ` to ${sent.approver_name}` : ""}. You'll get a notification when they decide.`);
    } catch (err) {
      setProblem(err instanceof Error ? err.message : "That didn't work. Please try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <li>
      <Panel style={{ padding: "var(--space-5)" }}>
        <div style={{ display: "flex", alignItems: "center", gap: "var(--space-3)", flexWrap: "wrap" }}>
          <h2 style={{ fontSize: "1rem", margin: 0 }}>{system}</h2>
          <Badge label={statusText[r.status] ?? r.status} tone={statusTone(r.status)} />
          {r.attempt > 1 && <span style={{ fontSize: "0.8125rem", color: "var(--text-muted)" }}>Attempt {r.attempt} of {MAX_ATTEMPTS}</span>}
        </div>
        <p style={{ fontSize: "0.875rem", color: "var(--text-secondary)", margin: "var(--space-2) 0" }}>
          <strong>{r.payload.access_level ?? "access"}</strong> access{r.payload.justification ? `: "${r.payload.justification}"` : ""}
        </p>
        <p style={{ fontSize: "0.8125rem", color: "var(--text-muted)", margin: 0 }}>
          Asked {new Date(r.created_at).toLocaleString()}
          {r.approver_name && ` · ${r.status === "pending" ? "Waiting for" : "Decided by"} ${r.approver_name}`}
          {r.decided_at && ` · ${new Date(r.decided_at).toLocaleString()}`}
        </p>

        {r.comment && (
          <div style={{
            marginTop: "var(--space-3)", padding: "var(--space-3)", borderRadius: "var(--radius-md)", fontSize: "0.875rem",
            background: "var(--bg-elevated)", border: "1px solid var(--border-subtle)",
            borderLeft: `4px solid ${r.status === "rejected" ? "var(--danger)" : "var(--success)"}`,
          }}>
            <strong>{r.status === "rejected" ? "Why it wasn't approved:" : "Note:"}</strong> {r.comment}
          </div>
        )}

        {r.status === "rejected" && r.resubmitted && (
          <p style={{ fontSize: "0.8125rem", color: "var(--text-muted)", margin: "var(--space-3) 0 0" }}>You sent this request again (see above).</p>
        )}
        {r.status === "rejected" && !r.resubmitted && !r.can_resubmit && (
          <p style={{ fontSize: "0.8125rem", color: "var(--text-muted)", margin: "var(--space-3) 0 0" }}>
            This was tried {MAX_ATTEMPTS} times. If you still need it, please talk to IT support.
          </p>
        )}

        {r.can_resubmit && !open && (
          <Button onClick={() => setOpen(true)} style={{ marginTop: "var(--space-3)" }}>Send again with more detail</Button>
        )}
        {r.can_resubmit && open && (
          <form onSubmit={send} style={{ marginTop: "var(--space-3)", display: "grid", gap: "var(--space-3)" }}>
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
      </Panel>
    </li>
  );
}
