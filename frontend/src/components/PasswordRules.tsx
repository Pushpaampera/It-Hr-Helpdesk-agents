/** The new-password rules (the same as the backend's app/security.py password_problem), listed
 * as text so "met / not met" is said in words, not only shown with an icon. Used by "Choose a new
 * password" and "Forgot password?". */
import { Check, Circle } from "lucide-react";

export const PASSWORD_RULES: { label: string; test: (p: string) => boolean }[] = [
  { label: "At least 8 characters", test: (p) => p.length >= 8 },
  { label: "An upper-case letter", test: (p) => /[A-Z]/.test(p) },
  { label: "A lower-case letter", test: (p) => /[a-z]/.test(p) },
  { label: "A number", test: (p) => /\d/.test(p) },
];

export const meetsPasswordRules = (p: string) => PASSWORD_RULES.every((r) => r.test(p));

export default function PasswordRules({ id, password }: { id: string; password: string }) {
  return (
    <ul
      id={id}
      aria-label="Password rules"
      style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: 4, fontSize: "0.875rem" }}
    >
      {PASSWORD_RULES.map((rule) => {
        const met = rule.test(password);
        return (
          <li
            key={rule.label}
            style={{ display: "flex", alignItems: "center", gap: 6, color: met ? "var(--text-primary)" : "var(--text-muted)" }}
          >
            {met ? <Check size={16} color="var(--accent-primary)" aria-hidden="true" /> : <Circle size={14} aria-hidden="true" />}
            {rule.label}
            <span className="sr-only">{met ? " (done)" : " (not yet)"}</span>
          </li>
        );
      })}
    </ul>
  );
}
