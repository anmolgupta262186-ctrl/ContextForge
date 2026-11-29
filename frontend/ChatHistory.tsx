import { useEffect, useRef, useState } from "react";
import { MessageSquare, Pencil, Trash2 } from "lucide-react";
import type { Conversation } from "./client";

const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });

function groupByDate(conversations: Conversation[]) {
  const today = new Date();
  const yesterday = new Date(today);
  yesterday.setDate(today.getDate() - 1);
  const groups = new Map<string, Conversation[]>();
  for (const item of conversations) {
    const date = new Date(item.updated);
    const day = date.toDateString();
    const label = day === today.toDateString() ? "Today" :
      day === yesterday.toDateString() ? "Yesterday" : dateFormat.format(date);
    const group = groups.get(label) ?? [];
    group.push(item);
    groups.set(label, group);
  }
  return groups;
}

export default function ChatHistory({ conversations, active, busy, select, edit }: {
  conversations: Conversation[];
  active?: string;
  busy: boolean;
  select: (id: string) => void;
  edit: (item: Conversation, kind: "rename" | "delete") => void;
}) {
  return <section className="history-list" aria-label="Conversation history">
    <h2>Conversations</h2>
    {conversations.length === 0 && <p className="history-empty">No saved chats yet</p>}
    {Array.from(groupByDate(conversations), ([label, items]) => <section key={label} className="history-group">
      <h3>{label}</h3>
      <ul>
        {items.map(item => <li key={item.id} className="history-row"
          data-active={item.id === active ? "true" : undefined}>
          <button type="button" className="history-link" aria-current={item.id === active ? "page" : undefined}
            disabled={busy} title={item.title} onClick={() => select(item.id)}>
            <MessageSquare size={15} aria-hidden="true" /><span>{item.title}</span>
          </button>
          <div className="history-actions">
            <button type="button" className="quiet" aria-label={`Rename ${item.title}`} title="Rename chat"
              disabled={busy} onClick={() => edit(item, "rename")}><Pencil size={14} /></button>
            <button type="button" className="quiet" aria-label={`Delete ${item.title}`} title="Delete chat"
              disabled={busy} onClick={() => edit(item, "delete")}><Trash2 size={14} /></button>
          </div>
        </li>)}
      </ul>
    </section>)}
  </section>;
}

export function ConversationDialog({ item, kind, busy, error, close, save }: {
  item: Conversation;
  kind: "rename" | "delete";
  busy: boolean;
  error: string;
  close: () => void;
  save: (title: string) => Promise<void>;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [title, setTitle] = useState(item.title);
  const renaming = kind === "rename";

  useEffect(() => {
    dialog.current?.showModal();
  }, []);

  return <dialog ref={dialog} aria-labelledby="conversation-action" onClose={close}
    onCancel={event => { if (busy) event.preventDefault(); }}>
    <form className="padded stack" onSubmit={event => {
      event.preventDefault();
      if (!busy && (!renaming || title.trim())) void save(title.trim());
    }}>
      <h2 id="conversation-action">{renaming ? "Rename chat" : "Delete chat"}</h2>
      {renaming ? <label className="field">Title
        <input required maxLength={80} autoFocus value={title} onChange={event => setTitle(event.target.value)} />
      </label> : <p>Delete “{item.title}” and its messages? Saved memories and existing backups are retained.</p>}
      {error && <p className="feedback error" role="alert">{error}</p>}
      <footer className="dialog-actions">
        <button type="button" autoFocus={!renaming} disabled={busy} onClick={() => dialog.current?.close()}>Cancel</button>
        <button className={renaming ? "primary" : "destructive"} disabled={busy || (renaming && !title.trim())}>
          {renaming ? "Save title" : "Delete chat"}
        </button>
      </footer>
    </form>
  </dialog>;
}
