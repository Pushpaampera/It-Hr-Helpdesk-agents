/** Company Policies page (HR, IT support, admin). Search over the real RAG knowledge base
 * (GET /api/kb/search) with a dept filter, a "compare strategies" view
 * (GET /api/kb/compare — the lexical-vs-semantic-vs-hybrid demo the bandit picks between), and
 * an article reader (GET /api/kb/articles/{id}).
 *
 * Managing policies (backend/app/routers/policies.py): HR see and manage only HR policies, IT
 * support only IT policies, admin both (enforced on the server; for HR and IT support the
 * department is fixed, so there is no department choice). A list of the policies, Add a policy,
 * Update (add to it or replace it) and Remove, with earlier versions kept. A notification links
 * here as ?article=<id>&n=<notification id> and opens that policy. */
import { Pencil, Plus, Search, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { ApiError, apiDelete, apiGet } from "../../api/client";
import type { KbArticle, KbArticleDetail, KbResult, PolicyDept, PolicyList, PolicySummary, PolicyVersion } from "../../api/types";
import Badge from "../../components/ui/Badge";
import Button from "../../components/ui/Button";
import ConfirmModal from "../../components/ui/ConfirmModal";
import InfoBanner from "../../components/ui/InfoBanner";
import InfoTooltip from "../../components/ui/InfoTooltip";
import Panel from "../../components/ui/Panel";
import TextField from "../../components/ui/TextField";
import DashboardHeader from "../../components/dashboard/DashboardHeader";
import PolicyForm from "../../components/policies/PolicyForm";
import PageTransition from "../../design/pageTransition";
import hover from "../../design/hoverEffects.module.css";

const STRATEGIES = ["lexical_heavy", "semantic_heavy", "hybrid_rerank"] as const;
const LIST_PAGE_SIZE = 25;
const hintStyle = { fontSize: "0.8125rem", color: "var(--text-muted)" } as const;

// Visible labels only — the internal strategy id strings stay as-is for API calls/keys.
function formatStrategyName(name: string): string {
  return name
    .split("_")
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

/** "Version 3 · changed by Hannah HR on 25 Nov 2026", "Version 1 · added by Hannah HR on …",
 * or "Version 1 · original policy" (came with the app). */
function versionLine(version: number, byName: string | null | undefined, at: string): string {
  if (!byName) return `Version ${version} · original policy`;
  return `Version ${version} · ${version === 1 ? "added" : "changed"} by ${byName} on ${formatDate(at)}`;
}

type FormState = { kind: "new" } | { kind: "update"; article: KbArticle } | null;

export default function KnowledgeBase() {
  const [query, setQuery] = useState("");
  const [dept, setDept] = useState<string>("");
  const [compareMode, setCompareMode] = useState(false);
  const [results, setResults] = useState<KbResult[] | null>(null);
  const [compareResults, setCompareResults] = useState<Record<string, KbResult[]> | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedArticleId, setSelectedArticleId] = useState<string | null>(null);

  const [policyList, setPolicyList] = useState<PolicyList | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const [form, setForm] = useState<FormState>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [toRemove, setToRemove] = useState<KbArticle | null>(null);
  const [removing, setRemoving] = useState(false);
  const [removeError, setRemoveError] = useState<string | null>(null);
  const [readerKey, setReaderKey] = useState(0);

  const [searchParams, setSearchParams] = useSearchParams();
  const linkedArticle = searchParams.get("article");
  const linkTick = searchParams.get("n");

  const manageDepartments: PolicyDept[] = policyList?.manage_departments ?? [];
  // HR and IT support only ever see their own team's policies.
  const ownTeam = manageDepartments.length === 1 ? manageDepartments[0] : null;
  const categories = useMemo(() => {
    const byDept: Record<PolicyDept, string[]> = { IT: [], HR: [] };
    for (const p of policyList?.policies ?? []) {
      if (!byDept[p.dept].includes(p.category)) byDept[p.dept].push(p.category);
    }
    byDept.IT.sort();
    byDept.HR.sort();
    return byDept;
  }, [policyList]);

  function loadPolicies() {
    apiGet<PolicyList>("/kb/articles")
      .then((list) => {
        setPolicyList(list);
        setListError(null);
      })
      .catch((err) => {
        // Not staff (e.g. an employee who typed the address): just the search, no list.
        if (err instanceof ApiError && err.status === 403) return;
        setListError(err instanceof Error ? err.message : "Couldn't load the policies");
      });
  }

  useEffect(loadPolicies, []);

  useEffect(() => {
    if (ownTeam) setDept(ownTeam);
  }, [ownTeam]);

  useEffect(() => {
    if (!linkedArticle) return;
    setForm(null);
    setSelectedArticleId(linkedArticle);
    setReaderKey((k) => k + 1);
  }, [linkedArticle, linkTick]);

  function closeReader() {
    setSelectedArticleId(null);
    if (linkedArticle) setSearchParams({}, { replace: true });
  }

  async function search() {
    const q = query.trim();
    if (!q) return;
    setLoading(true);
    setError(null);
    setResults(null);
    setCompareResults(null);
    setNotice(null);
    closeReader(); // otherwise an open policy would hide the new results
    try {
      const deptQs = dept ? `&dept=${dept}` : "";
      if (compareMode) {
        const res = await apiGet<{ strategies: Record<string, KbResult[]> }>(`/kb/compare?q=${encodeURIComponent(q)}${deptQs}`);
        setCompareResults(res.strategies);
      } else {
        const res = await apiGet<{ results: KbResult[] }>(`/kb/search?q=${encodeURIComponent(q)}${deptQs}&strategy=hybrid_rerank`);
        setResults(res.results);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search failed");
    } finally {
      setLoading(false);
    }
  }

  function clearSearch() {
    setResults(null);
    setCompareResults(null);
  }

  function openPolicy(id: string) {
    setNotice(null);
    setSelectedArticleId(id);
  }

  function onSaved(saved: PolicySummary, notified: boolean) {
    const wasNew = form?.kind === "new";
    setForm(null);
    clearSearch();
    loadPolicies();
    setSelectedArticleId(saved.id);
    setReaderKey((k) => k + 1);
    setNotice(
      `${wasNew ? "Added" : "Updated"} “${saved.title}”. The assistant answers from it from now on.` +
        (notified ? " Everyone has been notified." : ""),
    );
  }

  async function confirmRemove() {
    if (!toRemove) return;
    setRemoving(true);
    setRemoveError(null);
    try {
      await apiDelete(`/kb/articles/${toRemove.id}`);
      setNotice(`Removed “${toRemove.title}”. The assistant no longer uses it.`);
      setToRemove(null);
      clearSearch();
      closeReader();
      loadPolicies();
    } catch (err) {
      setRemoveError(err instanceof Error ? err.message : "The policy couldn't be removed. Please try again.");
    } finally {
      setRemoving(false);
    }
  }

  const showingResults = Boolean(results || compareResults);

  return (
    <PageTransition routeKey="kb">
    <div>
      <DashboardHeader
        title="Company Policies"
        subtitle={manageDepartments.length > 0
          ? "Every policy the Assistant answers from. Add new ones and keep them up to date here."
          : "Search the same policies and guides the Assistant uses, and see exactly what it quotes."}
      />
      <InfoBanner id="knowledge-base">
        {manageDepartments.length > 0
          ? `You can add, update and remove ${manageDepartments.join(" and ")} policies. The assistant uses every change straight away.`
          : "Search the same articles the AI assistant uses to answer questions, so you can check what it's citing or find a policy yourself."}
      </InfoBanner>

      <div role="status" aria-live="polite">
        {notice && (
          <Panel style={{ padding: "var(--space-4) var(--space-5)", marginBottom: "var(--space-5)", borderLeft: "4px solid var(--success)" }}>
            <p style={{ margin: 0, fontSize: "0.9375rem", fontWeight: 600 }}>{notice}</p>
          </Panel>
        )}
      </div>

      {form ? (
        <PolicyForm
          key={form.kind === "update" ? form.article.id : "new"}
          departments={manageDepartments}
          categories={categories}
          article={form.kind === "update" ? form.article : undefined}
          onSaved={onSaved}
          onCancel={() => setForm(null)}
        />
      ) : (
        <>
          {manageDepartments.length > 0 && (
            <div style={{ marginBottom: "var(--space-5)" }}>
              <Button
                onClick={() => { setNotice(null); setForm({ kind: "new" }); }}
                style={{ display: "inline-flex", alignItems: "center", gap: 6 }}
              >
                <Plus size={16} aria-hidden="true" /> Add a policy
              </Button>
            </div>
          )}

          <Panel style={{ padding: "var(--space-5)", marginBottom: "var(--space-5)" }}>
            <div style={{ display: "flex", gap: "var(--space-3)", alignItems: "flex-end", flexWrap: "wrap" }}>
              <div style={{ flex: 1, minWidth: 240 }}>
                <TextField
                  label="Search query"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && search()}
                  placeholder={ownTeam === "IT" ? "e.g. VPN error 619, printer offline" : ownTeam === "HR" ? "e.g. parental leave, travel reimbursement" : "e.g. VPN error 619, parental leave policy"}
                />
              </div>
              {!ownTeam && <label style={{ fontSize: "0.8125rem", color: "var(--text-muted)" }}>
                Department
                <select
                  value={dept}
                  onChange={(e) => setDept(e.target.value)}
                  style={{ display: "block", marginTop: 4, padding: "var(--space-3)", borderRadius: "var(--radius-md)", background: "var(--bg-elevated)", border: "1px solid var(--border-subtle)", color: "var(--text-primary)" }}
                >
                  <option value="">Any</option>
                  <option value="IT">IT</option>
                  <option value="HR">HR</option>
                </select>
              </label>}
              <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: "0.8125rem", color: "var(--text-secondary)", paddingBottom: 10 }}>
                <input type="checkbox" checked={compareMode} onChange={(e) => setCompareMode(e.target.checked)} />
                Compare search strategies
                <InfoTooltip text="See how 3 different search approaches rank the same query, side by side." />
              </label>
              <Button variant="primary" onClick={search} disabled={loading || !query.trim()} style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                <Search size={14} /> Search
              </Button>
            </div>
          </Panel>

          {error && <Panel style={{ padding: "var(--space-5)", color: "var(--danger)", marginBottom: "var(--space-5)" }}>{error}</Panel>}

          {selectedArticleId && (
            <ArticleReader
              key={`${selectedArticleId}-${readerKey}`}
              articleId={selectedArticleId}
              backLabel={showingResults ? "← Back to results" : "← Back to all policies"}
              onClose={closeReader}
              isStaff={policyList !== null}
              canManage={(d) => manageDepartments.includes(d as PolicyDept)}
              onUpdate={(article) => { setNotice(null); setForm({ kind: "update", article }); }}
              onRemove={(article) => { setRemoveError(null); setToRemove(article); }}
            />
          )}

          {!selectedArticleId && showingResults && policyList && (
            <div style={{ marginBottom: "var(--space-3)" }}>
              <Button variant="ghost" onClick={clearSearch}>← Back to all policies</Button>
            </div>
          )}

          {!selectedArticleId && results && (
            <ResultsList title="Results" results={results} onSelect={openPolicy} />
          )}

          {!selectedArticleId && compareResults && (
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(240px, 100%), 1fr))", gap: "var(--space-4)" }}>
              {STRATEGIES.map((s) => (
                <div key={s}>
                  <ResultsList title={formatStrategyName(s)} results={compareResults[s] ?? []} onSelect={openPolicy} compact />
                </div>
              ))}
            </div>
          )}

          {!selectedArticleId && !showingResults && policyList && (
            <AllPolicies policies={policyList.policies} dept={dept} onSelect={openPolicy} />
          )}
          {!selectedArticleId && !showingResults && listError && !policyList && (
            <p role="alert" style={{ color: "var(--danger)", fontSize: "0.875rem" }}>{listError}</p>
          )}
        </>
      )}

      {toRemove && (
        <ConfirmModal
          title={`Remove “${toRemove.title}”?`}
          description={
            <>
              The assistant stops using this {toRemove.dept} policy straight away and it disappears from this page.
              It is kept, with its earlier versions, in case it is needed again.
            </>
          }
          extraContent={removeError ? <p role="alert" style={{ color: "var(--danger)", fontWeight: 600, fontSize: "0.875rem", margin: 0 }}>{removeError}</p> : undefined}
          confirmLabel="Remove policy"
          confirmVariant="danger"
          busy={removing}
          onConfirm={confirmRemove}
          onCancel={() => setToRemove(null)}
        />
      )}
    </div>
    </PageTransition>
  );
}

