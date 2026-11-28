/** "Forgot password?" (from the sign-in page): reset the HelpDesk password without signing in.
 *
 *   1. Email   -> POST /api/auth/forgot-password: a 6-digit code goes to the WORK email.
 *   2. Code    -> POST /api/auth/forgot-password/reset: the code + a new password.
 *   3. Done    -> back to sign in with the new password.
 *   "Can't open your email?" -> POST /api/auth/forgot-password/it-help: an IT support ticket.
 *
 * The replies never say whether the email has an account (backend/app/routers/forgot_password.py).
 * Other passwords (Outlook, Teams, Windows, Git...) aren't reset here: the assistant raises an IT
 * ticket for those.
 *
 * Accessibility: every field is labelled, the rules are said in words, results and errors are
 * announced, and focus moves to each new step's heading. */
import { motion } from "framer-motion";
import { ArrowLeft, KeyRound, LifeBuoy, Mail } from "lucide-react";
import type { FormEvent } from "react";
import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { apiPost } from "../api/client";
import type { ForgotPasswordReply } from "../api/types";
import AccessibilityPanel from "../components/AccessibilityPanel";
import PasswordRules, { meetsPasswordRules } from "../components/PasswordRules";
import SkipLink from "../components/SkipLink";
import Button from "../components/ui/Button";
import Logo from "../components/ui/Logo";
import Panel from "../components/ui/Panel";
import TextField from "../components/ui/TextField";
import { fadeUp } from "../design/motion";
import { useUIStore } from "../store/uiStore";

type Step = "email" | "code" | "done";
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

function message(err: unknown, fallback: string): string {
  return err instanceof Error && typeof err.message === "string" && err.message ? err.message : fallback;
}

const linkButton: React.CSSProperties = {
  background: "none", border: "none", padding: "var(--space-2) 0", minHeight: 44, cursor: "pointer",
  color: "var(--accent-primary)", fontFamily: "var(--font-body)", fontSize: "0.875rem", fontWeight: 600,
  textDecoration: "underline", textAlign: "left", display: "inline-flex", alignItems: "center", gap: 6,
};

