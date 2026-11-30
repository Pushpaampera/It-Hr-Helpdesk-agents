/** My profile (every role), on one screen: a header card (initials, name, job, role and what the
 * role can do), the person's details as icon tiles (read-only: admins keep them on the People
 * page, like Request Hub's profile), and two compact cards: Password (the form opens only when
 * asked; the previous sign-in is shown there so people can spot one that wasn't them) and
 * Notifications: "Email me" (a three-way choice, the same setting as at the bottom of the bell) and
 * "Pop-ups on this computer" (notifications/DesktopAlertsToggle.tsx). Opened by
 * clicking your name in the sidebar.
 *
 * Accessibility: details are a definition list; the password form is a labelled disclosure
 * (aria-expanded / aria-controls); the email choice is a radio group with a legend; results are
 * announced (role="status" / role="alert"). */
import {
  BellRing, Briefcase, Building2, CalendarDays, Info, KeyRound, Mail, ShieldCheck, UserCheck, Users,
} from "lucide-react";
import { useEffect, useId, useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { apiGet, apiPut } from "../../api/client";
import type { EmailPreference, MyProfile, NotificationPreferences, Role } from "../../api/types";
import DashboardHeader from "../../components/dashboard/DashboardHeader";
import { EMAIL_CHOICES } from "../../components/NotificationBell";
import PasswordRules, { meetsPasswordRules } from "../../components/PasswordRules";
import Button from "../../components/ui/Button";
import Panel from "../../components/ui/Panel";
import TextField from "../../components/ui/TextField";
import DesktopAlertsToggle from "../../notifications/DesktopAlertsToggle";
import PageTransition from "../../design/pageTransition";
import { useAuthStore } from "../../store/authStore";

const ROLE_LABEL: Record<Role, string> = { employee: "Employee", manager: "Manager", it_support: "IT support", hr: "HR", admin: "Admin" };

/** What this role can do in the HelpDesk, in the person's own terms. */
const ROLE_ABOUT: Record<Role, string> = {
  employee: "Ask the assistant, raise tickets and requests, and talk to HR privately.",
  manager: "Everything an employee can do, plus approving your team's access requests and seeing who is away.",
  it_support: "Work the IT tickets the AI couldn't solve, manage IT policies, and use the assistant for yourself.",
  hr: "Approve leave, work HR tickets and private cases, manage HR policies and see HR reports.",
  admin: "Manage people, decide access requests, manage policies, and watch the AI agents, costs and audit log.",
};

const longDate = (iso: string) => new Date(iso).toLocaleDateString(undefined, { year: "numeric", month: "long", day: "numeric" });
const dateTime = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

const iconChip = (size: number): React.CSSProperties => ({
  width: size, height: size, borderRadius: "var(--radius-md)", flexShrink: 0, display: "flex", alignItems: "center",
  justifyContent: "center", background: "var(--brand-tint)", color: "var(--accent-primary)",
});

const cardTitle: React.CSSProperties = { fontSize: "1rem", margin: 0, display: "flex", alignItems: "center", gap: "var(--space-3)" };
const muted: React.CSSProperties = { fontSize: "0.8125rem", color: "var(--text-muted)" };

export default function Profile() {
  const role = useAuthStore((s) => s.user?.role);
  const [profile, setProfile] = useState<MyProfile | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiGet<MyProfile>("/profile").then(setProfile).catch((err) => setError(err instanceof Error ? err.message : "Your profile couldn't be loaded."));
  }, []);

  return (
    <PageTransition routeKey="profile">
      <div>
        <DashboardHeader title="My profile" subtitle="Your account at a glance." />
        {error && <Panel style={{ padding: "var(--space-5)", color: "var(--danger)" }}>{error}</Panel>}
        {!profile && !error && <Panel style={{ padding: "var(--space-5)" }}>Loading...</Panel>}
        {profile && (
          <div style={{ display: "grid", gap: "var(--space-4)" }}>
            <IdentityCard profile={profile} />
            <DetailTiles profile={profile} isAdmin={role === "admin"} />
            <div className="profile__cards">
              <PasswordCard previousSignIn={profile.previous_sign_in} />
              <EmailCard />
            </div>
          </div>
        )}
      </div>
    </PageTransition>
  );
}

