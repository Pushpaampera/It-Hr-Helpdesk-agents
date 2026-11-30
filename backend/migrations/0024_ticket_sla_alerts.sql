-- Automatic follow-up on tickets (app/sla_watch.py). A check every few minutes reminds the
-- person working a ticket halfway to its deadline if nobody has touched it, keeps reminding them
-- once it is overdue until a staff member acts, and tells the admins when the reminders keep
-- being ignored. Each reminder sent is one row here, so nothing is ever sent twice, a restart
-- loses nothing, and the ticket's history can say what was sent and when.
--   stage    'halfway'   the one reminder before the deadline
--            'overdue'   a reminder after the deadline (one row per reminder, they repeat)
--            'escalated' the admins were told
--            'baseline'  the ticket was already overdue when this feature arrived (or when the
--                        demo data was reset): no reminders for that deadline, so switching it on
--                        doesn't flood anyone with alerts about old tickets
--   due_at   the deadline the row is about. Extending the deadline or changing the priority gives
--            the ticket a new deadline, and the reminders start again for it.
CREATE TABLE IF NOT EXISTS ticket_sla_alerts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_id UUID NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
    stage TEXT NOT NULL CHECK (stage IN ('halfway', 'overdue', 'escalated', 'baseline')),
    due_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_ticket_sla_alerts_ticket ON ticket_sla_alerts(ticket_id, due_at);
-- At most one halfway reminder and one baseline mark per deadline.
CREATE UNIQUE INDEX IF NOT EXISTS uq_ticket_sla_alerts_once
    ON ticket_sla_alerts(ticket_id, stage, due_at) WHERE stage IN ('halfway', 'baseline');

-- Tickets already overdue today stay quiet (the same deadline rule as agents/ticketing.py:
-- SLA_HOURS urgent 4, high 8, medium 24, low 72; due_at when it was extended).
INSERT INTO ticket_sla_alerts (ticket_id, stage, due_at)
SELECT t.id, 'baseline',
       COALESCE(t.due_at, t.created_at + make_interval(hours => CASE t.priority
           WHEN 'urgent' THEN 4 WHEN 'high' THEN 8 WHEN 'medium' THEN 24 WHEN 'low' THEN 72 ELSE 24 END))
  FROM tickets t
 WHERE t.status NOT IN ('resolved', 'closed')
   AND now() > COALESCE(t.due_at, t.created_at + make_interval(hours => CASE t.priority
           WHEN 'urgent' THEN 4 WHEN 'high' THEN 8 WHEN 'medium' THEN 24 WHEN 'low' THEN 72 ELSE 24 END))
ON CONFLICT DO NOTHING;
