-- People following a ticket (CC, routers/tickets.py). The person who raised an IT / General
-- ticket, or the team working it, can add colleagues; a follower can read the ticket (never the
-- staff-only notes) and gets a bell notification on the team's updates, but can't write on it or
-- change it. Not for HR tickets: if a ticket is HR, followers simply don't see it (the rule is in
-- the visibility check, so it also holds if a ticket ever changes category).
-- A follower can stop following; the requester and the team can remove anyone.
-- `poetry run reset-demo` empties the table; deleting a ticket or a user deletes their rows.
CREATE TABLE IF NOT EXISTS ticket_cc (
    ticket_id UUID NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    added_by UUID REFERENCES users(id) ON DELETE SET NULL,
    added_by_name TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (ticket_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_ticket_cc_user ON ticket_cc(user_id);
