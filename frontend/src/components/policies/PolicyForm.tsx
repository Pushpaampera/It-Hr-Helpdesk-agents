/** Add a new company policy, or update an existing one (Company Policies page).
 *
 * The text can be typed or pasted, or read from an uploaded file (PDF, Word .docx, .txt, .md).
 * An upload only fills the text box: the person checks the text and then presses Save, so a
 * badly scanned file never goes to the assistant unseen. The server decides who may save what
 * (HR: HR policies, IT support: IT policies, admin: both); this form only offers what applies. */
import { Upload } from "lucide-react";
import { useId, useRef, useState } from "react";
import type { FormEvent } from "react";

import { apiPost, apiPut, apiUpload } from "../../api/client";
import type { ExtractedPolicyText, KbArticle, PolicyDept, PolicySummary } from "../../api/types";
import Button from "../ui/Button";
import Panel from "../ui/Panel";
import TextField from "../ui/TextField";

const fieldStyle = {
  fontFamily: "var(--font-body)", fontSize: "1rem", minHeight: 44, padding: "var(--space-2) var(--space-4)",
  borderRadius: "var(--radius-md)", background: "var(--bg-elevated)", border: "2px solid var(--border-strong)",
  color: "var(--text-primary)",
} as const;
const labelStyle = { fontSize: "0.875rem", fontWeight: 600, color: "var(--text-primary)" } as const;
const hintStyle = { fontSize: "0.8125rem", color: "var(--text-muted)" } as const;
const errorStyle = { color: "var(--danger)", fontWeight: 600, fontSize: "0.875rem" } as const;

const ACCEPTED_FILES = ".pdf,.docx,.txt,.md";
const MAX_TEXT_CHARS = 100_000;
const DEPT_LABEL: Record<PolicyDept, string> = { IT: "IT", HR: "HR" };

type Mode = "append" | "replace";
type Errors = Partial<Record<"dept" | "title" | "category" | "text", string>>;

type PolicyFormProps = {
  /** Departments this person may change (from the server). */
  departments: PolicyDept[];
  /** Existing category names per department, offered as suggestions. */
  categories: Record<PolicyDept, string[]>;
  /** Present when updating an existing policy; absent when adding a new one. */
  article?: KbArticle;
  onSaved: (saved: PolicySummary, notified: boolean) => void;
  onCancel: () => void;
};

function errorMessage(err: unknown, fallback: string): string {
  return err instanceof Error && typeof err.message === "string" && err.message ? err.message : fallback;
}

function wordCount(text: string): number {
  return text.trim() ? text.trim().split(/\s+/).length : 0;
}