export default function ForgotPassword() {
  const navigate = useNavigate();
  const location = useLocation();
  const reduceMotion = useUIStore((s) => s.reduceMotion);

  const [step, setStep] = useState<Step>("email");
  const [email, setEmail] = useState(((location.state as { email?: string } | null)?.email ?? "").trim());
  const [code, setCode] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [askedIt, setAskedIt] = useState(false);
  const headingRef = useRef<HTMLHeadingElement>(null);

  // Each new step: move focus to its heading, so screen readers start there.
  useEffect(() => {
    if (step !== "email") headingRef.current?.focus();
  }, [step]);

  function checkEmail(): string | null {
    const clean = email.trim();
    if (!EMAIL_RE.test(clean)) {
      setError("Please type your work email address, like name@company.com.");
      return null;
    }
    return clean;
  }

  async function sendCode(e?: FormEvent) {
    e?.preventDefault();
    setError(null);
    const clean = checkEmail();
    if (!clean) return;
    setBusy(true);
    try {
      const res = await apiPost<ForgotPasswordReply>("/auth/forgot-password", { email: clean });
      setNotice(res.message);
      setCode("");
      setStep("code");
    } catch (err) {
      setError(message(err, "That didn't work. Please try again."));
    } finally {
      setBusy(false);
    }
  }

  async function askIt() {
    setError(null);
    const clean = checkEmail();
    if (!clean) return;
    setBusy(true);
    try {
      const res = await apiPost<ForgotPasswordReply>("/auth/forgot-password/it-help", { email: clean });
      setNotice(res.message);
      setAskedIt(true);
    } catch (err) {
      setError(message(err, "That didn't work. Please try again."));
    } finally {
      setBusy(false);
    }
  }

  async function reset(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (code.replace(/\D/g, "").length !== 6) {
      setError("The code is 6 digits, for example 482913.");
      return;
    }
    if (!meetsPasswordRules(next)) {
      setError("Your new password doesn't meet all the rules yet.");
      return;
    }
    if (next !== confirm) {
      setError("The two new passwords don't match.");
      return;
    }
    setBusy(true);
    try {
      await apiPost("/auth/forgot-password/reset", { email: email.trim(), code, new_password: next });
      setNotice(null);
      setStep("done");
    } catch (err) {
      setError(message(err, "That didn't work. Please try again."));
    } finally {
      setBusy(false);
    }
  }

  const status = notice && (
    <p role="status" style={{ fontSize: "0.875rem", margin: 0, padding: "var(--space-3)", borderRadius: "var(--radius-md)",
      background: "var(--bg-elevated)", border: "1px solid var(--border-subtle)", borderLeft: "4px solid var(--accent-primary)" }}>
      {notice}
    </p>
  );
  const problem = error && (
    <p role="alert" style={{ color: "var(--danger)", fontSize: "0.875rem", fontWeight: 600, margin: 0 }}>{error}</p>
  );
  const itHelp = (
    <div style={{ borderTop: "1px solid var(--border-subtle)", paddingTop: "var(--space-3)" }}>
      {askedIt ? (
        <p style={{ fontSize: "0.875rem", margin: 0, color: "var(--text-secondary)" }}>
          IT support has been asked to help. They'll contact you, so you can close this page.
        </p>
      ) : (
        <>
          <p style={{ fontSize: "0.875rem", margin: 0, color: "var(--text-secondary)" }}>Can't open your work email to get the code?</p>
          <button type="button" style={linkButton} onClick={askIt} disabled={busy}>
            <LifeBuoy size={16} aria-hidden="true" /> Ask IT support to help me sign in
          </button>
        </>
      )}
    </div>
  );

  const content = (
    <Panel style={{ padding: "var(--space-6)", maxWidth: 440, width: "100%" }}>
      {step === "email" && (
        <form onSubmit={sendCode} style={{ display: "flex", flexDirection: "column", gap: "var(--space-4)" }}>
          <h1 style={{ fontSize: "1.5rem", margin: 0, textAlign: "center" }}>Forgot your password?</h1>
          <p style={{ margin: 0, textAlign: "center" }}>
            Type your work email. We'll email you a 6-digit code to choose a new HelpDesk password.
          </p>
          <TextField label="Work email" type="email" autoComplete="username" value={email}
            onChange={(e) => setEmail(e.target.value)} required />
          {problem}
          {status}
          <Button type="submit" variant="primary" disabled={busy}
            style={{ display: "inline-flex", alignItems: "center", justifyContent: "center", gap: 8 }}>
            <Mail size={16} aria-hidden="true" /> {busy ? "Sending..." : "Send code"}
          </Button>
          {itHelp}
          <p style={{ fontSize: "0.8125rem", margin: 0, color: "var(--text-muted)" }}>
            Forgot a different password, like Outlook, Teams or Windows? Sign in here and tell the assistant: it asks IT
            support to reset it for you.
          </p>
        </form>
      )}

      {step === "code" && (
        <form onSubmit={reset} style={{ display: "flex", flexDirection: "column", gap: "var(--space-4)" }}>
          <h1 ref={headingRef} tabIndex={-1} style={{ fontSize: "1.5rem", margin: 0, textAlign: "center" }}>Check your email</h1>
          {status}
          <TextField label="6-digit code" inputMode="numeric" autoComplete="one-time-code" maxLength={9} value={code}
            onChange={(e) => setCode(e.target.value)} required />
          <TextField label="New password" type="password" autoComplete="new-password" value={next}
            onChange={(e) => setNext(e.target.value)} aria-describedby="forgot-password-rules" required />
          <PasswordRules id="forgot-password-rules" password={next} />
          <TextField label="Type the new password again" type="password" autoComplete="new-password" value={confirm}
            onChange={(e) => setConfirm(e.target.value)}
            error={confirm.length > 0 && confirm !== next ? "The two new passwords don't match." : undefined} required />
          {problem}
          <Button type="submit" variant="primary" disabled={busy}
            style={{ display: "inline-flex", alignItems: "center", justifyContent: "center", gap: 8 }}>
            <KeyRound size={16} aria-hidden="true" /> {busy ? "Saving..." : "Save new password"}
          </Button>
          <div style={{ display: "flex", flexWrap: "wrap", gap: "var(--space-4)" }}>
            <button type="button" style={linkButton} onClick={() => sendCode()} disabled={busy}>Send a new code</button>
            <button type="button" style={linkButton} disabled={busy}
              onClick={() => { setStep("email"); setNotice(null); setError(null); setAskedIt(false); }}>
              Use a different email
            </button>
          </div>
          {itHelp}
        </form>
      )}

      {step === "done" && (
        <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-4)", textAlign: "center" }}>
          <h1 ref={headingRef} tabIndex={-1} style={{ fontSize: "1.5rem", margin: 0 }}>Password changed</h1>
          <p role="status" style={{ margin: 0 }}>Your HelpDesk password has been changed. Sign in with your new password.</p>
          <Button variant="primary" onClick={() => navigate("/login", { replace: true, state: { email: email.trim() } })}>
            Go to sign in
          </Button>
        </div>
      )}
    </Panel>
  );

  return (
    <div style={{ minHeight: "100%", display: "flex", flexDirection: "column" }}>
      <SkipLink />
      <header
        style={{
          display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "var(--space-3)",
          padding: "var(--space-3) var(--space-5)", background: "var(--bg-elevated)", borderBottom: "1px solid var(--border-subtle)",
        }}
      >
        <Logo to="/" size={26} />
        <nav aria-label="Main" style={{ display: "flex", alignItems: "center", gap: "var(--space-3)", flexWrap: "wrap" }}>
          <Button variant="ghost" onClick={() => navigate("/login")} style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <ArrowLeft size={16} aria-hidden="true" /> Back to sign in
          </Button>
          <AccessibilityPanel />
        </nav>
      </header>

      <main
        id="main-content"
        tabIndex={-1}
        style={{ flex: 1, display: "flex", alignItems: "center", justifyContent: "center", padding: "var(--space-6) var(--space-4)" }}
      >
        {reduceMotion ? (
          content
        ) : (
          <motion.div initial="hidden" animate="visible" variants={fadeUp} style={{ display: "flex", justifyContent: "center", width: "100%" }}>
            {content}
          </motion.div>
        )}
      </main>
    </div>
  );
}
