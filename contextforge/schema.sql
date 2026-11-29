CREATE TABLE IF NOT EXISTS workspaces(id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS conversations(
 id TEXT PRIMARY KEY, workspace TEXT NOT NULL REFERENCES workspaces, created TEXT NOT NULL,
 UNIQUE(workspace,id)
);
CREATE TABLE IF NOT EXISTS messages(
 id TEXT PRIMARY KEY, workspace TEXT NOT NULL, conversation TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('user','assistant')), content TEXT NOT NULL, created TEXT NOT NULL,
 UNIQUE(workspace,id), FOREIGN KEY(workspace,conversation) REFERENCES conversations(workspace,id)
);
CREATE TABLE IF NOT EXISTS memories(
 id TEXT PRIMARY KEY, workspace TEXT NOT NULL REFERENCES workspaces, content TEXT NOT NULL,
 kind TEXT NOT NULL, subject TEXT NOT NULL, attribute TEXT NOT NULL, importance REAL NOT NULL CHECK(importance BETWEEN 0 AND 1),
 status TEXT NOT NULL CHECK(status IN ('active','review','superseded')), version INTEGER NOT NULL,
 source TEXT, created TEXT NOT NULL, updated TEXT NOT NULL, frequency INTEGER NOT NULL DEFAULT 0,
 last_retrieved TEXT, UNIQUE(workspace,id), FOREIGN KEY(workspace,source) REFERENCES messages(workspace,id)
);
CREATE INDEX IF NOT EXISTS scope_status ON memories(workspace,status);
CREATE TABLE IF NOT EXISTS revisions(
 id INTEGER PRIMARY KEY, workspace TEXT NOT NULL, memory TEXT NOT NULL, snapshot TEXT NOT NULL, reason TEXT NOT NULL,
 created TEXT NOT NULL, FOREIGN KEY(workspace,memory) REFERENCES memories(workspace,id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS index_jobs(
 memory TEXT PRIMARY KEY, workspace TEXT NOT NULL REFERENCES workspaces, version INTEGER NOT NULL,
 attempts INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS benchmark_runs(
 id TEXT PRIMARY KEY, workspace TEXT NOT NULL REFERENCES workspaces, status TEXT NOT NULL, created TEXT NOT NULL, result TEXT
);
CREATE TABLE IF NOT EXISTS settings(
 workspace TEXT PRIMARY KEY REFERENCES workspaces, model TEXT NOT NULL
);
PRAGMA user_version=1;
