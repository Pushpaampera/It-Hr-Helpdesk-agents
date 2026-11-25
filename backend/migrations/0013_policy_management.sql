-- Company policies (knowledge_articles) can now be added, updated and removed from the Company
-- Policies page: HR manage HR policies, IT support manage IT policies, admins manage both
-- (app/routers/policies.py). The AI assistant searches the same table, so a saved change is used
-- on the very next question.
--
-- Who made a change is kept as a plain name, not a link to users: `poetry run reset-demo` deletes
-- everyone except the demo people, and a link would make that fail or lose the policy.

-- Set once a policy is added or changed in the app, so `poetry run refresh-kb` never overwrites it
-- with the original text from seed/generators/knowledge.py.
ALTER TABLE knowledge_articles ADD COLUMN IF NOT EXISTS changed_in_app BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE knowledge_articles ADD COLUMN IF NOT EXISTS updated_by_name TEXT;
-- A removed policy is hidden from the page and from the assistant's search, but kept (with its
-- earlier versions) so nothing is lost.
ALTER TABLE knowledge_articles ADD COLUMN IF NOT EXISTS archived_at TIMESTAMPTZ;

-- Each earlier version of a policy, saved just before it was updated or removed.
CREATE TABLE IF NOT EXISTS knowledge_article_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    article_id UUID NOT NULL REFERENCES knowledge_articles(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    body TEXT NOT NULL,
    source_name TEXT NOT NULL,
    -- Who wrote this version (NULL for the original text that came with the app) and when.
    written_by_name TEXT,
    written_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (article_id, version)
);
CREATE INDEX IF NOT EXISTS idx_knowledge_article_versions_article ON knowledge_article_versions(article_id);
