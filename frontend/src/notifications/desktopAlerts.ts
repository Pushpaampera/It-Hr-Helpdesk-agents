/** Desktop pop-ups for new notifications (the browser's Notification API), like a chat app.
 *
 * - Off until the person turns it on, per browser (localStorage); the browser asks permission once.
 * - Shown only while HelpDesk is open in a tab but you're in another tab or app; when you're
 *   looking at it, the bell is enough.
 * - Privacy: a pop-up shows the notification's title only (like the email subject), never its
 *   details: "Click to open it in Ampera HelpDesk". The same rule as HR-case emails.
 * - No duplicates across tabs (ids already shown are kept in localStorage; `tag` lets the browser
 *   merge any that slip through). More than 3 at once becomes one summary pop-up.
 * - Every browser call is wrapped: if pop-ups fail, nothing else is affected.
 * No service worker: pop-ups need HelpDesk open in a tab (push with the tab closed needs hosting). */
import { useEffect, useState } from "react";

export type AlertsState = "unsupported" | "off" | "on" | "blocked";
export type AlertItem = { id: string; title: string };

const PREF_KEY = "helpdesk.desktopAlerts";
const SHOWN_KEY = "helpdesk.desktopAlerts.shown";
const KEEP_SHOWN = 100;
const MAX_SEPARATE = 3;
const BODY = "Click to open it in Ampera HelpDesk.";

const listeners = new Set<() => void>();
const changed = () => listeners.forEach((fn) => fn());

export function alertsSupported(): boolean {
  return typeof window !== "undefined" && "Notification" in window && window.isSecureContext;
}

export function alertsState(): AlertsState {
  try {
    if (!alertsSupported()) return "unsupported";
    if (Notification.permission === "denied") return "blocked";
    return Notification.permission === "granted" && localStorage.getItem(PREF_KEY) === "on" ? "on" : "off";
  } catch {
    return "unsupported";
  }
}

/** Must be called from a click (browsers only ask for permission after a user action). */
export async function turnAlertsOn(): Promise<AlertsState> {
  try {
    if (!alertsSupported()) return "unsupported";
    let permission = Notification.permission;
    if (permission === "default") permission = await Notification.requestPermission();
    if (permission === "granted") {
      localStorage.setItem(PREF_KEY, "on");
      pop("Pop-ups are on", "You'll see new HelpDesk notifications here, even in another tab or app.", "helpdesk-alerts-on");
    }
  } catch {
    // Leave the state as the browser reports it.
  }
  changed();
  return alertsState();
}

export function turnAlertsOff(): void {
  try {
    localStorage.removeItem(PREF_KEY);
  } catch {
    // Nothing to undo.
  }
  changed();
}

function pop(title: string, body: string, tag: string, onClick?: () => void): void {
  try {
    const n = new Notification(title, { body, tag, icon: "/favicon.png" });
    n.onclick = () => {
      try {
        window.focus();
        onClick?.();
      } finally {
        n.close();
      }
    };
  } catch {
    // Some browsers (e.g. Chrome on Android) only allow pop-ups from a service worker: skip.
  }
}

function readShown(): string[] {
  try {
    const raw = JSON.parse(localStorage.getItem(SHOWN_KEY) ?? "[]");
    return Array.isArray(raw) ? raw.filter((x): x is string => typeof x === "string") : [];
  } catch {
    return [];
  }
}

/** New unread notifications from the bell's check. `open` does what clicking it in the bell does. */
export function showDesktopAlerts(items: AlertItem[], open: (item: AlertItem) => void, onOpenMany: () => void): void {
  try {
    if (!items.length || alertsState() !== "on") return;
    if (!document.hidden && document.hasFocus()) return; // you're looking at HelpDesk: the bell shows it
    const shown = readShown();
    const fresh = items.filter((i) => !shown.includes(i.id));
    if (!fresh.length) return;
    localStorage.setItem(SHOWN_KEY, JSON.stringify([...fresh.map((i) => i.id), ...shown].slice(0, KEEP_SHOWN)));
    if (fresh.length > MAX_SEPARATE) {
      pop(`${fresh.length} new notifications`, "Click to see them in Ampera HelpDesk.", "helpdesk-many", onOpenMany);
      return;
    }
    for (const item of fresh) pop(item.title, BODY, `helpdesk-${item.id}`, () => open(item));
  } catch {
    // Pop-ups are extra: never let them break the bell.
  }
}

/** The current state, kept in step between the bell and My profile (and refreshed when you come
 * back to the tab, in case browser settings changed). */
export function useAlertsState(): AlertsState {
  const [state, setState] = useState<AlertsState>(alertsState);
  useEffect(() => {
    const update = () => setState(alertsState());
    listeners.add(update);
    window.addEventListener("focus", update);
    return () => {
      listeners.delete(update);
      window.removeEventListener("focus", update);
    };
  }, []);
  return state;
}
