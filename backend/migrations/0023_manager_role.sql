-- The manager role (2026-11-28, operator's plan in CONVERSATIONS.md).
--
-- A manager approves system-access requests from the people who report to them (users.manager_id,
-- which already exists) and sees who in their team is away. For everything else they are like an
-- employee: their own chats, tickets, requests and Talk to HR. They never see payslips, HR records,
-- private HR cases, other people's tickets or reports. Leave is still approved by HR only.
--
-- (Until 2026-11-19 there was a different "manager" role that worked tickets; migration 0007 turned
-- those people into IT support. This is a new, narrower role.)

ALTER TABLE users DROP CONSTRAINT IF EXISTS users_role_check;
ALTER TABLE users ADD CONSTRAINT users_role_check
    CHECK (role IN ('employee', 'manager', 'it_support', 'hr', 'admin'));

-- "Who reports to this manager?" is asked on every manager Overview and every access request.
-- 0001 already made this index; IF NOT EXISTS keeps it a no-op there and a safeguard elsewhere.
CREATE INDEX IF NOT EXISTS idx_users_manager ON users(manager_id);
