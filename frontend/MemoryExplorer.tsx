import { useRef, useState, type FormEvent, type ReactNode } from "react";
import { Database, History, Pencil, Plus, Search, Trash2 } from "lucide-react";
import { memoryKinds, type Memory, type MemoryKind, type Revision } from "./client";
import { dateLabel, Empty, Feedback, number } from "./ui";

type Editor = { item: Memory | null; revisions: Revision[] };
export type MemoryInput = Pick<Memory, "content" | "kind" | "importance" | "subject" | "attribute">;

export default function MemoryExplorer({ memories, busy, error, refresh, read, save, remove }: {
  memories: Memory[]; busy: boolean; error: string;
  refresh: () => void;
  read: (memory: Memory, done: (detail: Memory & { revisions: Revision[] }) => void) => void;
  save: (item: Memory | null, values: MemoryInput, done: () => void) => void;
  remove: (item: Memory) => void;
}) {
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState("");
  const [status, setStatus] = useState("");
  const [editor, setEditor] = useState<Editor | null>(null);
  const [page, setPage] = useState(0);
  const dialog = useRef<HTMLDialogElement>(null);
  const [toDelete, setToDelete] = useState<Memory | null>(null);
  const openEditor = (value: Editor) => {
    setEditor(value);
    dialog.current?.showModal();
  };
  const search = query.trim().toLowerCase();
  const filtered = memories.filter(m =>
    (!kind || m.kind === kind) && (!status || m.status === status) &&
    (!search || [m.content, m.subject, m.attribute, m.id, m.source ?? ""].some(v => v.toLowerCase().includes(search))));
  const pageSize = 20;
  const lastPage = Math.max(0, Math.ceil(filtered.length / pageSize) - 1);
  const currentPage = Math.min(page, lastPage);
  return <section className="panel" aria-label="Saved memories">
    <div className="panel-bar">
      <div className="panel-heading"><Database size={18} /><h2>Saved memories</h2></div>
      <div className="flex flex-wrap gap-2">
        <button className="quiet" disabled={busy} onClick={refresh}>Refresh</button>
        <button className="primary" disabled={busy} onClick={() => openEditor({ item: null, revisions: [] })}><Plus size={17} />New memory</button>
      </div>
    </div>
    <div className="memory-filters">
      <label className="search-field"><Search size={18} /><span className="sr-only">Search memories</span>
        <input type="search" placeholder="Search memories…" value={query} onChange={e => { setQuery(e.target.value); setPage(0); }} />
      </label>
      <label className="inline-field">Type
        <select value={kind} onChange={e => { setKind(e.target.value); setPage(0); }}>
          <option value="">All types</option>{memoryKinds.map(k => <option key={k} value={k}>{k[0].toUpperCase() + k.slice(1)}</option>)}
        </select>
      </label>
      <label className="inline-field">Status
        <select value={status} onChange={e => { setStatus(e.target.value); setPage(0); }}>
          <option value="">All statuses</option><option value="active">Active</option>
          <option value="review">Review</option><option value="superseded">Superseded</option>
        </select>
      </label>
      <small className="result-count" role="status">{number.format(filtered.length)} of {number.format(memories.length)} memories</small>
    </div>
    {!filtered.length && !busy && !error && <Empty icon={Database} title={memories.length ? "No matching memories" : "No saved memories."}>
      {memories.length ? "Try another search or clear the filters." : "Create a memory manually or let the playground find facts worth remembering."}
    </Empty>}
    {filtered.slice(currentPage * pageSize, (currentPage + 1) * pageSize).map(m => <article key={m.id} className="memory-row">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <span className="badge accent">{m.kind}</span>
          <span className={`badge ${m.status === "active" ? "positive" : m.status === "review" ? "caution" : ""}`}>{m.status}</span>
          <small>Version {m.version}</small>
        </div>
        <p className="content-text">{m.content}</p>
        <small>Updated {dateLabel(m.updated)} · Importance {m.importance}</small>
        <small className="break-all">Source {m.source || "manual"}</small>
      </div>
      <div className="row-actions">
        <button className="quiet" disabled={busy} onClick={() => read(m, detail => openEditor({ item: detail, revisions: detail.revisions }))}>
          <Pencil size={15} />Edit &amp; history
        </button>
        <button className="quiet danger" disabled={busy} onClick={() => setToDelete(m)}><Trash2 size={15} />Delete</button>
      </div>
    </article>)}
    {lastPage > 0 && <footer className="panel-bar pagination">
      <small>Page {currentPage + 1} of {lastPage + 1}</small>
      <button disabled={currentPage === 0} onClick={() => setPage(currentPage - 1)}>Previous</button>
      <button disabled={currentPage === lastPage} onClick={() => setPage(currentPage + 1)}>Next</button>
    </footer>}
    <dialog ref={dialog} aria-labelledby="memory-editor-title" onClose={() => setEditor(null)}
      onCancel={event => { if (busy) event.preventDefault(); }}>
      {editor && <MemoryEditor editor={editor} busy={busy} error={error} cancel={() => dialog.current?.close()} save={save} />}
    </dialog>
    {toDelete && <DeleteDialog memory={toDelete} dismiss={() => setToDelete(null)} remove={() => {
      remove(toDelete);
      setToDelete(null);
    }} />}
  </section>;
}

