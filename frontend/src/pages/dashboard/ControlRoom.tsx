/** Control Room (admin). Per-agent 24h health (GET /api/agents/status) and "Live activity": one
 * row per question (GET /api/agents/runs, with the agents that handled it), kept up to date by the
 * live stream of agent steps (GET /api/agents/live, SSE), and a recent-runs table with a
 * "Replay" control that opens a run's full event timeline (GET /api/runs/{id}/events) — the
 * operator-facing view of the same multi-agent system the Assistant page shows one conversation
 * of at a time. */
import { motion } from "framer-motion";
import { useEffect, useRef, useState } from "react";

import { apiGet } from "../../api/client";
import { streamGetSSE } from "../../api/sse";
import type { AgentEventPayload, AgentStatus, LiveAgentEvent, RunEventsResponse, RunSummary } from "../../api/types";
import AgentAvatar from "../../components/ui/AgentAvatar";
import Badge from "../../components/ui/Badge";
import InfoBanner from "../../components/ui/InfoBanner";
import InfoTooltip from "../../components/ui/InfoTooltip";
import Panel from "../../components/ui/Panel";
import DashboardHeader from "../../components/dashboard/DashboardHeader";
import { AGENTS, isAgentKey } from "../../design/agents";

import { fadeUp, staggerContainer } from "../../design/motion";
import PageTransition from "../../design/pageTransition";
import hover from "../../design/hoverEffects.module.css";


