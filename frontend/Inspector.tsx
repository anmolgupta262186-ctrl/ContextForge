import { useState, type FormEvent } from "react";
import { ChevronDown, Layers, ScanSearch } from "lucide-react";
import type { Trace } from "./client";
import { Empty, number, Stat } from "./ui";

export function Budget({ trace }: { trace: Trace }) {
  const { memory_tokens: used, budget } = trace;
  return <div className="budget">
    <div className="flex justify-between gap-3">
      <span>Memory budget</span><strong>{number.format(used)} / {number.format(budget)}</strong>
    </div>
    <meter min={0} max={budget || 1} value={used} aria-label="Memory token budget used"
      aria-valuetext={`${used} of ${budget} estimated memory tokens`} />
    <small>Token accounting uses a {trace.count_method}.</small>
  </div>;
}

const factors = [
  ["Relevance", "relevance"],
  ["Importance", "importance"],
  ["Recency", "recency"],
  ["Frequency", "frequency_score"],
] as const;

const graphStatus = {
  used: "Relationship evidence found",
  no_matches: "No matching relationship evidence",
  unavailable: "Neo4j unavailable. Used hybrid retrieval.",
  skipped: "Query did not use relationship retrieval",
};

export default function Inspector({ trace, budget, busy, retrieve }: {
  trace: Trace | null; budget: number; busy: boolean; retrieve: (query: string) => void;
}) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  function submit(event: FormEvent) {
    event.preventDefault();
    if (!busy && query.trim()) {
      setFilter("all");
      retrieve(query.trim());
    }
  }
  const candidates = trace?.candidates.filter(candidate =>
    filter === "all" || (candidate.reason === "selected") === (filter === "selected")) ?? [];

  return <div className="split inspector-grid">
    <div className="stack">
      <form className="panel padded stack" onSubmit={submit}>
        <div className="panel-heading"><ScanSearch size={18} /><h2>Retrieval query</h2></div>
        <label className="sr-only" htmlFor="retrieval-query">Retrieval query</label>
        <textarea id="retrieval-query" required maxLength={5000} rows={3} value={query}
          placeholder="What context should the engine retrieve?" onChange={e => setQuery(e.target.value)} />
        <div className="flex flex-wrap items-center justify-between gap-3">
          <small>Workspace cap · {number.format(budget)} tokens</small>
          <button className="primary" disabled={busy || !query.trim()}><ScanSearch size={16} />Inspect context</button>
        </div>
      </form>
      <section className="panel" aria-label="Retrieval candidates">
        <div className="panel-bar">
          <div className="panel-heading"><Layers size={18} /><h2>Candidates</h2></div>
          {trace && <label className="inline-field">Show
            <select value={filter} onChange={e => setFilter(e.target.value)}>
              <option value="all">All ({trace.candidates.length})</option>
              <option value="selected">Selected ({trace.selected.length})</option>
              <option value="excluded">Excluded ({trace.candidates.length - trace.selected.length})</option>
            </select>
          </label>}
        </div>
        {!candidates.length && <Empty icon={Layers} title={trace ? "No matching candidates" : "No retrieval trace yet"}>
          {trace ? "Try a different candidate filter or retrieval query." : "Submit a query to see how memories are ranked and packed."}
        </Empty>}
        {candidates.map(candidate => <details className="candidate" key={candidate.id}>
          <summary>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className={`badge ${candidate.reason === "selected" ? "positive" : ""}`}>{candidate.reason}</span>
                <span className="meta capitalize">{candidate.kind}</span>
              </div>
              {candidate.graph_paths?.length ? <small>Graph evidence</small> : null}
              <p className="content-text">{candidate.content}</p>
            </div>
            <span className="candidate-score"><span className="sr-only">Score </span>{candidate.score.toFixed(3)}<ChevronDown size={16} /></span>
          </summary>
          <div className="score-list">
            {factors.map(([label, key]) => {
              const value = candidate[key];
              return typeof value === "number" && <div className="factor" key={key}>
                <span>{label}</span><meter min={0} max={1} value={value} aria-label={label} />
                <strong>{value.toFixed(3)}</strong>
              </div>;
            })}
            <dl className="score-meta">
              {([["Vector cosine", candidate.cosine], ["BM25", candidate.bm25], ["Reciprocal rank fusion", candidate.rrf]] as const)
                .map(([label, value]) => typeof value === "number" && <Stat key={label} label={label}>{value.toFixed(4)}</Stat>)}
            </dl>
            {candidate.graph_paths?.map((path, index) => <div key={index}>
              <strong>{path.reason}</strong>
              <p>{path.query_clause}</p>
              <ul>
                {path.steps.map((step, position) => <li key={position}>
                  {step.from} → {step.relation.replaceAll("_", " ").toLowerCase()} → {step.to}
                  {!step.forward && <small> · traversed in reverse</small>}
                  <br /><small>Memory {step.memory_id} · v{step.version}
                    {step.source_message_id ? ` · Message ${step.source_message_id}` : ""}</small>
                </li>)}
              </ul>
            </div>)}
          </div>
        </details>)}
      </section>
    </div>
    <section className="panel padded stack side-panel" aria-label="Token accounting">
      <div className="panel-heading"><Layers size={18} /><h2>Token accounting</h2></div>
      {trace ? <>
        <Budget trace={trace} />
        {trace.graph && <small>{graphStatus[trace.graph.status]}
          {trace.graph.pending_jobs ? ` · ${trace.graph.pending_jobs} pending graph changes` : ""}
        </small>}
        <dl className="stat-grid">
          <Stat label="Prompt input">{number.format(trace.input_tokens)}</Stat>
          <Stat label="Output reserve">{number.format(trace.output_reserve)}</Stat>
          <Stat label="Context limit">{number.format(trace.limit)}</Stat>
          <Stat label="Selected memories">{number.format(trace.selected.length)}</Stat>
          {trace.pending_index_jobs !== undefined && <Stat label="Pending index jobs">{number.format(trace.pending_index_jobs)}</Stat>}
        </dl>
      </> : <p className="muted">Run a retrieval query to see token usage.</p>}
    </section>
  </div>;
}
