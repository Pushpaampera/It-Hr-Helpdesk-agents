/** "Pop-ups on this computer": the on/off switch for desktop pop-ups (notifications/desktopAlerts.ts),
 * used at the bottom of the bell panel and on My profile. A real switch (role="switch") with the
 * state also said in words; browser refusals are explained, never hidden. */
import { MonitorUp } from "lucide-react";
import { useId, useState } from "react";

import { turnAlertsOff, turnAlertsOn, useAlertsState } from "./desktopAlerts";

const HINT = {
  off: "A small pop-up on your screen when something new arrives while you're in another tab or app.",
  on: "On for this browser. Pop-ups show the title only; details stay in HelpDesk.",
  blocked: "Your browser blocks pop-ups from HelpDesk. Allow notifications for this site in the browser's settings (the icon left of the address), then try again.",
  unsupported: "This browser can't show pop-ups for HelpDesk here.",
};

export default function DesktopAlertsToggle({ compact = false }: { compact?: boolean }) {
  const state = useAlertsState();
  const id = useId();
  const [busy, setBusy] = useState(false);
  const on = state === "on";
  const disabled = busy || state === "unsupported";

  async function toggle() {
    if (on) return turnAlertsOff();
    setBusy(true);
    try {
      await turnAlertsOn();
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ display: "grid", gap: 4 }}>
      <div style={{ display: "flex", alignItems: "center", gap: "var(--space-3)", minHeight: 44 }}>
        <MonitorUp size={compact ? 14 : 18} aria-hidden="true" style={{ color: "var(--accent-primary)", flexShrink: 0 }} />
        <span id={`${id}-label`} style={{ flex: 1, fontSize: compact ? "0.875rem" : "0.9375rem", fontWeight: compact ? 700 : 600 }}>
          Pop-ups on this computer
        </span>
        <button
          type="button"
          role="switch"
          aria-checked={on}
          aria-labelledby={`${id}-label`}
          aria-describedby={`${id}-hint`}
          disabled={disabled}
          onClick={toggle}
          className={`alerts-switch${on ? " alerts-switch--on" : ""}`}
        >
          <span className="alerts-switch__knob" aria-hidden="true" />
          <span className="alerts-switch__text">{on ? "On" : "Off"}</span>
        </button>
      </div>
      <p id={`${id}-hint`} style={{ margin: 0, fontSize: compact ? "0.75rem" : "0.8125rem", color: state === "blocked" ? "var(--danger)" : "var(--text-muted)" }}>
        {HINT[state]}
      </p>
    </div>
  );
}