export default function ControlRoom() {
  const [statuses, setStatuses] = useState<AgentStatus[] | null>(null);
  const [runs, setRuns] = useState<RunSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  // The agent working on each question right now (from the live stream), to highlight it.
  const [activeAgent, setActiveAgent] = useState<Record<string, string>>({});
  const [, setTick] = useState(0);

  function load() {
    Promise.all([apiGet<AgentStatus[]>("/agents/status"), apiGet<RunSummary[]>("/agents/runs?limit=30")])
      .then(([s, r]) => {
        setStatuses(s);
        setRuns(r);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load Control Room data"));
  }

  useEffect(load, []);

  // Live: every agent step (GET /api/agents/live) marks who is working on which question and
  // refreshes the list shortly after (a burst of steps = one refresh). A slow clock keeps
  // "2m ago" and stopped questions up to date when nothing happens.
  const refreshTimer = useRef<number | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    const refreshSoon = () => {
      if (refreshTimer.current) window.clearTimeout(refreshTimer.current);
      refreshTimer.current = window.setTimeout(() => {
        apiGet<RunSummary[]>("/agents/runs?limit=30").then(setRuns).catch(() => undefined);
      }, 700);
    };
    streamGetSSE<LiveAgentEvent>(
      "/agents/live",
      (event) => {
        setActiveAgent((a) => ({ ...a, [event.run_id]: WORKING_STEPS.has(event.status) ? event.agent : "" }));
        refreshSoon();
      },
      controller.signal,
    ).catch((err) => {
      if (!(err instanceof DOMException && err.name === "AbortError")) {
        setError(err instanceof Error ? err.message : "Live updates disconnected");
      }
    });
    const clock = window.setInterval(() => setTick((t) => t + 1), 30_000);
    return () => {
      controller.abort();
      window.clearInterval(clock);
      if (refreshTimer.current) window.clearTimeout(refreshTimer.current);
    };
  }, []);

  if (error) return <Panel style={{ padding: "var(--space-5)", color: "var(--danger)" }}>{error}</Panel>;

  const working = (runs ?? []).filter((r) => outcome(r).working).length;
  const latest = runs?.[0];

  return (
    <PageTransition routeKey="control-room">
    <div>
      <DashboardHeader title="Control Room" subtitle="Live health and activity across every agent, for every user." />
      <InfoBanner id="control-room">
        This is the operator's view into what every AI specialist is doing right now, across every employee — how busy each one is, every question as it's handled, and a way to replay any conversation step by step.
      </InfoBanner>

      {!statuses ? (
        <Panel style={{ padding: "var(--space-5)", marginBottom: "var(--space-5)" }}>Loading...</Panel>
      ) : (
        <motion.div
          initial="hidden"
          animate="visible"
          variants={staggerContainer()}
          style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(135px, 1fr))", gap: "var(--space-3)", marginBottom: "var(--space-5)" }}
        >
          {statuses.map((s) => (
            <motion.div key={s.agent} variants={fadeUp}>
            <Panel className={hover.liftOnHover} style={{ padding: "var(--space-4)" }}>
              {isAgentKey(s.agent) && <AgentAvatar agent={s.agent} size={40} style={{ marginBottom: "var(--space-3)" }} />}
              <div style={{ fontSize: "0.875rem", fontWeight: 600, marginBottom: 2 }}>{s.name} <span style={{ fontWeight: 500, color: "var(--text-muted)" }}>· AI agent</span></div>
              <div style={{ fontSize: "0.8125rem", color: "var(--text-muted)", marginBottom: "var(--space-3)" }}>{s.job}</div>
              <div style={{ fontSize: "1.25rem", fontFamily: "var(--font-heading)" }}>{s.events_24h}</div>
              <div style={{ fontSize: "0.8125rem", color: "var(--text-muted)" }}>actions in the last 24h</div>
              <div style={{ display: "flex", gap: "var(--space-2)", marginTop: "var(--space-2)" }}>
                <span style={{ fontSize: "0.8125rem", color: "var(--text-muted)" }}>{s.avg_latency_ms}ms avg response time</span>
                {s.errors_24h > 0 && <Badge label={`${s.errors_24h} errors`} tone="danger" />}
              </div>
            </Panel>
            </motion.div>
          ))}
        </motion.div>
      )}

      <div className={`live__layout${selectedRunId ? " live__layout--replay" : ""}`}>
        <Panel style={{ padding: 0, minWidth: 0, overflow: "hidden" }}>
          <div style={{ padding: "var(--space-5) var(--space-5) var(--space-3)", display: "flex", alignItems: "baseline", justifyContent: "space-between", gap: "var(--space-3)", flexWrap: "wrap" }}>
            <h2 style={{ fontSize: "1rem", margin: 0, display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
              <span className="live__dot" aria-hidden="true" /> Live activity
              <InfoTooltip text="Every question anyone asks, one row each, updated as the AI agents work on it. Replay shows each step." />
            </h2>
            <p role="status" aria-live="polite" style={{ margin: 0, fontSize: "0.8125rem", color: "var(--text-muted)" }}>
              {!runs ? "" : working > 0
                ? `${working} question${working === 1 ? "" : "s"} being answered right now`
                : latest ? `All quiet right now · last question ${timeAgo(latest.created_at)}` : "No questions yet"}
            </p>
          </div>
          {!runs ? (
            <p style={{ fontSize: "0.8125rem", padding: "0 var(--space-5) var(--space-5)" }}>Loading...</p>
          ) : runs.length === 0 ? (
            <p style={{ fontSize: "0.8125rem", padding: "0 var(--space-5) var(--space-5)", color: "var(--text-muted)" }}>
              No questions yet. They appear here the moment anyone asks the assistant something.
            </p>
          ) : (
            <ul aria-label="Questions, newest first" className="live__list">
              {runs.map((r) => (
                <LiveRow
                  key={r.id}
                  run={r}
                  activeAgent={activeAgent[r.id] || null}
                  selected={selectedRunId === r.id}
                  onReplay={() => setSelectedRunId(r.id)}
                />
              ))}
            </ul>
          )}
        </Panel>

        {selectedRunId && <RunReplay runId={selectedRunId} onClose={() => setSelectedRunId(null)} />}
      </div>
    </div>
    </PageTransition>
  );
}

/** Steps that mean "this agent is busy with it right now". */
const WORKING_STEPS = new Set(["started", "working", "retrieving", "tool_call"]);
/** A "running" question with no step for this long was cut off (e.g. a new question was sent). */
const STOPPED_AFTER_MS = 2 * 60_000;

function timeAgo(iso: string): string {
  const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.round(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.round(hours / 24)}d ago`;
}

function outcome(r: RunSummary): { label: string; tone: "success" | "warning" | "danger" | "info" | "neutral"; working: boolean } {
  switch (r.status) {
    case "running": {
      const last = new Date(r.last_event_at ?? r.created_at).getTime();
      return Date.now() - last > STOPPED_AFTER_MS
        ? { label: "Stopped", tone: "neutral", working: false }
        : { label: "Working…", tone: "info", working: true };
    }
    case "resolved":
      return { label: r.agents.includes("action") ? "Done" : "Answered", tone: "success", working: false };
    case "escalated":
      return { label: "Ticket raised", tone: "warning", working: false };
    case "awaiting_approval":
      return { label: "Waiting for approval", tone: "info", working: false };
    case "awaiting_user_confirmation":
      return { label: "Waiting for their reply", tone: "info", working: false };
    case "failed":
      return { label: "Failed", tone: "danger", working: false };
    default:
      return { label: r.status.replace(/_/g, " "), tone: "neutral", working: false };
  }
}

/** One question: who asked, what, which agents handled it (the one working now highlighted), and
 * how it ended. */
function LiveRow({ run: r, activeAgent, selected, onReplay }: { run: RunSummary; activeAgent: string | null; selected: boolean; onReplay: () => void }) {
  const out = outcome(r);
  const chain = r.agents.filter(isAgentKey);
  const initials = r.user_name.split(" ").map((w) => w[0]).slice(0, 2).join("").toUpperCase();
  const busy = out.working ? activeAgent : null;
  return (
    <li className={`live__row${selected ? " live__row--selected" : ""}`}>
      <span className="live__who" aria-hidden="true">{initials}</span>
      <div style={{ minWidth: 0 }}>
        <p style={{ margin: 0, fontSize: "0.8125rem", color: "var(--text-muted)" }}>
          <strong style={{ color: "var(--text-primary)" }}>{r.user_name}</strong> · {timeAgo(r.created_at)}
        </p>
        <p className="live__question">“{r.query}”</p>
      </div>
      <div className="live__chain">
        {chain.map((a, i) => (
          <span key={`${a}-${i}`} className={`live__agent${busy === a ? " live__agent--busy" : ""}`} title={AGENTS[a].name}>
            {i > 0 && <span className="live__arrow" aria-hidden="true">›</span>}
            <AgentAvatar agent={a} size={26} />
          </span>
        ))}
        <span className="sr-only">
          Handled by {chain.map((a) => AGENTS[a].name).join(", ") || "no agent yet"}
          {busy && isAgentKey(busy) ? `; the ${AGENTS[busy].name} is working on it now` : ""}.
        </span>
      </div>
      <div className="live__end">
        <Badge label={out.label} tone={out.tone} />
        <button type="button" className="live__replay" onClick={onReplay} aria-pressed={selected}>
          Replay<span className="sr-only">: {r.user_name}, “{r.query}”</span>
        </button>
      </div>
    </li>
  );
}

function RunReplay({ runId, onClose }: { runId: string; onClose: () => void }) {
  const [detail, setDetail] = useState<RunEventsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setDetail(null);
    apiGet<RunEventsResponse>(`/runs/${runId}/events`)
      .then(setDetail)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load run"));
  }, [runId]);

  return (
    <Panel style={{ padding: "var(--space-5)", alignSelf: "start" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "var(--space-3)" }}>
        <h2 style={{ fontSize: "0.875rem" }}>Replay</h2>
        <button onClick={onClose} style={{ background: "none", border: "1px solid var(--border-strong)", borderRadius: "var(--radius-md)", color: "var(--text-primary)", cursor: "pointer", fontSize: "0.875rem", fontWeight: 600, minHeight: 44, padding: "0 var(--space-4)" }}>
          Close
        </button>
      </div>
      {error && <p style={{ color: "var(--danger)", fontSize: "0.8125rem" }}>{error}</p>}
      {!detail ? (
        <p style={{ fontSize: "0.8125rem" }}>Loading...</p>
      ) : (
        <div tabIndex={0} style={{ display: "grid", gap: "var(--space-2)", maxHeight: 480, overflowY: "auto"  }}>
          {(detail.events as AgentEventPayload[]).map((e, i) => (
            <div key={i} style={{ display: "flex", gap: "var(--space-2)", alignItems: "flex-start", fontSize: "0.8125rem", borderLeft: "2px solid var(--border-subtle)", paddingLeft: "var(--space-3)" }}>
              {isAgentKey(e.agent) && <AgentAvatar agent={e.agent} size={28} style={{ marginTop: 2 }} />}
              <div>
                <div style={{ color: "var(--text-secondary)" }}>
                  <strong>{isAgentKey(e.agent) ? AGENTS[e.agent].name : e.agent}</strong> — {e.status}
                </div>
                <div style={{ color: "var(--text-muted)" }}>{e.caption}</div>
              </div>
            </div>
          ))}
        </div>
      )}
    </Panel>
  );
}
