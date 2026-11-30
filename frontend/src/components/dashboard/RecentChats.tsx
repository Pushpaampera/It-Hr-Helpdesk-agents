/** "Your recent chats" for IT support, HR and admins on their Overview (the employee Overview has
 * its own "Recent activity"; managers use this one too). Each row opens the chat in Ask the Assistant to read or continue
 * it; a chat where they got help with a ticket reopens with that ticket attached. Only the 10 most
 * recent chats are kept (routers/conversations.py); the newest 6 are shown here. */
import { MessageCircle, Wrench } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { apiGet } from "../../api/client";
import type { ConversationSummary } from "../../api/types";
import hover from "../../design/hoverEffects.module.css";
import { useAuthStore } from "../../store/authStore";
import Panel from "../ui/Panel";

function timeAgo(iso: string): string {
  const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.round(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.round(hours / 24)}d ago`;
}

/** One line of the last answer (markdown marks and [G1]-style labels removed). */
function preview(text: string | null): string {
  if (!text) return "";
  return text.replace(/\[(?:G|S)\d+\]|\[[TP]\]/g, "").replace(/[*_`#>]+/g, "").replace(/\s+/g, " ").trim();
}

export default function RecentChats() {
  const isManager = useAuthStore((s) => s.user?.role === "manager");
  const [chats, setChats] = useState<ConversationSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiGet<ConversationSummary[]>("/conversations")
      .then((c) => setChats(c.filter((x) => x.message_count > 0)))
      .catch(() => setError("Your recent chats couldn't be loaded."));
  }, []);

  return (
    <Panel style={{ padding: "var(--space-5)" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: "var(--space-3)", marginBottom: "var(--space-1)" }}>
        <h2 style={{ fontSize: "0.9375rem", color: "var(--text-secondary)", margin: 0 }}>Your recent chats</h2>
        <Link to="/app/assistant" style={{ fontSize: "0.8125rem", color: "var(--accent-primary)" }}>New chat →</Link>
      </div>
      <p style={{ fontSize: "0.8125rem", color: "var(--text-muted)", margin: "0 0 var(--space-4)" }}>
        Select a chat to open it and carry on. Your 10 most recent chats are kept.
      </p>
      {error ? (
        <p role="alert" style={{ fontSize: "0.8125rem", color: "var(--danger)" }}>{error}</p>
      ) : !chats ? (
        <p style={{ fontSize: "0.8125rem" }}>Loading...</p>
      ) : chats.length === 0 ? (
        <p style={{ fontSize: "0.8125rem" }}>
          {isManager ? "No chats yet. Ask the Assistant about your own needs, like leave, passwords or company policies." : "No chats yet. Ask the Assistant about your own needs, or about a ticket you're working on."}
        </p>
      ) : (
        <ul style={{ display: "grid", gap: "var(--space-1)", listStyle: "none", margin: 0, padding: 0 }}>
          {chats.slice(0, 6).map((c) => (
            <li key={c.id}>
              <Link to={`/app/assistant?c=${c.id}`} className={hover.rowLink}>
                <span
                  aria-hidden="true"
                  style={{ display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0, width: 28, height: 28, borderRadius: "50%", background: "var(--brand-tint)", color: "var(--accent-primary)" }}
                >
                  {c.work_help ? <Wrench size={13} /> : <MessageCircle size={13} />}
                </span>
                <span style={{ flex: 1, minWidth: 0, display: "grid", gap: 2 }}>
                  <span className={hover.rowTitle} style={{ fontSize: "0.8125rem", color: "var(--text-primary)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {c.title}
                    {c.work_help && (
                      <span style={{ marginLeft: "var(--space-2)", fontSize: "0.75rem", color: "var(--text-secondary)", border: "1px solid var(--border-strong)", borderRadius: "var(--radius-full)", padding: "0 6px" }}>
                        Ticket help
                      </span>
                    )}
                  </span>
                  {preview(c.last_reply ?? c.last_message) && (
                    <span style={{ fontSize: "0.75rem", color: "var(--text-muted)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                      {preview(c.last_reply ?? c.last_message)}
                    </span>
                  )}
                </span>
                <span style={{ fontSize: "0.8125rem", color: "var(--text-muted)", flexShrink: 0 }}>{timeAgo(c.last_activity_at)}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}
