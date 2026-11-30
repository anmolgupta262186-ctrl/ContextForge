-- Historical corpora also retain superseded rows with a known end.
-- REPLACE may remove the old row without running its DELETE triggers.
CREATE TRIGGER lexical_replace_archive BEFORE INSERT ON memories
BEGIN
    UPDATE lexical_generations SET generation=generation+1
    WHERE workspace=(SELECT workspace FROM memories WHERE id=NEW.id
                     AND status='superseded' AND valid_until IS NOT NULL);
END;

DROP TRIGGER lexical_temporal_update;
CREATE TRIGGER lexical_temporal_update AFTER UPDATE OF id,workspace,status,content,attribute,created,valid_from,valid_until ON memories
WHEN (OLD.status='superseded' AND OLD.valid_until IS NOT NULL)
  OR (NEW.status='superseded' AND NEW.valid_until IS NOT NULL)
BEGIN
    INSERT INTO lexical_generations VALUES(NEW.workspace,1)
    ON CONFLICT(workspace) DO UPDATE SET generation=generation+1;
    INSERT INTO lexical_generations SELECT OLD.workspace,1 WHERE OLD.workspace<>NEW.workspace
    ON CONFLICT(workspace) DO UPDATE SET generation=generation+1;
END;

CREATE TRIGGER graph_memory_admission AFTER UPDATE OF unsafe_source ON memories
WHEN OLD.unsafe_source<>NEW.unsafe_source
BEGIN
    INSERT INTO graph_jobs VALUES(NEW.workspace,NEW.id) ON CONFLICT DO NOTHING;
END;
PRAGMA user_version=7;
