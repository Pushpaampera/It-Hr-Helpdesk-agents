-- Resubmitting a rejected access request (routers/approvals.py). The requester sends it again
-- with more detail (and optionally another access level): that is a NEW approval, linked to the
-- rejected one, so both attempts and both decisions stay in the history.
-- A rejected request can be resubmitted only once (the unique index makes that hold even if two
-- tabs try at the same moment); the new one can be rejected and resubmitted in turn, up to 3
-- attempts in all (checked by the server).
ALTER TABLE approvals ADD COLUMN IF NOT EXISTS resubmitted_from UUID REFERENCES approvals(id) ON DELETE SET NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_approvals_resubmitted_from
    ON approvals(resubmitted_from) WHERE resubmitted_from IS NOT NULL;
