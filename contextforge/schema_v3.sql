CREATE TABLE lexical_generations(
    workspace TEXT PRIMARY KEY REFERENCES workspaces(id) ON DELETE CASCADE,
    generation INTEGER NOT NULL
);

INSERT INTO lexical_generations SELECT DISTINCT workspace,0 FROM memories WHERE status='active';

CREATE TRIGGER lexical_insert AFTER INSERT ON memories WHEN NEW.status='active'
BEGIN
    INSERT INTO lexical_generations VALUES(NEW.workspace,1)
    ON CONFLICT(workspace) DO UPDATE SET generation=generation+1;
END;

CREATE TRIGGER lexical_delete AFTER DELETE ON memories WHEN OLD.status='active'
BEGIN
    INSERT INTO lexical_generations VALUES(OLD.workspace,1)
    ON CONFLICT(workspace) DO UPDATE SET generation=generation+1;
END;

CREATE TRIGGER lexical_update AFTER UPDATE OF id,workspace,status,content,attribute,created ON memories
WHEN (OLD.status='active' OR NEW.status='active') AND (
    OLD.id IS NOT NEW.id OR OLD.workspace IS NOT NEW.workspace OR OLD.status IS NOT NEW.status
    OR OLD.content IS NOT NEW.content OR OLD.attribute IS NOT NEW.attribute
    OR OLD.created IS NOT NEW.created
)
BEGIN
    INSERT INTO lexical_generations VALUES(NEW.workspace,1)
    ON CONFLICT(workspace) DO UPDATE SET generation=generation+1;
    INSERT INTO lexical_generations SELECT OLD.workspace,1 WHERE OLD.workspace<>NEW.workspace
    ON CONFLICT(workspace) DO UPDATE SET generation=generation+1;
END;

-- SQLite REPLACE can implicitly delete an active record without firing DELETE triggers.
CREATE TRIGGER lexical_replace_inactive BEFORE INSERT ON memories WHEN NEW.status<>'active'
BEGIN
    UPDATE lexical_generations SET generation=generation+1
    WHERE workspace=(SELECT workspace FROM memories WHERE id=NEW.id AND status='active');
END;

CREATE TRIGGER lexical_replace_workspace BEFORE INSERT ON memories WHEN NEW.status='active'
BEGIN
    UPDATE lexical_generations SET generation=generation+1
    WHERE workspace=(SELECT workspace FROM memories WHERE id=NEW.id AND status='active')
      AND workspace<>NEW.workspace;
END;

PRAGMA user_version=3;
