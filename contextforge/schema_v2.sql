ALTER TABLE conversations ADD COLUMN title TEXT;
ALTER TABLE conversations ADD COLUMN updated TEXT NOT NULL DEFAULT '';
CREATE INDEX conversation_messages ON messages(workspace,conversation);
UPDATE conversations
SET updated=COALESCE(
    (SELECT created FROM messages WHERE workspace=conversations.workspace
     AND conversation=conversations.id ORDER BY rowid DESC LIMIT 1),
    created
);
CREATE INDEX conversation_activity ON conversations(workspace,updated DESC,id);
CREATE INDEX conversation_source ON memories(workspace,source);

CREATE TABLE auth_sessions(
    digest TEXT PRIMARY KEY NOT NULL,
    workspace TEXT NOT NULL REFERENCES workspaces,
    expires INTEGER NOT NULL
);
CREATE INDEX session_expiry ON auth_sessions(expires);
PRAGMA user_version=2;
