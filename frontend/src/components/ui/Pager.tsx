/** "Showing 26–50 of 340" with Previous / Next, under a long list (Tickets, Audit Log). The
 * "Showing" line is announced to screen readers when the page changes; the buttons only appear
 * when there is more than one page. */
import Button from "./Button";

type PagerProps = {
  page: number;
  pageSize: number;
  total: number;
  onPage: (page: number) => void;
  /** What the list is, for screen readers, e.g. "Ticket pages". */
  label: string;
  disabled?: boolean;
};

export default function Pager({ page, pageSize, total, onPage, label, disabled = false }: PagerProps) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const first = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const last = Math.min(total, page * pageSize);

  return (
    <nav
      aria-label={label}
      style={{
        display: "flex", alignItems: "center", justifyContent: "space-between", gap: "var(--space-3)",
        flexWrap: "wrap", padding: "var(--space-3) var(--space-4)", borderTop: "1px solid var(--border-subtle)",
      }}
    >
      <p aria-live="polite" style={{ margin: 0, fontSize: "0.8125rem", color: "var(--text-secondary)" }}>
        Showing {first}–{last} of {total}
      </p>
      {pages > 1 && (
        <div style={{ display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
          <Button variant="ghost" disabled={disabled || page <= 1} onClick={() => onPage(page - 1)}>Previous</Button>
          <span style={{ fontSize: "0.8125rem", color: "var(--text-secondary)", whiteSpace: "nowrap" }}>
            Page {page} of {pages}
          </span>
          <Button variant="ghost" disabled={disabled || page >= pages} onClick={() => onPage(page + 1)}>Next</Button>
        </div>
      )}
    </nav>
  );
}