function IdentityCard({ profile: p }: { profile: MyProfile }) {
  const initials = p.name.split(" ").map((w) => w[0]).slice(0, 2).join("").toUpperCase();
  return (
    <Panel style={{ padding: "var(--space-5)", display: "flex", alignItems: "center", gap: "var(--space-5)", flexWrap: "wrap" }}>
      <span
        aria-hidden="true"
        style={{
          width: 72, height: 72, borderRadius: "50%", flexShrink: 0, display: "flex", alignItems: "center", justifyContent: "center",
          background: "var(--accent-primary)", color: "var(--text-on-accent)", fontWeight: 700, fontSize: "1.5rem",
        }}
      >
        {initials}
      </span>
      <div style={{ flex: "1 1 260px", minWidth: 0 }}>
        <h2 style={{ margin: 0, fontSize: "1.375rem" }}>{p.name}</h2>
        <p style={{ margin: "2px 0 0", fontSize: "0.9375rem", color: "var(--text-secondary)" }}>
          {[p.title, p.department].filter(Boolean).join(" · ")}
        </p>
      </div>
      <div style={{ flex: "1 1 280px", minWidth: 0, display: "flex", alignItems: "flex-start", gap: "var(--space-3)" }}>
        <span style={iconChip(40)} aria-hidden="true"><ShieldCheck size={20} /></span>
        <span style={{ display: "grid", gap: 2 }}>
          <span style={{ fontSize: "0.9375rem", fontWeight: 700 }}>{ROLE_LABEL[p.role] ?? p.role}</span>
          <span style={muted}>{ROLE_ABOUT[p.role]}</span>
        </span>
      </div>
    </Panel>
  );
}

function Tile({ icon, label, children, note }: { icon: ReactNode; label: string; children: ReactNode; note?: ReactNode }) {
  return (
    // Only <dt>/<dd> may sit in a <dl> group, so the icon lives inside the <dt>, placed on the left.
    <div style={{ position: "relative", minWidth: 0, minHeight: 40, paddingLeft: 52, display: "grid", gap: 2, alignContent: "start" }}>
      <dt style={{ ...muted, fontWeight: 600 }}>
        <span style={{ ...iconChip(40), position: "absolute", left: 0, top: 0 }} aria-hidden="true">{icon}</span>
        {label}
      </dt>
      <dd style={{ margin: 0, fontSize: "0.9375rem", fontWeight: 600, overflowWrap: "anywhere" }}>{children}</dd>
      {note && <dd style={{ margin: 0, ...muted }}>{note}</dd>}
    </div>
  );
}

