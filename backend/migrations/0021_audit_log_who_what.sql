-- Audit log: who, what, when, in plain words (routers/admin.py, app/audit_text.py).
--
-- Each entry now keeps, as they were at that moment:
--   actor_name / actor_role : who did it (stays right if the person is renamed or removed)
--   category                : the area (sign_in, passwords, tickets, leave, access, people, policies)
--   target_label            : what it was done to ("TCK-1008 · My monitor…", "Emma Employee", …)
-- A BEFORE INSERT trigger fills them in for every writer (log_action, ticket history, the demo
-- seed), so nothing can be written without them. The entry's sentence is built when it is read.

ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS actor_name TEXT;
ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS actor_role TEXT;
ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS category TEXT;
ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS target_label TEXT;

-- An entry outlives the person: removing a user (only the demo reset and tests do) keeps their
-- entries, with their name, instead of failing.
ALTER TABLE audit_log DROP CONSTRAINT IF EXISTS audit_log_actor_id_fkey;
ALTER TABLE audit_log ADD CONSTRAINT audit_log_actor_id_fkey
    FOREIGN KEY (actor_id) REFERENCES users(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_audit_log_category_ts ON audit_log(category, ts DESC);

CREATE OR REPLACE FUNCTION audit_category(action TEXT) RETURNS TEXT
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE
        WHEN action IN ('signed_in', 'signed_out', 'sign_in_failed', 'login_locked', 'change_password', 'guard_blocked')
            THEN 'sign_in'
        WHEN action LIKE 'password_reset%' OR action IN ('reset_password', 'set_personal_email', 'unlock_account')
            THEN 'passwords'
        WHEN action LIKE 'ticket\_%' THEN 'tickets'
        WHEN action LIKE 'leave%' OR action IN ('apply_leave', 'view_payslip') THEN 'leave'
        WHEN action LIKE 'request_access%' OR action LIKE 'approval\_%' THEN 'access'
        WHEN action LIKE 'user\_%' THEN 'people'
        WHEN action LIKE 'policy\_%' THEN 'policies'
        ELSE 'other'
    END
$$;

-- "My second monitor stays black…" from a ticket summary like: User asked: "My second monitor…". …
CREATE OR REPLACE FUNCTION audit_ticket_title(summary TEXT) RETURNS TEXT
LANGUAGE sql IMMUTABLE AS $$
    SELECT left(COALESCE(substring(summary FROM '"([^"]+)"'), summary), 80)
$$;

CREATE OR REPLACE FUNCTION audit_target_label(target_type TEXT, target_id TEXT, detail JSONB) RETURNS TEXT
LANGUAGE plpgsql STABLE AS $$
DECLARE
    label TEXT;
BEGIN
    IF target_id IS NULL OR target_id !~ '^[0-9a-fA-F-]{36}$' THEN
        RETURN NULL;
    END IF;
    IF target_type IN ('user', 'payslip') THEN
        SELECT name INTO label FROM users WHERE id = target_id::uuid;
    ELSIF target_type = 'ticket' THEN
        SELECT number || ' · ' || audit_ticket_title(summary) INTO label FROM tickets WHERE id = target_id::uuid;
    ELSIF target_type = 'knowledge_article' THEN
        SELECT title INTO label FROM knowledge_articles WHERE id = target_id::uuid;
        label := COALESCE(detail->>'title', label);
    ELSIF target_type = 'leave_request' THEN
        SELECT u.name || '''s ' || l.leave_type || ' leave, ' ||
               CASE WHEN l.start_date = l.end_date THEN to_char(l.start_date, 'FMDD Mon YYYY')
                    ELSE to_char(l.start_date, 'FMDD Mon') || ' – ' || to_char(l.end_date, 'FMDD Mon YYYY') END ||
               ' (' || rtrim(to_char(l.days, 'FM999.9'), '.') || CASE WHEN l.days = 1 THEN ' day)' ELSE ' days)' END
          INTO label
          FROM leave_requests l JOIN users u ON u.id = l.user_id WHERE l.id = target_id::uuid;
    ELSIF target_type = 'approval' THEN
        SELECT u.name || '''s ' || COALESCE(a.payload->>'access_level' || ' ', '') || 'access to ' ||
               COALESCE(a.payload->>'system', 'a system')
          INTO label
          FROM approvals a JOIN users u ON u.id = a.requester_id WHERE a.id = target_id::uuid;
    END IF;
    RETURN label;
END
$$;

CREATE OR REPLACE FUNCTION audit_log_fill() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.actor_id IS NOT NULL AND (NEW.actor_name IS NULL OR NEW.actor_role IS NULL) THEN
        SELECT COALESCE(NEW.actor_name, name), COALESCE(NEW.actor_role, role)
          INTO NEW.actor_name, NEW.actor_role FROM users WHERE id = NEW.actor_id;
    END IF;
    NEW.category := COALESCE(NEW.category, audit_category(NEW.action));
    NEW.target_label := COALESCE(NEW.target_label, audit_target_label(NEW.target_type, NEW.target_id, NEW.detail));
    RETURN NEW;
END
$$;

DROP TRIGGER IF EXISTS audit_log_fill ON audit_log;
CREATE TRIGGER audit_log_fill BEFORE INSERT ON audit_log FOR EACH ROW EXECUTE FUNCTION audit_log_fill();

-- Fill in the entries already there.
UPDATE audit_log a
   SET actor_name = COALESCE(a.actor_name, u.name), actor_role = COALESCE(a.actor_role, u.role)
  FROM users u WHERE u.id = a.actor_id;
UPDATE audit_log
   SET category = COALESCE(category, audit_category(action)),
       target_label = COALESCE(target_label, audit_target_label(target_type, target_id, detail));
