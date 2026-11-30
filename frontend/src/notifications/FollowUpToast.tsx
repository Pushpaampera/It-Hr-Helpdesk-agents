/** An in-page pop-up for the automatic ticket follow-up (backend app/sla_watch.py): a ticket due
 * soon, overdue, escalated to the admins, or (for the employee) flagged for attention. Desktop
 * pop-ups only appear while you're in another tab or app; this one appears while you're looking
 * at HelpDesk, so a reminder is never missed. It stays until you open the ticket or dismiss it.
 *
 * Accessibility: the bell's live region already announces new notifications, so this doesn't
 * announce again or take focus; it sits next to the bell in the keyboard order. No animation. */
import { AlertTriangle, X } from "lucide-react";

import type { AppNotification } from "../api/types";
import Button from "../components/ui/Button";

export const FOLLOW_UP_KINDS = new Set(["ticket_due_soon", "ticket_overdue", "ticket_escalated", "ticket_flagged"]);

type Props = {
  items: AppNotification[];
  onOpen: (n: AppNotification) => void;
  onDismiss: () => void;
};

export default function FollowUpToast({ items, onOpen, onDismiss }: Props) {
  if (!items.length) return null;
  const n = items[0];
  const more = items.length - 1;
  return (
    <section
      aria-label="Ticket follow-up"
      style={{
        position: "fixed", top: "calc(var(--space-6) + 56px)", right: "var(--space-4)", zIndex: 160,
        width: "min(420px, calc(100vw - 32px))", display: "grid", gap: "var(--space-3)",
        padding: "var(--space-4) var(--space-4) var(--space-4) var(--space-5)", textAlign: "left",
        background: "var(--bg-elevated)", color: "var(--text-primary)", borderRadius: "var(--radius-lg)",
        border: "1px solid var(--border-strong)", borderLeft: "6px solid var(--accent-primary)",
        boxShadow: "var(--shadow-panel-lift)",
      }}
    >
      <div style={{ display: "flex", gap: "var(--space-3)", alignItems: "flex-start" }}>
        <AlertTriangle size={22} aria-hidden="true" style={{ color: "var(--accent-primary)", flexShrink: 0, marginTop: 2 }} />
        <div style={{ flex: 1, minWidth: 0, display: "grid", gap: 4 }}>
          <h2 style={{ fontSize: "1rem", fontWeight: 700, margin: 0 }}>{n.title}</h2>
          {n.body && <p style={{ fontSize: "0.875rem", color: "var(--text-secondary)", margin: 0 }}>{n.body}</p>}
          {more > 0 && (
            <p style={{ fontSize: "0.8125rem", color: "var(--text-muted)", margin: 0 }}>
              And {more} more in the bell.
            </p>
          )}
        </div>
        <button
          type="button"
          aria-label="Dismiss ticket follow-up"
          onClick={onDismiss}
          style={{
            width: 44, height: 44, flexShrink: 0, display: "inline-flex", alignItems: "center", justifyContent: "center",
            border: "none", background: "transparent", color: "var(--text-secondary)", borderRadius: "var(--radius-md)",
            marginTop: -10, marginRight: -8,
          }}
        >
          <X size={20} aria-hidden="true" />
        </button>
      </div>
      {n.link && (
        <div style={{ display: "flex", gap: "var(--space-2)", flexWrap: "wrap" }}>
          <Button onClick={() => onOpen(n)}>Open ticket</Button>
          <Button variant="ghost" onClick={onDismiss}>Later</Button>
        </div>
      )}
    </section>
  );
}
