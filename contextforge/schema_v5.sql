CREATE TABLE graph_store (
    singleton INTEGER PRIMARY KEY CHECK (singleton=1),
    namespace TEXT NOT NULL,
    used INTEGER NOT NULL DEFAULT 0
);
INSERT INTO graph_store(singleton,namespace) VALUES(1,lower(hex(randomblob(16))));

-- Keep tombstones independent of the source memory and store no memory text here.
CREATE TABLE graph_jobs (
    workspace TEXT NOT NULL,
    memory TEXT NOT NULL,
    PRIMARY KEY(workspace,memory)
);
INSERT INTO graph_jobs SELECT workspace,id FROM memories;

CREATE TRIGGER graph_memory_insert AFTER INSERT ON memories
BEGIN
    INSERT INTO graph_jobs VALUES(NEW.workspace,NEW.id) ON CONFLICT DO NOTHING;
END;

CREATE TRIGGER graph_memory_change
AFTER UPDATE OF content,version,status,source,valid_from,valid_until ON memories
BEGIN
    INSERT INTO graph_jobs VALUES(NEW.workspace,NEW.id) ON CONFLICT DO NOTHING;
END;

CREATE TRIGGER graph_memory_delete AFTER DELETE ON memories
BEGIN
    INSERT INTO graph_jobs VALUES(OLD.workspace,OLD.id) ON CONFLICT DO NOTHING;
END;
PRAGMA user_version=5;
