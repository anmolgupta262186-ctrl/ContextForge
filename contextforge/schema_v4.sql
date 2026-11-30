-- Existing recorded timestamps do not establish validity.
ALTER TABLE memories ADD COLUMN valid_from TEXT;
ALTER TABLE memories ADD COLUMN valid_until TEXT;
ALTER TABLE memories ADD COLUMN temporal_note TEXT;

-- Historical BM25 includes bounded archives as well as active memories.
CREATE TRIGGER lexical_temporal_insert AFTER INSERT ON memories
WHEN NEW.valid_from IS NOT NULL OR NEW.valid_until IS NOT NULL
BEGIN
    INSERT INTO lexical_generations VALUES(NEW.workspace,1)
    ON CONFLICT(workspace) DO UPDATE SET generation=generation+1;
END;

CREATE TRIGGER lexical_temporal_delete AFTER DELETE ON memories
WHEN OLD.valid_from IS NOT NULL OR OLD.valid_until IS NOT NULL
BEGIN
    INSERT INTO lexical_generations VALUES(OLD.workspace,1)
    ON CONFLICT(workspace) DO UPDATE SET generation=generation+1;
END;

CREATE TRIGGER lexical_temporal_update AFTER UPDATE OF status,content,attribute,valid_from,valid_until ON memories
WHEN OLD.valid_from IS NOT NULL OR OLD.valid_until IS NOT NULL
  OR NEW.valid_from IS NOT NULL OR NEW.valid_until IS NOT NULL
BEGIN
    INSERT INTO lexical_generations VALUES(NEW.workspace,1)
    ON CONFLICT(workspace) DO UPDATE SET generation=generation+1;
END;

CREATE INDEX memory_validity ON memories(workspace,status,valid_from,valid_until)
WHERE valid_from IS NOT NULL OR valid_until IS NOT NULL;
PRAGMA user_version=4;
