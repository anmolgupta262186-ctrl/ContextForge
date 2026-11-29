import { useEffect, useRef, useState, type FormEvent } from "react";
import { CircleHelp, History, Layers, MessageSquare, Plus, ScanSearch, Send, UserRound, Workflow } from "lucide-react";
import type { ChatReply, Conversation, ConversationDetail } from "./client";
import { Budget } from "./Inspector";
import { dateLabel, Logo, number, Stat } from "./ui";

const starters = [
  { icon: Workflow, label: "Understand context packing", query: "How does context packing help an LLM work within a token budget?" },
  { icon: CircleHelp, label: "Ask what’s remembered", query: "What preferences have I shared with you?" },
];

export default function Playground({ conversations, current, replies, query, setQuery, busy, send, select, create, rename, remove, inspect }: {
  conversations: Conversation[]; current: ConversationDetail | null; replies: Record<string, ChatReply>;
  query: string; setQuery: (query: string) => void;
  busy: boolean; send: (message: string) => void; select: (id: string) => void;
  create: () => void; rename: (id: string, title: string) => void; remove: (id: string) => void;
  inspect: (reply: ChatReply) => void;
}) {
  const composer = useRef<HTMLTextAreaElement>(null);
  const log = useRef<HTMLDivElement>(null);
  const [dialog, setDialog] = useState<"rename" | "delete" | null>(null);
  const messages = current?.messages ?? [];
  const lastMessage = messages.at(-1);
  const lastAssistant = lastMessage?.role === "assistant" ? lastMessage : undefined;
  const reply = lastAssistant && replies[lastAssistant.id];
  const generation = reply?.metrics.generation;
  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [current?.messages]);
  function submit(event: FormEvent) {
    event.preventDefault();
    if (!busy && query.trim()) send(query.trim());
  }

  return <div className="split playground-grid">
    <section className="panel chat" aria-label="Chat playground">
      <div className="panel-bar">
        <div className="panel-heading"><MessageSquare size={17} /><h2>Conversation</h2></div>
        <button className="quiet" disabled={busy} onClick={() => { create(); composer.current?.focus(); }}>
          <Plus size={17} />New conversation
        </button>
      </div>
      {messages.length ? <div className="chat-log" ref={log} role="log" aria-label="Conversation messages">
        {messages.map(message => {
          const isUser = message.role === "user";
          const turnReply = replies[message.id];
          return <article key={message.id} className={isUser ? "message" : "message assistant-message"}>
            <span className={isUser ? "avatar user-avatar" : "avatar"}>{isUser ? <UserRound size={16} /> : <Logo size={17} />}</span>
            <div><strong>{isUser ? "You" : "Assistant"}</strong><p className="content-text">{message.content}</p>
              {turnReply?.warnings.length > 0 && <p className="warning-text">{turnReply.warnings.join(" ")}</p>}
              {turnReply?.trace && <button className="quiet" disabled={busy} onClick={() => inspect(turnReply)}>
                <Layers size={15} />Inspect reply context
              </button>}
            </div>
          </article>;
        })}
      </div> : <div className="chat-welcome">
        <div className="emblem" aria-hidden="true"><span><Logo size={39} /></span></div>
        <h2>Start a conversation</h2>
        <p>Ask the model a question or see how it uses memories from your workspace.</p>
        <div className="starters">
          {starters.map(({ icon: Icon, label, query: suggestion }) => <button key={label} disabled={busy} onClick={() => {
            setQuery(suggestion);
            composer.current?.focus();
          }}><Icon size={17} />{label}</button>)}
        </div>
      </div>}
      <form className="composer" onSubmit={submit}>
        <label className="sr-only" htmlFor="message">Message</label>
        <textarea id="message" ref={composer} required maxLength={5000} rows={2}
          placeholder="Message ContextForge…" value={query} onChange={e => setQuery(e.target.value)}
          onKeyDown={e => {
            if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !e.nativeEvent.isComposing) {
              e.preventDefault();
              e.currentTarget.form?.requestSubmit();
            }
          }} />
        <div className="composer-bar">
          <small className="shortcut"><kbd>Ctrl</kbd>/<kbd>⌘</kbd> + <kbd>Enter</kbd> to send</small>
          <button className="primary" disabled={busy || !query.trim()}><Send size={16} />Send message</button>
        </div>
      </form>
    </section>
    <div className="stack">
      <section className="panel side-panel" aria-label="Latest reply context">
        <div className="panel-bar"><div className="panel-heading"><Layers size={17} /><h2>Context overview</h2></div></div>
        {reply ? <div className="padded stack">
          {reply.trace && <Budget trace={reply.trace} />}
          <dl className="stat-grid">
            {reply.trace && <Stat label="Selected memories">{reply.trace.selected.length}</Stat>}
            <Stat label="Response time">{reply.metrics.elapsed_seconds.toFixed(2)} s</Stat>
            {typeof generation?.input_tokens === "number" && <Stat label="Provider input">{number.format(generation.input_tokens)}</Stat>}
            {typeof generation?.output_tokens === "number" && <Stat label="Provider output">{number.format(generation.output_tokens)}</Stat>}
          </dl>
          {reply.trace && <button className="quiet self-start" disabled={busy} onClick={() => inspect(reply)}><ScanSearch size={16} />View latest trace</button>}
        </div> : <div className="padded context-empty">
          <span className="empty-icon"><Layers size={20} /></span>
          <h3>No context to inspect</h3>
          <p>{lastAssistant ? "Context traces and token usage are available for new replies in this tab." :
            "Token usage and retrieved memories will appear after a reply."}</p>
        </div>}
      </section>
      <section className="panel side-panel" aria-label="Conversation history">
        <div className="panel-bar"><div className="panel-heading"><History size={17} /><h2>Conversation history</h2></div></div>
        <div className="history-list">
          {conversations.length ? conversations.map(conversation => <button key={conversation.id} disabled={busy}
            aria-pressed={current?.id === conversation.id} onClick={() => select(conversation.id)}>
            <MessageSquare size={16} />
            <span className="min-w-0"><strong>{conversation.title}</strong><small>{dateLabel(conversation.updated)}</small></span>
          </button>) : <p className="muted">No conversations yet.</p>}
        </div>
        {current && <footer className="panel-bar">
          <button className="quiet" disabled={busy} onClick={() => setDialog("rename")}>Rename</button>
          <button className="quiet" disabled={busy} onClick={() => setDialog("delete")}>Delete conversation</button>
        </footer>}
      </section>
    </div>
    {current && dialog && <dialog ref={node => { if (node && !node.open) node.showModal(); }}
      aria-labelledby="conversation-action" onClose={() => setDialog(null)}>
      <form className="padded stack" onSubmit={event => {
        event.preventDefault();
        if (dialog === "rename") {
          const title = String(new FormData(event.currentTarget).get("title")).trim();
          if (!title) return;
          rename(current.id, title);
        } else remove(current.id);
        setDialog(null);
      }}>
        <h2 id="conversation-action">{dialog === "rename" ? "Rename conversation" : "Delete conversation"}</h2>
        {dialog === "rename" ? <label className="field">Title
          <input name="title" required maxLength={80} defaultValue={current.title} />
        </label> : <p>Delete “{current.title}” and its messages? Saved memories and existing backups are retained.</p>}
        <footer className="dialog-actions">
          <button type="button" autoFocus={dialog === "delete"} onClick={() => setDialog(null)}>Cancel</button>
          <button className={dialog === "rename" ? "primary" : "danger"}>{dialog === "rename" ? "Save title" : "Delete conversation"}</button>
        </footer>
      </form>
    </dialog>}
  </div>;
}
