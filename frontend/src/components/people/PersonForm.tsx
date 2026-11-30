/** Add a person, or edit one, on the People page (admin). The server checks everything again
 * (unique email, no changing your own role, ...); this form only helps fill it in correctly. */
import { useId, useState } from "react";
import type { FormEvent } from "react";

import { apiPatch, apiPost } from "../../api/client";
import type { ManagedPerson, PersonChanged, PersonCreated, Role } from "../../api/types";
import Button from "../ui/Button";
import TextField from "../ui/TextField";

const fieldStyle = {
  fontFamily: "var(--font-body)", fontSize: "1rem", minHeight: 44, padding: "var(--space-2) var(--space-4)",
  borderRadius: "var(--radius-md)", background: "var(--bg-elevated)", border: "2px solid var(--border-strong)",
  color: "var(--text-primary)",
} as const;
const labelStyle = { fontSize: "0.875rem", fontWeight: 600, color: "var(--text-primary)" } as const;
const hintStyle = { fontSize: "0.8125rem", color: "var(--text-muted)" } as const;
const errorStyle = { color: "var(--danger)", fontWeight: 600, fontSize: "0.875rem" } as const;

export const ROLE_OPTIONS: { value: Role; label: string; hint: string }[] = [
  { value: "employee", label: "Employee", hint: "Uses the assistant, raises tickets and HR cases." },
  { value: "manager", label: "Manager", hint: "Like an employee, and approves access requests from the people who report to them. Sees who in their team is away." },
  { value: "it_support", label: "IT support", hint: "Works IT tickets (including forgotten passwords), manages IT policies." },
  { value: "hr", label: "HR", hint: "Approves leave, works HR tickets and private cases, manages HR policies." },
  { value: "admin", label: "Admin", hint: "Everything, including People, approvals and the AI tools." },
];
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

// manager_id: who they report to ("" = nobody, so an admin decides their access requests).
type Fields = { name: string; email: string; role: Role | ""; department: string; title: string; manager_id: string };
type Errors = Partial<Record<keyof Fields, string>>;

type PersonFormProps = {
  /** Present when editing; absent when adding a new person. */
  person?: ManagedPerson;
  departments: string[];
  /** The active managers, for "Reports to". */
  managers: { id: string; name: string }[];
  /** Editing your own account: your role can't be changed. */
  isSelf?: boolean;
  onCreated?: (created: PersonCreated) => void;
  onSaved?: (changed: PersonChanged) => void;
  onCancel: () => void;
};

function errorMessage(err: unknown, fallback: string): string {
  return err instanceof Error && typeof err.message === "string" && err.message ? err.message : fallback;
}

