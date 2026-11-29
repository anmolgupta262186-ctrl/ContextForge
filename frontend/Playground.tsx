import { useEffect, useRef, type FormEvent } from "react";
import { CircleHelp, History, Layers, MessageSquare, Plus, ScanSearch, Send, UserRound, Workflow } from "lucide-react";
import type { ChatReply } from "./client";
import { Budget } from "./Inspector";
import { dateLabel, Logo, number, Stat } from "./ui";

export type Turn = { message: string; reply: ChatReply };
export type Conversation = { id: string; updated: string; turns: Turn[] };

const starters = [
  { icon: Workflow, label: "Understand context packing", query: "How does context packing help an LLM work within a token budget?" },
  { icon: CircleHelp, label: "Ask what’s remembered", query: "What preferences have I shared with you?" },
];

export default function Playground({ conversations, current, query, setQuery, busy, send, select, inspect }: {
  conversations: Conversation[]; current?: Conversation; query: string; setQuery: (query: string) => void;
  busy: boolean; send: (message: string) => void; select: (id: string | null) => void;
  inspect: (reply: ChatReply) => void;
}) {
  const composer = useRef<HTMLTextAreaElement>(null);
  const log = useRef<HTMLDivElement>(null);
  const turns = current?.turns ?? [];
  const reply = turns.at(-1)?.reply;
  const generation = reply?.metrics.generation;
  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [current]);
  function submit(event: FormEvent) {
    event.preventDefault();
    if (!busy && query.trim()) send(query.trim());
  }

  return <div className="split playground-grid">
    <section className="panel chat" aria-label="Chat playground">
      <div className="panel-bar">
        <div className="panel-heading"><MessageSquare size={17} /><h2>Conversation</h2></div>
        <button className="quiet" disabled={busy} onClick={() => { select(null); composer.current?.focus(); }}>
          <Plus size={17} />New conversation
        </button>
      </div>
      {turns.length ? <div className="chat-log" ref={log} role="log" aria-label="Conversation messages">
        {turns.map(({ message, reply: turnReply }, i) => <div className="turn" key={i}>
          <article className="message">
            <span className="avatar user-avatar"><UserRound size={16} /></span>
            <div><strong>You</strong><p className="content-text">{message}</p></div>
          </article>
          <article className="message assistant-message">
            <span className="avatar"><Logo size={17} /></span>
            <div><strong>Assistant</strong><p className="content-text">{turnReply.answer}</p>
              {turnReply.warnings.length > 0 && <p className="warning-text">{turnReply.warnings.join(" ")}</p>}
              <button className="quiet" disabled={busy || !turnReply.trace} onClick={() => inspect(turnReply)}>
                <Layers size={15} />Inspect reply context
              </button>
            </div>
          </article>
        </div>)}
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
          <p>Token usage and retrieved memories will appear after a reply.</p>
        </div>}
      </section>
      <section className="panel side-panel" aria-label="Conversation history">
        <div className="panel-bar"><div className="panel-heading"><History size={17} /><h2>Conversation history</h2></div></div>
        <div className="history-list">
          {conversations.length ? conversations.map(conversation => <button key={conversation.id} disabled={busy}
            aria-pressed={current?.id === conversation.id} onClick={() => select(conversation.id)}>
            <MessageSquare size={16} />
            <span className="min-w-0"><strong>{conversation.turns[0].message}</strong><small>{dateLabel(conversation.updated)}</small></span>
          </button>) : <p className="muted">No conversations yet.</p>}
        </div>
        <p className="session-note">History for this open tab</p>
      </section>
    </div>
  </div>;
}