function DetailTiles({ profile: p, isAdmin }: { profile: MyProfile; isAdmin: boolean }) {
  return (
    <Panel style={{ padding: "var(--space-5)" }}>
      <dl className="profile__tiles">
        <Tile icon={<Mail size={18} />} label="Work email">{p.email}</Tile>
        <Tile icon={<Building2 size={18} />} label="Department">{p.department || "—"}</Tile>
        <Tile icon={<Briefcase size={18} />} label="Job title">{p.title || "—"}</Tile>
        {p.role !== "admin" && (
          <Tile
            icon={<UserCheck size={18} />}
            label="Reports to"
            note={p.manager_name && p.manager_approves ? "Approves your access requests" : "An admin approves your access requests"}
          >
            {p.manager_name ?? "No manager"}
          </Tile>
        )}
        {p.team_size !== null && (
          <Tile
            icon={<Users size={18} />}
            label="Your team"
            note={p.team_size > 0 ? <Link to="/app/overview">See who's in today</Link> : "No one reports to you yet"}
          >
            {p.team_size} {p.team_size === 1 ? "person" : "people"}
          </Tile>
        )}
        <Tile icon={<CalendarDays size={18} />} label="Member since">{longDate(p.joined_at)}</Tile>
      </dl>
      <p style={{ ...muted, margin: "var(--space-4) 0 0", paddingTop: "var(--space-3)", borderTop: "1px solid var(--border-subtle)", display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
        <Info size={14} aria-hidden="true" style={{ flexShrink: 0 }} />
        {isAdmin
          ? <span>Details are kept on the <Link to="/app/people">People</Link> page.</span>
          : <span>Details are kept by your admins. Something wrong? Ask an admin to change it.</span>}
      </p>
    </Panel>
  );
}

function PasswordCard({ previousSignIn }: { previousSignIn: string | null }) {
  const changePassword = useAuthStore((s) => s.changePassword);
  const formId = useId();
  const [open, setOpen] = useState(false);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [saving, setSaving] = useState(false);
  const mismatch = confirm.length > 0 && confirm !== next;

  function close() {
    setOpen(false);
    setCurrent("");
    setNext("");
    setConfirm("");
    setError(null);
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!current) return setError("Enter your current password.");
    if (!meetsPasswordRules(next)) return setError("Your new password doesn't meet all the rules yet.");
    if (next !== confirm) return setError("The two new passwords don't match.");
    if (next === current) return setError("Please choose a new password, different from your current one.");
    setSaving(true);
    try {
      await changePassword(current, next);
      close();
      setDone(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Your password couldn't be changed. Please try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Panel style={{ padding: "var(--space-5)", minWidth: 0, display: "grid", gap: "var(--space-3)", alignContent: "start" }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "var(--space-3)", flexWrap: "wrap" }}>
        <h2 style={cardTitle}>
          <span style={iconChip(36)} aria-hidden="true"><KeyRound size={18} /></span> Password
        </h2>
        {!open && (
          <Button variant="ghost" aria-expanded={false} aria-controls={formId} onClick={() => { setDone(false); setOpen(true); }}>
            Change password
          </Button>
        )}
      </div>
      <p style={{ ...muted, margin: 0 }}>
        {previousSignIn
          ? <>Previous sign-in: <strong style={{ color: "var(--text-secondary)" }}>{dateTime(previousSignIn)}</strong>. Not you? Change your password and tell IT support.</>
          : "This is your first sign-in."}
      </p>
      <div role="status" aria-live="polite">
        {done && <p style={{ margin: 0, fontSize: "0.875rem", fontWeight: 600, color: "var(--accent-primary)" }}>Your password was changed. Use the new one next time you sign in.</p>}
      </div>
      {open && (
        <form id={formId} onSubmit={save} noValidate style={{ display: "grid", gap: "var(--space-3)" }}>
          <TextField label="Current password" type="password" autoComplete="current-password" value={current}
            onChange={(e) => setCurrent(e.target.value)} autoFocus />
          <TextField label="New password" type="password" autoComplete="new-password" value={next}
            onChange={(e) => setNext(e.target.value)} />
          {next && <PasswordRules id={`${formId}-rules`} password={next} />}
          <TextField label="Type the new password again" type="password" autoComplete="new-password" value={confirm}
            onChange={(e) => setConfirm(e.target.value)} error={mismatch ? "The two new passwords don't match." : undefined} />
          {error && <p role="alert" style={{ margin: 0, color: "var(--danger)", fontSize: "0.875rem", fontWeight: 600 }}>{error}</p>}
          <div style={{ display: "flex", gap: "var(--space-3)", flexWrap: "wrap" }}>
            <Button type="submit" disabled={saving}>{saving ? "Saving..." : "Save new password"}</Button>
            <Button variant="ghost" onClick={close} disabled={saving}>Cancel</Button>
          </div>
        </form>
      )}
    </Panel>
  );
}

function EmailCard() {
  const [prefs, setPrefs] = useState<NotificationPreferences | null>(null);
  const [saved, setSaved] = useState("");

  useEffect(() => {
    apiGet<NotificationPreferences>("/notifications/preferences").then(setPrefs).catch(() => setPrefs(null));
  }, []);

  async function choose(value: EmailPreference) {
    const previous = prefs;
    setPrefs((p) => p && { ...p, email: value });
    setSaved("");
    try {
      setPrefs(await apiPut<NotificationPreferences>("/notifications/preferences", { email: value }));
      setSaved("Saved");
    } catch {
      setPrefs(previous);
      setSaved("Couldn't save. Please try again.");
    }
  }

  const chosen = EMAIL_CHOICES.find((c) => c.value === prefs?.email);
  return (
    <Panel style={{ padding: "var(--space-5)", minWidth: 0 }}>
      <h2 style={{ ...cardTitle, marginBottom: "var(--space-4)" }}>
        <span style={iconChip(36)} aria-hidden="true"><BellRing size={18} /></span> Notifications
      </h2>
      <fieldset style={{ border: "none", margin: 0, padding: 0, minWidth: 0, display: "grid", gap: "var(--space-2)" }}>
        <legend style={{ padding: 0, marginBottom: "var(--space-2)", fontSize: "0.9375rem", fontWeight: 600 }}>Email me</legend>
        {!prefs ? (
          <p style={{ ...muted, margin: 0 }}>Loading...</p>
        ) : (
          <>
            <div className="profile__segments">
              {EMAIL_CHOICES.map((c) => (
                <label key={c.value} className={`profile__segment${prefs.email === c.value ? " profile__segment--on" : ""}`}>
                  <input type="radio" name="profile-email" value={c.value} checked={prefs.email === c.value} onChange={() => choose(c.value)} />
                  {c.label}
                </label>
              ))}
            </div>
            <p style={{ ...muted, margin: 0 }}>
              {chosen?.hint}. Every notification also appears in the bell.
              {!prefs.email_available && " Email isn't set up on this site yet."}
            </p>
            <p role="status" aria-live="polite" style={{ margin: 0, fontSize: "0.8125rem", fontWeight: 600, minHeight: "1.2em", color: saved === "Saved" ? "var(--text-muted)" : "var(--danger)" }}>
              {saved}
            </p>
          </>
        )}
      </fieldset>
      <div style={{ marginTop: "var(--space-2)", paddingTop: "var(--space-3)", borderTop: "1px solid var(--border-subtle)" }}>
        <DesktopAlertsToggle />
      </div>
    </Panel>
  );
}
