-- Simpler password help (docs/06_DECISIONS.md, 2026-11-27):
--
--   * A password for something outside this HelpDesk (Microsoft 365 / Outlook / Teams, Windows,
--     Git, payroll, HR portal...): the assistant raises an IT support ticket, and IT resets it in
--     that system's own tools. The chat no longer resets anything itself.
--   * The HelpDesk's own password: "Forgot password?" on the sign-in page emails a 6-digit code to
--     the person's WORK email; the code and a new password are typed on that page. Someone who
--     can't open their inbox asks IT support from the same page (a ticket).
--
-- So the chat's code-verified reset (0009), the mock company accounts and the personal email
-- (0010) are removed. Old audit log entries about them stay as history.

DROP TABLE IF EXISTS company_accounts;
DROP TABLE IF EXISTS password_resets;
ALTER TABLE users DROP COLUMN IF EXISTS personal_email;

-- One row per code emailed from the sign-in page. Only a keyed hash of the code is kept, and only
-- until it is used, replaced by a newer code, expires or is typed wrong too often.
CREATE TABLE IF NOT EXISTS sign_in_codes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    code_hash TEXT,
    expires_at TIMESTAMPTZ NOT NULL,
    attempts INT NOT NULL DEFAULT 0,
    used_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_sign_in_codes_user ON sign_in_codes(user_id, created_at DESC);

-- Every "send me a code" / "ask IT support" press on the sign-in page, for limits. Kept for every
-- email typed, with or without an account, so the limits never reveal which accounts exist.
CREATE TABLE IF NOT EXISTS password_help_requests (
    id BIGSERIAL PRIMARY KEY,
    email TEXT NOT NULL,
    ip TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('code', 'it_help')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_password_help_requests_email ON password_help_requests(email, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_password_help_requests_ip ON password_help_requests(ip, created_at DESC);
