/** People (admin only): add a person, edit their details and role, deactivate or reactivate them
 * (GET/POST/PATCH /api/admin/users, backend/app/routers/users.py). A new person's temporary
 * password is shown once and works for 7 days; they choose their own at first sign-in. Nobody is
 * ever deleted. A forgotten password is reset by the person ("Forgot password?" on the sign-in
 * page) or by IT support from a ticket, not here. */
import { Plus, Search, UserX, UserCheck } from "lucide-react";
import { useEffect, useState } from "react";

import { apiGet, apiPost } from "../../api/client";
import type { ManagedPerson, PeopleResponse, PersonChanged, PersonCreated, ReleasedWork, Role } from "../../api/types";
import DashboardHeader from "../../components/dashboard/DashboardHeader";
import PersonForm, { ROLE_OPTIONS } from "../../components/people/PersonForm";
import Badge from "../../components/ui/Badge";
import Button from "../../components/ui/Button";
import ConfirmModal from "../../components/ui/ConfirmModal";
import InfoBanner from "../../components/ui/InfoBanner";
import Panel from "../../components/ui/Panel";
import PageTransition from "../../design/pageTransition";
import { useAuthStore } from "../../store/authStore";

const ROLE_LABEL: Record<string, string> = Object.fromEntries(ROLE_OPTIONS.map((r) => [r.value, r.label]));
const inputStyle: React.CSSProperties = {
  fontFamily: "var(--font-body)", fontSize: "1rem", minHeight: 44, padding: "var(--space-2) var(--space-3)",
  borderRadius: "var(--radius-md)", border: "1px solid var(--border-strong)",
  background: "var(--bg-elevated)", color: "var(--text-primary)",
};
const hintStyle = { fontSize: "0.8125rem", color: "var(--text-muted)" } as const;

type State = "active" | "deactivated" | "all";

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" });
}

function firstPasswordExpired(p: ManagedPerson): boolean {
  return p.first_sign_in_pending && Boolean(p.temp_password_expires_at) && new Date(p.temp_password_expires_at!) < new Date();
}

/** "Their open tickets TCK-1002 and TCK-1005 went back to the team queue." */
function releasedText(released: ReleasedWork): string {
  const parts = [];
  if (released.tickets.length) parts.push(`open ticket${released.tickets.length > 1 ? "s" : ""} ${released.tickets.join(", ")}`);
  if (released.hr_cases.length) parts.push(`private case${released.hr_cases.length > 1 ? "s" : ""} ${released.hr_cases.join(", ")}`);
  return parts.length ? ` Their ${parts.join(" and ")} went back to the team queue.` : "";
}

/** "2 waiting access requests now go to Maya Manager." */
function movedText(moved: PersonChanged["requests_moved"]): string {
  if (!moved?.length) return "";
  const to = [...new Set(moved.map((m) => m.to))].join(" and ");
  return ` ${moved.length} waiting access request${moved.length > 1 ? "s" : ""} now go${moved.length > 1 ? "" : "es"} to ${to}.`;
}

