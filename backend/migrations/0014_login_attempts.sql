-- Sign-in throttling (app/login_guard.py): every failed sign-in is recorded so that too many
-- wrong passwords for one account, or from one computer, block further tries for a while.
-- Kept in the database (not in memory) so the limits survive a restart and hold across several
-- server processes. A successful sign-in clears that account's failures; rows older than a day
-- are deleted as new ones arrive. `poetry run reset-demo` empties the table.
CREATE TABLE IF NOT EXISTS login_attempts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT NOT NULL,          -- lower-cased, as typed (the account may not exist)
    ip TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_login_attempts_email ON login_attempts(email, created_at);
CREATE INDEX IF NOT EXISTS idx_login_attempts_ip ON login_attempts(ip, created_at);