export default function PersonForm({ person, departments, managers, isSelf = false, onCreated, onSaved, onCancel }: PersonFormProps) {
  const ids = useId();
  const initial: Fields = {
    name: person?.name ?? "", email: person?.email ?? "", role: person?.role ?? "",
    department: person?.department ?? "", title: person?.title ?? "", manager_id: person?.manager_id ?? "",
  };
  const [fields, setFields] = useState<Fields>(initial);
  const [errors, setErrors] = useState<Errors>({});
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  const set = (key: keyof Fields) => (value: string) => {
    setFields((f) => ({ ...f, [key]: value }));
    setErrors((e) => ({ ...e, [key]: undefined }));
  };
  const changed = (Object.keys(fields) as (keyof Fields)[]).filter((k) => fields[k].trim() !== initial[k].trim());

  function validate(): Errors {
    const found: Errors = {};
    if (fields.name.trim().length < 2) found.name = "Enter their full name.";
    if (!EMAIL_RE.test(fields.email.trim())) found.email = "Enter their work email, like name@company.com.";
    if (!fields.role) found.role = "Choose what they do.";
    if (fields.department.trim().length < 2) found.department = "Choose a department or type a new one.";
    return found;
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    const found = validate();
    setErrors(found);
    setSaveError(null);
    if (Object.values(found).some(Boolean)) return;
    setSaving(true);
    try {
      if (person) {
        const body: Record<string, string | null> = {};
        for (const key of changed) body[key] = fields[key].trim();
        if ("manager_id" in body) body.manager_id = fields.manager_id || null;
        onSaved?.(await apiPatch<PersonChanged>(`/admin/users/${person.id}`, body));
      } else {
        onCreated?.(await apiPost<PersonCreated>("/admin/users", {
          name: fields.name.trim(), email: fields.email.trim(), role: fields.role, department: fields.department.trim(),
          title: fields.title.trim(), manager_id: fields.manager_id || null,
        }));
      }
    } catch (err) {
      setSaveError(errorMessage(err, "The changes couldn't be saved. Please try again."));
    } finally {
      setSaving(false);
    }
  }

  const fieldError = (key: keyof Fields) =>
    errors[key] ? <span id={`${ids}-${key}-error`} role="alert" style={errorStyle}>{errors[key]}</span> : null;
  const roleHint = ROLE_OPTIONS.find((r) => r.value === fields.role)?.hint;
  const roleChanged = Boolean(person && fields.role && fields.role !== person.role);
  // Nobody reports to themselves. Someone they report to who is no longer a manager stays listed,
  // marked, so the form shows the truth until it is changed.
  const reportOptions = managers.filter((m) => m.id !== person?.id);
  const currentManagerGone = Boolean(person?.manager_id && !managers.some((m) => m.id === person.manager_id));
  if (currentManagerGone && person?.manager_id) {
    reportOptions.push({ id: person.manager_id, name: `${person.manager_name ?? "Someone"} (no longer a manager)` });
  }

  return (
    <form onSubmit={save} noValidate style={{ display: "grid", gap: "var(--space-4)" }}>
      <TextField label="Full name *" value={fields.name} onChange={(e) => set("name")(e.target.value)} maxLength={120}
        error={errors.name} autoComplete="off" />
      <TextField label="Work email *" type="email" value={fields.email} onChange={(e) => set("email")(e.target.value)}
        maxLength={200} error={errors.email} autoComplete="off" placeholder="name@company.com" />

      <div style={{ display: "grid", gap: "var(--space-2)" }}>
        <label htmlFor={`${ids}-role`} style={labelStyle}>Role *</label>
        <select
          id={`${ids}-role`}
          value={fields.role}
          onChange={(e) => set("role")(e.target.value)}
          disabled={isSelf}
          aria-invalid={errors.role ? true : undefined}
          aria-describedby={errors.role ? `${ids}-role-error` : `${ids}-role-hint`}
          style={fieldStyle}
        >
          {!person && <option value="">Choose one…</option>}
          {ROLE_OPTIONS.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
        </select>
        <span id={`${ids}-role-hint`} style={hintStyle}>
          {isSelf ? "You can't change your own role. Ask another admin." : roleHint ?? "What they can see and do in HelpDesk."}
        </span>
        {roleChanged && (person?.role === "it_support" || person?.role === "hr") && fields.role !== "admin" && (
          <span style={{ fontSize: "0.875rem" }}>Their open tickets{person?.role === "hr" ? " and private cases" : ""} will go back to the team queue.</span>
        )}
        {roleChanged && person?.role === "manager" && (
          <span style={{ fontSize: "0.875rem" }}>Access requests waiting on them will go to an admin.</span>
        )}
        {fieldError("role")}
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(200px, 100%), 1fr))", gap: "var(--space-4)" }}>
        <div style={{ display: "grid", gap: "var(--space-2)", alignContent: "start", minWidth: 0 }}>
          <label htmlFor={`${ids}-department`} style={labelStyle}>Department *</label>
          <input
            id={`${ids}-department`}
            list={`${ids}-department-options`}
            value={fields.department}
            onChange={(e) => set("department")(e.target.value)}
            maxLength={80}
            autoComplete="off"
            aria-invalid={errors.department ? true : undefined}
            aria-describedby={errors.department ? `${ids}-department-error` : undefined}
            style={{ ...fieldStyle, width: "100%", minWidth: 0, boxSizing: "border-box" }}
          />
          <datalist id={`${ids}-department-options`}>
            {departments.map((d) => <option key={d} value={d} />)}
          </datalist>
          {fieldError("department")}
        </div>
        <TextField label="Job title" value={fields.title} onChange={(e) => set("title")(e.target.value)} maxLength={120} autoComplete="off" />
      </div>

      <div style={{ display: "grid", gap: "var(--space-2)" }}>
        <label htmlFor={`${ids}-manager`} style={labelStyle}>Reports to</label>
        <select
          id={`${ids}-manager`}
          value={fields.manager_id}
          onChange={(e) => set("manager_id")(e.target.value)}
          aria-describedby={`${ids}-manager-hint`}
          style={fieldStyle}
        >
          <option value="">No manager</option>
          {reportOptions.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
        </select>
        <span id={`${ids}-manager-hint`} style={hintStyle}>
          {fields.manager_id
            ? currentManagerGone
              ? `${person?.manager_name} is no longer a manager, so an admin decides their access requests. Choose a new manager.`
              : "Their access requests go to this manager. Leave, pay and HR matters stay with HR."
            : managers.length === 0
              ? "No managers yet. Give someone the Manager role first. Until then an admin decides access requests."
              : "With no manager, an admin decides their access requests."}
        </span>
      </div>

      {saveError && <p role="alert" style={{ ...errorStyle, margin: 0 }}>{saveError}</p>}
      <div style={{ display: "flex", gap: "var(--space-3)", flexWrap: "wrap" }}>
        <Button type="submit" disabled={saving || (Boolean(person) && changed.length === 0)}>
          {saving ? "Saving…" : person ? "Save changes" : "Add person"}
        </Button>
        <Button variant="ghost" onClick={onCancel} disabled={saving}>Cancel</Button>
      </div>
    </form>
  );
}