export default function PolicyForm({ departments, categories, article, onSaved, onCancel }: PolicyFormProps) {
  const isUpdate = Boolean(article);
  const ids = useId();
  const fileInput = useRef<HTMLInputElement>(null);

  const [mode, setMode] = useState<Mode>("append");
  const [dept, setDept] = useState<PolicyDept | "">(
    (article?.dept as PolicyDept | undefined) ?? (departments.length === 1 ? departments[0] : ""),
  );
  const [title, setTitle] = useState(article?.title ?? "");
  const [category, setCategory] = useState(article?.category ?? "");
  const [text, setText] = useState("");
  const [fileName, setFileName] = useState<string | null>(null);
  const [notifyEveryone, setNotifyEveryone] = useState(true);
  const [errors, setErrors] = useState<Errors>({});
  const [reading, setReading] = useState(false);
  const [fileNote, setFileNote] = useState<string | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  const showTitleAndCategory = !isUpdate || mode === "replace";
  const today = new Date().toLocaleDateString("en-GB", { day: "2-digit", month: "long", year: "numeric" });

  function chooseMode(next: Mode) {
    setMode(next);
    setErrors({});
    // Replacing starts from the current text so a small correction is easy; adding starts empty.
    if (next === "replace" && !text.trim() && article) setText(article.body);
    if (next === "append" && article && text === article.body) setText("");
  }

  async function readFile(file: File) {
    setFileError(null);
    setFileNote(null);
    setReading(true);
    try {
      const res = await apiUpload<ExtractedPolicyText>("/kb/extract-text", file);
      setText(res.text);
      setFileName(res.file_name);
      if (!isUpdate && !title.trim()) setTitle(res.suggested_title);
      setErrors((e) => ({ ...e, text: undefined }));
      setFileNote(`Read ${wordCount(res.text).toLocaleString()} words from “${res.file_name}”. Check the text below before saving.`);
    } catch (err) {
      setFileError(errorMessage(err, "That file couldn't be read. Please try another file, or paste the text instead."));
    } finally {
      setReading(false);
      if (fileInput.current) fileInput.current.value = "";
    }
  }

  function validate(): Errors {
    const found: Errors = {};
    if (!isUpdate && !dept) found.dept = "Choose the department this policy belongs to.";
    if (showTitleAndCategory && title.trim().length < 3) found.title = "Give the policy a title (at least 3 characters).";
    if (showTitleAndCategory && category.trim().length < 2) found.category = "Choose a category or type a new one.";
    if (text.trim().length < 20) found.text = "Add the policy text (at least a sentence or two), or upload a file.";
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
      const saved = article
        ? await apiPut<PolicySummary>(`/kb/articles/${article.id}`, {
            mode,
            text: text.trim(),
            ...(mode === "replace" ? { title: title.trim(), category: category.trim() } : {}),
            source_name: fileName,
            notify_everyone: notifyEveryone,
          })
        : await apiPost<PolicySummary>("/kb/articles", {
            dept, title: title.trim(), category: category.trim(), body: text.trim(),
            source_name: fileName, notify_everyone: notifyEveryone,
          });
      onSaved(saved, notifyEveryone);
    } catch (err) {
      setSaveError(errorMessage(err, "The policy couldn't be saved. Please try again."));
      setSaving(false);
    }
  }

  const categoryOptions = dept ? categories[dept] ?? [] : [];
  const fieldError = (key: keyof Errors) =>
    errors[key] ? <span id={`${ids}-${key}-error`} role="alert" style={errorStyle}>{errors[key]}</span> : null;

  return (
    <Panel style={{ padding: "var(--space-5)" }}>
      <h2 style={{ fontSize: "1.125rem", marginBottom: "var(--space-1)" }}>
        {article ? `Update “${article.title}”` : "Add a policy"}
      </h2>
      <p style={{ ...hintStyle, marginBottom: "var(--space-4)" }}>
        Fields marked * are required. Once you save, the assistant answers from this policy straight away.
      </p>

      <form onSubmit={save} noValidate style={{ display: "grid", gap: "var(--space-4)" }}>
        {isUpdate && (
          <fieldset style={{ border: "none", padding: 0, margin: 0, display: "grid", gap: "var(--space-3)" }}>
            <legend style={{ ...labelStyle, marginBottom: "var(--space-2)" }}>How do you want to update it?</legend>
            <RadioRow
              id={`${ids}-append`} name={`${ids}-mode`} checked={mode === "append"} onChange={() => chooseMode("append")}
              label="Add to the existing policy"
              hint={`Your text is added at the end under the heading “Update (${today})”. Everything already in the policy stays.`}
            />
            <RadioRow
              id={`${ids}-replace`} name={`${ids}-mode`} checked={mode === "replace"} onChange={() => chooseMode("replace")}
              label="Replace the whole text"
              hint="Your text becomes the whole policy. The current version is kept under “Earlier versions”."
            />
          </fieldset>
        )}

        {!isUpdate && (departments.length > 1 ? (
          <div style={{ display: "grid", gap: "var(--space-2)" }}>
            <label htmlFor={`${ids}-dept`} style={labelStyle}>Department *</label>
            <select
              id={`${ids}-dept`}
              value={dept}
              onChange={(e) => { setDept(e.target.value as PolicyDept | ""); setErrors((x) => ({ ...x, dept: undefined })); }}
              aria-invalid={errors.dept ? true : undefined}
              aria-describedby={errors.dept ? `${ids}-dept-error` : undefined}
              style={fieldStyle}
            >
              <option value="">Choose one…</option>
              {departments.map((d) => <option key={d} value={d}>{DEPT_LABEL[d]}</option>)}
            </select>
            {fieldError("dept")}
          </div>
        ) : (
          <p style={{ fontSize: "0.9375rem", margin: 0 }}>
            <strong>Department:</strong> {dept ? DEPT_LABEL[dept] : "—"}
          </p>
        ))}

        {showTitleAndCategory && (
          <>
            <TextField
              label="Title *" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200}
              error={errors.title} placeholder="For example: Work From Home Policy 2027"
            />
            <div style={{ display: "grid", gap: "var(--space-2)" }}>
              <label htmlFor={`${ids}-category`} style={labelStyle}>Category *</label>
              <span id={`${ids}-category-hint`} style={hintStyle}>Pick one from the list or type a new one.</span>
              <input
                id={`${ids}-category`}
                list={`${ids}-category-options`}
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                maxLength={80}
                autoComplete="off"
                aria-invalid={errors.category ? true : undefined}
                aria-describedby={errors.category ? `${ids}-category-error` : `${ids}-category-hint`}
                style={fieldStyle}
              />
              <datalist id={`${ids}-category-options`}>
                {categoryOptions.map((c) => <option key={c} value={c} />)}
              </datalist>
              {fieldError("category")}
            </div>
          </>
        )}

        <div style={{ display: "grid", gap: "var(--space-2)" }}>
          <label htmlFor={`${ids}-text`} style={labelStyle}>
            {isUpdate && mode === "append" ? "What to add *" : "Policy text *"}
          </label>
          <span id={`${ids}-text-hint`} style={hintStyle}>
            Type or paste the text, or upload a PDF, Word (.docx), .txt or .md file (up to 10 MB). To split it into
            sections, start a line with “## ” followed by the section name.
          </span>
          <div style={{ display: "flex", alignItems: "center", gap: "var(--space-3)", flexWrap: "wrap" }}>
            <Button
              variant="ghost"
              onClick={() => fileInput.current?.click()}
              disabled={reading || saving}
              style={{ display: "inline-flex", alignItems: "center", gap: 6 }}
            >
              <Upload size={16} aria-hidden="true" /> {reading ? "Reading the file…" : "Upload a file"}
            </Button>
            <input
              ref={fileInput}
              type="file"
              accept={ACCEPTED_FILES}
              onChange={(e) => { const f = e.target.files?.[0]; if (f) void readFile(f); }}
              style={{ display: "none" }}
              tabIndex={-1}
              aria-hidden="true"
            />
            {fileName && !fileError && <span style={hintStyle}>From file: {fileName}</span>}
          </div>
          <div aria-live="polite">
            {fileNote && <p style={{ fontSize: "0.875rem", margin: 0 }}>{fileNote}</p>}
          </div>
          {fileError && <p role="alert" style={{ ...errorStyle, margin: 0 }}>{fileError}</p>}
          <textarea
            id={`${ids}-text`}
            value={text}
            onChange={(e) => setText(e.target.value)}
            rows={14}
            maxLength={MAX_TEXT_CHARS}
            aria-invalid={errors.text ? true : undefined}
            aria-describedby={errors.text ? `${ids}-text-error` : `${ids}-text-hint`}
            style={{ ...fieldStyle, minHeight: 240, padding: "var(--space-3) var(--space-4)", resize: "vertical", lineHeight: 1.6 }}
          />
          {fieldError("text")}
        </div>

        <div style={{ display: "flex", gap: "var(--space-3)", alignItems: "flex-start" }}>
          <input
            id={`${ids}-notify`}
            type="checkbox"
            checked={notifyEveryone}
            onChange={(e) => setNotifyEveryone(e.target.checked)}
            aria-describedby={`${ids}-notify-hint`}
            style={{ width: 22, height: 22, marginTop: 2, accentColor: "var(--accent-primary)", flexShrink: 0 }}
          />
          <div style={{ display: "grid", gap: 2 }}>
            <label htmlFor={`${ids}-notify`} style={labelStyle}>Let everyone know</label>
            <span id={`${ids}-notify-hint`} style={hintStyle}>
              Everyone gets a notification in the bell. The assistant uses the new text either way.
            </span>
          </div>
        </div>

        {saveError && <p role="alert" style={{ ...errorStyle, margin: 0 }}>{saveError}</p>}
        <div style={{ display: "flex", gap: "var(--space-3)", flexWrap: "wrap" }}>
          <Button type="submit" disabled={saving || reading}>
            {saving ? "Saving…" : article ? "Save update" : "Save policy"}
          </Button>
          <Button variant="ghost" onClick={onCancel} disabled={saving}>Cancel</Button>
        </div>
      </form>
    </Panel>
  );
}

function RadioRow({ id, name, checked, onChange, label, hint }: {
  id: string; name: string; checked: boolean; onChange: () => void; label: string; hint: string;
}) {
  return (
    <div style={{ display: "flex", gap: "var(--space-3)", alignItems: "flex-start" }}>
      <input
        id={id}
        type="radio"
        name={name}
        checked={checked}
        onChange={onChange}
        aria-describedby={`${id}-hint`}
        style={{ width: 22, height: 22, marginTop: 2, accentColor: "var(--accent-primary)", flexShrink: 0 }}
      />
      <div style={{ display: "grid", gap: 2 }}>
        <label htmlFor={id} style={labelStyle}>{label}</label>
        <span id={`${id}-hint`} style={hintStyle}>{hint}</span>
      </div>
    </div>
  );
}
