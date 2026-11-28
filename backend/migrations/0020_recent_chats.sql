-- Recent chats (routers/conversations.py): each person keeps their 10 most recent chats with the
-- AI assistant, and each chat is named after its first question.
--
-- 1. Removing an old chat must remove only its messages. The AI run records behind it feed the
--    Costs, Reports and Analytics pages, tickets and approvals point at them, and feedback and
--    agent steps hang off them, so a run now just loses its link to the chat (SET NULL) instead of
--    being deleted with it (it was CASCADE, which would also have failed for any run with a ticket).
ALTER TABLE agent_runs DROP CONSTRAINT IF EXISTS agent_runs_conversation_id_fkey;
ALTER TABLE agent_runs ADD CONSTRAINT agent_runs_conversation_id_fkey
    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE SET NULL;

-- 2. Name existing chats that are still called "New conversation" after their first question
--    (same rule as runs_store.chat_title: one line, at most 60 characters, cut at a word).
--    Private HR matters only ever stored a placeholder, so they get a neutral name.
--    Chats with no messages keep the default name.
WITH firsts AS (
    SELECT DISTINCT ON (m.conversation_id)
           m.conversation_id AS id,
           btrim(regexp_replace(m.content, '\s+', ' ', 'g')) AS question
      FROM messages m
      JOIN conversations c ON c.id = m.conversation_id
     WHERE m.role = 'user' AND c.title = 'New conversation'
     ORDER BY m.conversation_id, m.created_at
)
UPDATE conversations c
   SET title = CASE
       WHEN f.question LIKE '[Private HR matter%' THEN 'Private HR matter'
       WHEN length(f.question) <= 60 THEN f.question
       ELSE COALESCE(NULLIF(regexp_replace(left(f.question, 60), '\s+\S*$', ''), ''), left(f.question, 60)) || '…'
   END
  FROM firsts f
 WHERE c.id = f.id AND f.question <> '';
