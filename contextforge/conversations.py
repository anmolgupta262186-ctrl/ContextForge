from .errors import RecordUnavailable
from .memory import now, uid


TITLE_LIMIT = 80
UNTITLED = "New conversation"

SUMMARY = """SELECT id,title,created,updated,
    CASE WHEN title IS NULL THEN (SELECT content FROM messages
        WHERE workspace=c.workspace AND conversation=c.id AND role='user'
        ORDER BY rowid LIMIT 1) END AS first_message
    FROM conversations AS c WHERE workspace=?"""


def title_for(message):
    title = " ".join(message.split())
    if len(title) > TITLE_LIMIT:
        return title[:TITLE_LIMIT - 1].rstrip() + "…"
    return title or UNTITLED


def summary(row):
    result = dict(row)
    first_message = result.pop("first_message")
    result["title"] = result["title"] or title_for(first_message or "")
    return result


def one(db, workspace, conversation):
    row = db.execute(SUMMARY + " AND id=?", (workspace, conversation)).fetchone()
    if row is None:
        raise RecordUnavailable("Conversation unavailable")
    return summary(row)


def create(db, workspace):
    key, stamp = uid(), now()
    db.execute(
        "INSERT INTO conversations(id,workspace,created,updated) VALUES(?,?,?,?)",
        (key, workspace, stamp, stamp),
    )
    return key


def append(db, workspace, conversation, role, content):
    key, stamp = uid(), now()
    changed = db.execute(
        """UPDATE conversations SET updated=?,
           title=CASE WHEN title IS NULL AND NOT EXISTS (
               SELECT 1 FROM messages WHERE workspace=conversations.workspace
               AND conversation=conversations.id AND role='user'
           ) THEN ? ELSE title END
           WHERE workspace=? AND id=?""",
        (stamp, title_for(content) if role == "user" else None, workspace, conversation),
    )
    if not changed.rowcount:
        raise RecordUnavailable("Conversation unavailable")
    db.execute(
        "INSERT INTO messages VALUES(?,?,?,?,?,?)",
        (key, workspace, conversation, role, content, stamp),
    )
    return key


def delete(db, workspace, conversation):
    # Keep independently managed memories and revision snapshots.
    db.execute(
        """UPDATE memories SET source=NULL WHERE workspace=? AND source IN
           (SELECT id FROM messages WHERE workspace=? AND conversation=?)""",
        (workspace, workspace, conversation),
    )
    db.execute("DELETE FROM messages WHERE workspace=? AND conversation=?", (workspace, conversation))
    if not db.execute(
        "DELETE FROM conversations WHERE workspace=? AND id=?", (workspace, conversation)
    ).rowcount:
        raise RecordUnavailable("Conversation unavailable")