function AllPolicies({ policies, dept, onSelect }: { policies: PolicySummary[]; dept: string; onSelect: (id: string) => void }) {
  const [showAll, setShowAll] = useState(false);
  const shown = dept ? policies.filter((p) => p.dept === dept) : policies;
  const visible = showAll ? shown : shown.slice(0, LIST_PAGE_SIZE);

  return (
    <section aria-labelledby="all-policies-heading">
      <h2 id="all-policies-heading" style={{ fontSize: "0.8125rem", textTransform: "uppercase", color: "var(--text-muted)", marginBottom: "var(--space-1)" }}>
        All {dept ? `${dept} ` : ""}policies ({shown.length})
      </h2>
      <p style={{ ...hintStyle, marginBottom: "var(--space-3)" }}>Most recently changed first. Open one to read it.</p>
      {shown.length === 0 ? (
        <p style={hintStyle}>No policies yet.</p>
      ) : (
        <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: "var(--space-2)" }}>
          {visible.map((p) => (
            <li key={p.id}>
              <button
                type="button"
                onClick={() => onSelect(p.id)}
                className={`glass-panel ${hover.liftOnHover}`}
                style={{
                  width: "100%", textAlign: "left", cursor: "pointer", font: "inherit", color: "var(--text-primary)",
                  padding: "var(--space-3) var(--space-5)", display: "flex", justifyContent: "space-between",
                  alignItems: "center", gap: "var(--space-3)", flexWrap: "wrap", minHeight: 44,
                }}
              >
                <span style={{ display: "grid", gap: 2, minWidth: 0 }}>
                  <strong style={{ fontSize: "0.9375rem" }}>{p.title}</strong>
                  <span style={hintStyle}>{versionLine(p.version, p.updated_by_name, p.updated_at)}</span>
                </span>
                <span style={{ display: "flex", gap: "var(--space-2)", flexWrap: "wrap" }}>
                  <Badge label={p.dept} tone={p.dept === "IT" ? "info" : "success"} />
                  <Badge label={p.category} tone="neutral" />
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {!showAll && shown.length > LIST_PAGE_SIZE && (
        <div style={{ marginTop: "var(--space-3)" }}>
          <Button variant="ghost" onClick={() => setShowAll(true)}>Show all {shown.length} policies</Button>
        </div>
      )}
    </section>
  );
}

function ResultsList({
  title, results, onSelect, compact,
}: {
  title: string; results: KbResult[]; onSelect: (id: string) => void; compact?: boolean;
}) {
  return (
    <div>
      <h2 style={{ fontSize: "0.8125rem", textTransform: "uppercase", color: "var(--text-muted)", marginBottom: "var(--space-3)" }}>{title}</h2>
      {results.length === 0 ? (
        <p style={{ fontSize: "0.8125rem", color: "var(--text-muted)" }}>No results.</p>
      ) : (
        <div style={{ display: "grid", gap: "var(--space-3)" }}>
          {results.map((r) => (
            <Panel
              key={r.chunk_id}
              onClick={() => onSelect(r.article_id)}
              className={hover.liftOnHover}
              style={{ padding: compact ? "var(--space-3) var(--space-4)" : "var(--space-4) var(--space-5)", cursor: "pointer" }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: "var(--space-3)", marginBottom: 6 }}>
                <strong style={{ fontSize: compact ? 13 : 14 }}>{r.title}</strong>
                <Badge label={r.dept} tone={r.dept === "IT" ? "info" : "success"} />
              </div>
              <p style={{ fontSize: "0.8125rem", color: "var(--text-secondary)", marginBottom: 6, display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden" }}>
                {r.text}
              </p>
              <p style={{ fontSize: "0.8125rem", color: "var(--text-muted)", fontFamily: "var(--font-mono)" }}>match strength {r.score.toFixed(3)}</p>
            </Panel>
          ))}
        </div>
      )}
    </div>
  );
}

function ArticleReader({
  articleId, backLabel, onClose, isStaff, canManage, onUpdate, onRemove,
}: {
  articleId: string;
  backLabel: string;
  onClose: () => void;
  isStaff: boolean;
  canManage: (dept: string) => boolean;
  onUpdate: (article: KbArticle) => void;
  onRemove: (article: KbArticle) => void;
}) {
  const [detail, setDetail] = useState<KbArticleDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setDetail(null);
    apiGet<KbArticleDetail>(`/kb/articles/${articleId}`)
      .then(setDetail)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load article"));
  }, [articleId]);

  const article = detail?.article;
  const editable = article ? canManage(article.dept) : false;

  return (
    <Panel style={{ padding: "var(--space-5)" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "var(--space-3)", flexWrap: "wrap", marginBottom: "var(--space-4)" }}>
        <h2 style={{ fontSize: "1.125rem" }}>{article?.title ?? (error ? "Policy not available" : "Loading...")}</h2>
        <button onClick={onClose} style={{ background: "none", border: "1px solid var(--border-strong)", borderRadius: "var(--radius-md)", color: "var(--text-primary)", cursor: "pointer", fontSize: "0.875rem", fontWeight: 600, minHeight: 44, padding: "0 var(--space-4)" }}>
          {backLabel}
        </button>
      </div>
      {error && <p style={{ color: "var(--danger)", fontSize: "0.8125rem" }}>{error === "Article not found" ? "This policy has been removed or doesn't exist." : error}</p>}
      {article && (
        <>
          <div style={{ display: "flex", gap: "var(--space-2)", flexWrap: "wrap", marginBottom: "var(--space-4)" }}>
            <Badge label={article.dept} tone={article.dept === "IT" ? "info" : "success"} />
            <Badge label={article.category} tone="neutral" />
            {article.error_codes && article.error_codes.length > 0 && (
              <Badge label={article.error_codes.join(", ")} tone="warning" />
            )}
          </div>
          {editable && (
            <div style={{ display: "flex", gap: "var(--space-3)", flexWrap: "wrap", marginBottom: "var(--space-4)" }}>
              <Button onClick={() => onUpdate(article)} style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                <Pencil size={16} aria-hidden="true" /> Update policy
              </Button>
              <Button variant="ghost" onClick={() => onRemove(article)} style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                <Trash2 size={16} aria-hidden="true" /> Remove
              </Button>
            </div>
          )}
          <div style={{ fontSize: "0.875rem", lineHeight: 1.7, whiteSpace: "pre-wrap" }}>{article.body}</div>
          <p style={{ fontSize: "0.8125rem", color: "var(--text-muted)", marginTop: "var(--space-4)" }}>
            Source: {article.source_name} · {versionLine(article.version, article.updated_by_name, article.updated_at)}
          </p>
          {isStaff && article.version > 1 && <EarlierVersions articleId={article.id} currentTitle={article.title} />}
        </>
      )}
    </Panel>
  );
}

/** Earlier versions of a policy, loaded the first time the section is opened. */
function EarlierVersions({ articleId, currentTitle }: { articleId: string; currentTitle: string }) {
  const [versions, setVersions] = useState<PolicyVersion[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  function load() {
    if (versions || error) return;
    apiGet<{ versions: PolicyVersion[] }>(`/kb/articles/${articleId}/versions`)
      .then((res) => setVersions(res.versions))
      .catch((err) => setError(err instanceof Error ? err.message : "Couldn't load earlier versions"));
  }

  return (
    <details onToggle={(e) => (e.currentTarget as HTMLDetailsElement).open && load()} style={{ marginTop: "var(--space-4)" }}>
      <summary style={{ cursor: "pointer", fontWeight: 600, fontSize: "0.9375rem", minHeight: 44, display: "flex", alignItems: "center" }}>
        Earlier versions
      </summary>
      {!versions && !error && <p style={hintStyle}>Loading…</p>}
      {error && <p role="alert" style={{ color: "var(--danger)", fontSize: "0.875rem" }}>{error}</p>}
      {versions && versions.length === 0 && <p style={hintStyle}>No earlier versions.</p>}
      {versions && versions.length > 0 && (
        <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: "var(--space-2)" }}>
          {versions.map((v) => (
            <li key={v.version}>
              <details style={{ border: "1px solid var(--border-subtle)", borderRadius: "var(--radius-md)", padding: "var(--space-2) var(--space-4)" }}>
                <summary style={{ cursor: "pointer", fontSize: "0.875rem", minHeight: 40, display: "flex", alignItems: "center" }}>
                  {versionLine(v.version, v.written_by_name, v.written_at)}
                  {v.title !== currentTitle ? ` · was called “${v.title}”` : ""}
                </summary>
                <div style={{ fontSize: "0.875rem", lineHeight: 1.7, whiteSpace: "pre-wrap", paddingTop: "var(--space-2)" }}>{v.body}</div>
              </details>
            </li>
          ))}
        </ul>
      )}
    </details>
  );
}
