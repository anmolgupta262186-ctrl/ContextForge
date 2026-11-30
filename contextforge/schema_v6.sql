-- Preserve the admission decision when deleting the source transcript later.
ALTER TABLE memories ADD COLUMN unsafe_source INTEGER NOT NULL DEFAULT 0 CHECK(unsafe_source IN (0,1));
UPDATE memories SET unsafe_source=1 WHERE EXISTS (
    SELECT 1 FROM messages m WHERE m.workspace=memories.workspace AND m.id=memories.source
    AND (m.role <> 'user' OR evidence_control(m.content))
);
INSERT OR IGNORE INTO graph_jobs(workspace,memory)
SELECT workspace,id FROM memories WHERE unsafe_source=1;
PRAGMA user_version=6;
