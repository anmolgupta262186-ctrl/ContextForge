import { useEffect, useMemo, useRef, useState, type FormEvent, type RefObject } from "react";
import { ArrowUp, Check, ChevronDown, Copy, Layers, LoaderCircle } from "lucide-react";
import MarkdownIt from "markdown-it";
import type { ChatReply, ConversationDetail, Message } from "./client";
import { Budget } from "./Inspector";
import { Logo, number, Stat } from "./ui";

// Responses are untrusted. Render text-only Markdown without raw HTML or remote media.
const markdown = new MarkdownIt({ html: false });
markdown.validateLink = url => /^(https?:\/\/|mailto:)/i.test(url);
markdown.renderer.rules.link_open = (tokens, index, options, _environment, renderer) => {
  tokens[index].attrSet("rel", "noreferrer");
  return renderer.renderToken(tokens, index, options);
};
markdown.renderer.rules.image = (tokens, index, options, environment, renderer) => {
  const description = renderer.renderInlineAsText(tokens[index].children ?? [], options, environment);
  return markdown.utils.escapeHtml(description);
};

function AssistantMessage({ message, reply }: { message: Message; reply?: ChatReply }) {
  const html = useMemo(() => markdown.render(message.content), [message.content]);
  const [copyStatus, setCopyStatus] = useState("");
  const generation = reply?.metrics.generation;
  const trace = reply?.trace;

  async function copy() {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopyStatus("Response copied.");
    } catch {
      setCopyStatus("Clipboard unavailable. Select the response text to copy it.");
    }
  }

  return <article className="message assistant-message" aria-label="ContextForge response">
    <span className="avatar"><Logo size={17} /></span>
    <div className="message-body">
      <strong className="message-author">ContextForge</strong>
      {/* biome-ignore lint/security/noDangerouslySetInnerHtml: Markdown disables raw HTML and remote images and allowlists link schemes. */}
      <div className="markdown" dangerouslySetInnerHTML={{ __html: html }} />
      {!!reply?.warnings.length && <p className="warning-text">{reply.warnings.join(" ")}</p>}
      <div className="response-actions">
        <button type="button" className="quiet icon-button" aria-label="Copy response" title="Copy response" onClick={() => void copy()}>
          {copyStatus === "Response copied." ? <Check size={16} /> : <Copy size={16} />}
        </button>
        <details className="reply-context">
          <summary><Layers size={15} />View context<ChevronDown size={14} className="disclosure-chevron" /></summary>
          <div className="context-details">
            {reply ? <>
              <dl className="stat-grid">
                <Stat label="Response latency">{reply.metrics.elapsed_seconds.toFixed(2)} s</Stat>
                {trace && <Stat label="Prompt tokens (estimated)">{number.format(trace.input_tokens)}</Stat>}
                {typeof generation?.input_tokens === "number" && <Stat label="Provider input tokens">{number.format(generation.input_tokens)}</Stat>}
                {typeof generation?.output_tokens === "number" && <Stat label="Provider output tokens">{number.format(generation.output_tokens)}</Stat>}
              </dl>
              {trace ? <>
                <Budget trace={trace} />
                <h3>Selected memories ({trace.selected.length})</h3>
                {trace.selected.length ? <ul className="selected-memories">
                  {trace.candidates.filter(candidate => candidate.reason === "selected").map(candidate => <li key={candidate.id}>
                    <p className="content-text">{candidate.content}</p>
                    <small>{candidate.kind} · Retrieval score {candidate.score.toFixed(3)}</small>
                  </li>)}
                </ul> : <p className="muted">No memories were selected for this reply.</p>}
              </> : <p className="muted">The retrieval trace was cleared after a memory change.</p>}
            </> : <p className="muted">Context and token usage are available for replies generated in this tab.</p>}
          </div>
        </details>
      </div>
      <p className="copy-status" role="status">{copyStatus}</p>
    </div>
  </article>;
}

export default function Playground({ current, replies, query, setQuery, busy, pending, send, composer }: {
  current: ConversationDetail | null;
  replies: Record<string, ChatReply>;
  query: string;
  setQuery: (query: string) => void;
  busy: boolean;
  pending: string;
  send: (message: string) => void;
  composer: RefObject<HTMLTextAreaElement | null>;
}) {
  const log = useRef<HTMLDivElement>(null);
  const messages = current?.messages ?? [];
  const hasTurns = messages.length > 0 || !!pending;

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [current?.messages, pending]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!busy && query.trim()) send(query.trim());
  }

  return <section className={`chat ${hasTurns ? "has-turns" : "empty-chat"}`} aria-label="Chat">
    {hasTurns ? <div className="chat-scroll" ref={log}>
      <div className="chat-log" role="log" aria-label="Conversation messages">
        {messages.map(message => message.role === "assistant"
          ? <AssistantMessage key={message.id} message={message} reply={replies[message.id]} />
          : <article className="message user-message" key={message.id} aria-label="Your message">
            <p className="content-text">{message.content}</p>
          </article>)}
        {pending && <article className="message user-message" aria-label="Your message"><p className="content-text">{pending}</p></article>}
      </div>
      <div className="chat-progress" role="status">
        {pending && <><LoaderCircle className="spinner" size={17} />Generating response…</>}
      </div>
    </div> : <div className="chat-welcome">
      <div className="emblem" aria-hidden="true"><Logo size={35} /></div>
      <h2>How can I help?</h2>
      <p>Chat with ContextForge and pick up where you left off.</p>
    </div>}
    <div className="composer-wrap">
      <form className="composer" onSubmit={submit}>
        <label className="sr-only" htmlFor="message">Message</label>
        <textarea id="message" ref={composer} required maxLength={5000} rows={2} aria-describedby="send-shortcut"
          placeholder="Message ContextForge…" value={query} onChange={event => setQuery(event.target.value)}
          onKeyDown={event => {
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing && event.keyCode !== 229) {
              event.preventDefault();
              if (!busy && query.trim()) event.currentTarget.form?.requestSubmit();
            }
          }} />
        <button className="primary send-button" type="submit" aria-label="Send message" title="Send message"
          disabled={busy || !query.trim()}><ArrowUp size={21} /></button>
      </form>
      <small id="send-shortcut">Enter to send · Shift + Enter for a new line</small>
    </div>
  </section>;
}
