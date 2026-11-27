-- Ticket deadlines that can move (routers/tickets.py): the team working a ticket can extend its
-- deadline (with a reason the employee sees), and changing a ticket's priority restarts the
-- deadline from that moment.
-- NULL = the standard deadline: created_at + the priority's hours (agents/ticketing.py SLA_HOURS:
-- urgent 4, high 8, medium 24, low 72). So existing tickets, and new ones, keep exactly the
-- deadline they had; only an extension or a priority change writes a value here.
-- Everything that reads a deadline uses COALESCE(due_at, standard deadline): the Tickets page,
-- the "Overdue" list and Reports.
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS due_at TIMESTAMPTZ;
