-- Files on tickets (routers/tickets.py, "attachments"): a screenshot, PDF, Word / Excel file or a
-- text / log file added together with a message in a ticket's conversation. Each file belongs to
-- the message (ticket_events row) it was sent with, so it has that message's visibility: a file
-- on a staff-only internal note is staff-only too.
-- Stored in the database (not on disk) so the normal database backup includes them and the same
-- access check guards every download. Size and type are checked by the server before saving.
-- Removing a file deletes it (the ticket history keeps a "removed" line). Deleting a ticket
-- deletes its files. `poetry run reset-demo` empties the table.
CREATE TABLE IF NOT EXISTS ticket_attachments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_id UUID NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
    event_id UUID NOT NULL REFERENCES ticket_events(id) ON DELETE CASCADE,
    uploaded_by UUID REFERENCES users(id) ON DELETE SET NULL,
    uploaded_by_name TEXT NOT NULL,   -- kept as a name too, so history survives a deleted user
    filename TEXT NOT NULL,           -- cleaned by the server (no folders, no control characters)
    content_type TEXT NOT NULL,       -- set by the server from the checked file type, never the browser's
    size_bytes INTEGER NOT NULL CHECK (size_bytes > 0),
    data BYTEA NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_ticket_attachments_ticket ON ticket_attachments(ticket_id);
CREATE INDEX IF NOT EXISTS idx_ticket_attachments_event ON ticket_attachments(event_id);