export default function People() {
  const me = useAuthStore((s) => s.user);
  const [query, setQuery] = useState("");
  const [role, setRole] = useState<Role | "">("");
  const [state, setState] = useState<State>("active");
  const [data, setData] = useState<PeopleResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [created, setCreated] = useState<PersonCreated | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [toDeactivate, setToDeactivate] = useState<ManagedPerson | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  function load() {
    const params = new URLSearchParams({ q: query, state, ...(role ? { role } : {}) });
    apiGet<PeopleResponse>(`/admin/users?${params}`)
      .then((res) => {
        setData(res);
        setError(null);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Couldn't load people"));
  }

  useEffect(() => {
    const t = window.setTimeout(load, 250);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, role, state]);

  // The person being edited stays open even when the filters no longer list them (e.g. just deactivated).
  const [selectedPerson, setSelectedPerson] = useState<ManagedPerson | null>(null);
  useEffect(() => {
    const fresh = data?.people.find((p) => p.id === selectedId);
    if (fresh) setSelectedPerson(fresh);
    if (!selectedId) setSelectedPerson(null);
  }, [data, selectedId]);

  function open(id: string) {
    setAdding(false);
    setCreated(null);
    setNotice(null);
    setActionError(null);
    setSelectedId(id);
    // Show this person's details straight away, not the previous person's for a moment.
    setSelectedPerson(data?.people.find((p) => p.id === id) ?? null);
  }

  function closePanel() {
    setAdding(false);
    setCreated(null);
    setSelectedId(null);
  }

  function onCreated(result: PersonCreated) {
    setAdding(false);
    setCreated(result);
    setNotice(null);
    load();
  }

  function onSaved(result: PersonChanged) {
    setSelectedPerson(result.person);
    setNotice(`Saved the changes to ${result.person.name}.${releasedText(result.released)}${movedText(result.requests_moved)}`);
    load();
  }

  async function setActive(person: ManagedPerson, active: boolean) {
    setBusy(true);
    setActionError(null);
    try {
      const res = await apiPost<PersonChanged>(`/admin/users/${person.id}/${active ? "reactivate" : "deactivate"}`);
      setSelectedPerson(res.person);
      setNotice(active
        ? `Reactivated ${person.name}. They can sign in again.`
        : `Deactivated ${person.name}. They were signed out everywhere and can't sign in.${releasedText(res.released ?? { tickets: [], hr_cases: [] })}${movedText(res.requests_moved)}`);
      setToDeactivate(null);
      load();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "That didn't work. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  const panelOpen = adding || Boolean(created) || Boolean(selectedPerson);

  return (
    <PageTransition routeKey="people">
      <div>
        <DashboardHeader title="People" subtitle="Add people, change their role or details, and deactivate accounts when someone leaves." />
        <InfoBanner id="people">
          New people get a temporary password that works for 7 days; they choose their own when they first sign in.
          Deactivating someone signs them out everywhere and sends their open work back to the team queue. Nobody is deleted.
        </InfoBanner>

        <div style={{ display: "flex", gap: "var(--space-3)", flexWrap: "wrap", alignItems: "center", marginBottom: "var(--space-4)" }}>
          <div style={{ position: "relative", flex: "1 1 260px", maxWidth: 420 }}>
            <Search size={16} aria-hidden="true" style={{ position: "absolute", left: 12, top: 14, color: "var(--text-muted)" }} />
            <input
              type="search"
              aria-label="Search people by name or email"
              placeholder="Search by name or email..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              style={{ ...inputStyle, width: "100%", paddingLeft: 36 }}
            />
          </div>
          <select aria-label="Role" value={role} onChange={(e) => setRole(e.target.value as Role | "")} style={inputStyle}>
            <option value="">All roles</option>
            {ROLE_OPTIONS.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
          </select>
          <select aria-label="Show" value={state} onChange={(e) => setState(e.target.value as State)} style={inputStyle}>
            <option value="active">Active</option>
            <option value="deactivated">Deactivated</option>
            <option value="all">Everyone</option>
          </select>
          <Button
            onClick={() => { setSelectedId(null); setCreated(null); setNotice(null); setAdding(true); }}
            style={{ display: "inline-flex", alignItems: "center", gap: 6, marginLeft: "auto" }}
          >
            <Plus size={16} aria-hidden="true" /> Add a person
          </Button>
        </div>

        <div role="status" aria-live="polite">
          {notice && (
            <Panel style={{ padding: "var(--space-4) var(--space-5)", marginBottom: "var(--space-4)", borderLeft: "4px solid var(--success)" }}>
              <p style={{ margin: 0, fontSize: "0.9375rem", fontWeight: 600 }}>{notice}</p>
            </Panel>
          )}
        </div>
        {error && <p role="alert" style={{ color: "var(--danger)", fontSize: "0.875rem" }}>{error}</p>}

        <div style={{ display: "grid", gridTemplateColumns: panelOpen ? "repeat(auto-fit, minmax(min(380px, 100%), 1fr))" : "1fr", gap: "var(--space-5)", alignItems: "start" }}>
          <Panel style={{ padding: 0, overflow: "hidden" }}>
            {!data ? (
              <p style={{ fontSize: "0.875rem", padding: "var(--space-5)" }}>Loading...</p>
            ) : data.people.length === 0 ? (
              <p style={{ fontSize: "0.875rem", padding: "var(--space-5)" }}>Nobody matches these filters.</p>
            ) : (
              <ul style={{ listStyle: "none", margin: 0, padding: 0 }} aria-label="People">
                {data.people.map((p) => (
                  <li key={p.id} style={{ borderBottom: "1px solid var(--border-subtle)" }}>
                    <button
                      type="button"
                      onClick={() => open(p.id)}
                      aria-pressed={p.id === selectedId}
                      style={{
                        width: "100%", textAlign: "left", padding: "var(--space-3) var(--space-4)", border: "none",
                        background: p.id === selectedId ? "var(--brand-tint)" : "transparent",
                        color: "var(--text-primary)", cursor: "pointer", display: "flex", justifyContent: "space-between",
                        gap: "var(--space-3)", alignItems: "center", fontFamily: "var(--font-body)", minHeight: 44,
                      }}
                    >
                      <span style={{ minWidth: 0 }}>
                        <strong style={{ fontSize: "0.9375rem" }}>{p.name}{p.id === me?.id ? " (you)" : ""}</strong>
                        <span style={{ display: "block", fontSize: "0.8125rem", color: "var(--text-muted)" }}>
                          {p.email} · {ROLE_LABEL[p.role] ?? p.role}, {p.department}
                          {p.manager_name ? ` · reports to ${p.manager_name}` : ""}
                        </span>
                      </span>
                      <span style={{ display: "flex", gap: 6, flexWrap: "wrap", justifyContent: "flex-end", flexShrink: 0, whiteSpace: "nowrap" }}>
                        {!p.is_active && <Badge label="Deactivated" tone="neutral" />}
                        {p.is_active && p.first_sign_in_pending && (
                          <Badge label={firstPasswordExpired(p) ? "Temporary password expired" : "Hasn't signed in yet"} tone="warning" />
                        )}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Panel>

          {adding && data && (
            <Panel aria-label="Add a person" style={{ padding: "var(--space-5)" }}>
              <h2 style={{ fontSize: "1.0625rem", marginBottom: "var(--space-1)" }}>Add a person</h2>
              <p style={{ ...hintStyle, marginBottom: "var(--space-4)" }}>Fields marked * are required.</p>
              <PersonForm departments={data.departments} managers={data.managers} onCreated={onCreated} onCancel={closePanel} />
            </Panel>
          )}

          {created && <CreatedPanel created={created} onDone={() => open(created.person.id)} />}

          {selectedPerson && !adding && !created && data && (
            <Panel aria-label={`Details for ${selectedPerson.name}`} style={{ padding: "var(--space-5)" }}>
              <div style={{ display: "flex", justifyContent: "space-between", gap: "var(--space-3)", alignItems: "flex-start", marginBottom: "var(--space-4)" }}>
                <div>
                  <h2 style={{ fontSize: "1.0625rem" }}>{selectedPerson.name}</h2>
                  <p style={{ ...hintStyle, marginTop: 2 }}>
                    {selectedPerson.is_active ? "Active" : "Deactivated"} · added {formatDate(selectedPerson.created_at)}
                    {selectedPerson.first_sign_in_pending && selectedPerson.temp_password_expires_at &&
                      ` · ${firstPasswordExpired(selectedPerson) ? "temporary password expired on" : "temporary password works until"} ${formatDate(selectedPerson.temp_password_expires_at)}`}
                  </p>
                </div>
                <Button variant="ghost" onClick={closePanel}>Close</Button>
              </div>

              <PersonForm
                key={`${selectedPerson.id}-${selectedPerson.email}-${selectedPerson.role}-${selectedPerson.name}-${selectedPerson.department}-${selectedPerson.title}-${selectedPerson.manager_id ?? ""}`}
                person={selectedPerson}
                managers={data.managers}
                departments={data.departments}
                isSelf={selectedPerson.id === me?.id}
                onSaved={onSaved}
                onCancel={closePanel}
              />

              <h3 style={{ fontSize: "0.9375rem", margin: "var(--space-6) 0 var(--space-2)" }}>Account</h3>
              {selectedPerson.id === me?.id ? (
                <p style={hintStyle}>This is your own account. You can't deactivate it.</p>
              ) : (
                <div style={{ display: "flex", gap: "var(--space-3)", flexWrap: "wrap" }}>
                  {selectedPerson.is_active ? (
                    <Button variant="ghost" onClick={() => { setActionError(null); setToDeactivate(selectedPerson); }}
                      style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                      <UserX size={16} aria-hidden="true" /> Deactivate
                    </Button>
                  ) : (
                    <Button onClick={() => setActive(selectedPerson, true)} disabled={busy}
                      style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                      <UserCheck size={16} aria-hidden="true" /> {busy ? "Reactivating…" : "Reactivate"}
                    </Button>
                  )}
                </div>
              )}
              {actionError && !toDeactivate && <p role="alert" style={{ color: "var(--danger)", fontWeight: 600, fontSize: "0.875rem" }}>{actionError}</p>}
            </Panel>
          )}
        </div>

        {toDeactivate && (
          <ConfirmModal
            title={`Deactivate ${toDeactivate.name}?`}
            description={
              <>
                They are signed out everywhere straight away and can't sign in until you reactivate them. Their open
                tickets{toDeactivate.role === "hr" ? " and private cases" : ""} go back to the team queue. Nothing is deleted.
              </>
            }
            extraContent={actionError ? <p role="alert" style={{ color: "var(--danger)", fontWeight: 600, fontSize: "0.875rem", margin: 0 }}>{actionError}</p> : undefined}
            confirmLabel="Deactivate"
            confirmVariant="danger"
            busy={busy}
            onConfirm={() => setActive(toDeactivate, false)}
            onCancel={() => setToDeactivate(null)}
          />
        )}
      </div>
    </PageTransition>
  );
}

/** Shown once, right after adding someone: their temporary password. */
function CreatedPanel({ created, onDone }: { created: PersonCreated; onDone: () => void }) {
  const [copied, setCopied] = useState(false);
  const firstName = created.person.name.split(" ")[0];

  async function copy() {
    try {
      await navigator.clipboard.writeText(created.temporary_password);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  return (
    <Panel aria-label={`${created.person.name} added`} style={{ padding: "var(--space-5)" }}>
      <h2 style={{ fontSize: "1.0625rem", marginBottom: "var(--space-3)" }}>Added {created.person.name}</h2>
      <p style={{ margin: 0, fontSize: "0.875rem" }}>
        Temporary password for {firstName}:{" "}
        <code style={{ fontSize: "1rem", fontWeight: 700 }}>{created.temporary_password}</code>
      </p>
      <p style={{ margin: "var(--space-2) 0 0", fontSize: "0.875rem", color: "var(--text-muted)" }}>
        Shown only once. It works until {formatDate(created.expires_at)} (7 days), and {firstName} must choose their own
        password when they first sign in with {created.person.email}. Give it to them directly, never by email or chat.
      </p>
      <div style={{ display: "flex", gap: "var(--space-2)", marginTop: "var(--space-4)", flexWrap: "wrap" }}>
        <Button variant="ghost" onClick={copy}>{copied ? "Copied" : "Copy password"}</Button>
        <Button onClick={onDone}>Done</Button>
      </div>
    </Panel>
  );
}