function Field({ title, children }: { title: string; children: ReactNode }) {
  return <label className="field">{title}{children}</label>;
}

function MemoryEditor({ editor, busy, error, cancel, save }: {
  editor: Editor; busy: boolean; error: string; cancel: () => void; save: Parameters<typeof MemoryExplorer>[0]["save"];
}) {
  const { item, revisions } = editor;
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const content = String(fields.get("content")).trim();
    if (!content || busy) return;
    save(item, {
      content, kind: fields.get("kind") as MemoryKind, importance: Number(fields.get("importance")),
      subject: String(fields.get("subject")), attribute: String(fields.get("attribute")),
    }, cancel);
  }
  return <form className="padded stack" onSubmit={submit}>
    <h2 id="memory-editor-title">{item ? "Edit memory" : "New memory"}</h2>
    <Feedback error={error} notice="" busy={busy ? "Saving memory…" : ""} />
    <Field title="Memory content"><textarea autoFocus name="content" required maxLength={1500} rows={4} defaultValue={item?.content} /></Field>
    <div className="form-grid">
      <Field title="Type"><select name="kind" defaultValue={item?.kind ?? "fact"}>
        {memoryKinds.map(k => <option key={k} value={k}>{k}</option>)}
      </select></Field>
      <Field title="Importance"><input name="importance" type="number" required min={0} max={1} step="any" defaultValue={item?.importance ?? 0.5} /></Field>
      <Field title="Subject"><input name="subject" maxLength={100} defaultValue={item?.subject} /></Field>
      <Field title="Attribute"><input name="attribute" maxLength={100} defaultValue={item?.attribute} /></Field>
    </div>
    {item && <section className="revisions" aria-label="Revision history">
      <div className="panel-heading"><History size={17} /><h3>Revision history</h3></div>
      {revisions.length ? <ol>{[...revisions].reverse().map((revision, index) => <li key={index}>
        <small>Version {revision.snapshot.version} · {revision.reason} · {dateLabel(revision.created)}</small>
        <p className="content-text">{revision.snapshot.content}</p>
        <small className="break-all">{revision.snapshot.kind} · Importance {revision.snapshot.importance} · Source {revision.snapshot.source || "manual"}</small>
        {(revision.snapshot.subject || revision.snapshot.attribute) &&
          <small>{[revision.snapshot.subject, revision.snapshot.attribute].filter(Boolean).join(" · ")}</small>}
      </li>)}</ol> : <p className="muted">No previous revisions.</p>}
    </section>}
    <footer className="dialog-actions"><button type="button" disabled={busy} onClick={cancel}>{item ? "Cancel edit" : "Cancel"}</button>
      <button className="primary" disabled={busy}>Save memory</button>
    </footer>
  </form>;
}

function DeleteDialog({ memory, dismiss, remove }: { memory: Memory; dismiss: () => void; remove: () => void }) {
  return <dialog ref={node => { if (node && !node.open) node.showModal(); }} aria-labelledby="delete-title" onClose={dismiss}>
    <div className="padded stack">
      <h2 id="delete-title">Delete memory?</h2>
      <p className="muted">This removes the memory, its revisions, and searchable copies. Original conversation messages and existing backups are retained.</p>
      <p className="delete-preview content-text">{memory.content}</p>
      <footer className="dialog-actions">
        <button autoFocus onClick={dismiss}>Cancel</button><button className="destructive" onClick={remove}>Delete memory</button>
      </footer>
    </div>
  </dialog>;
}
