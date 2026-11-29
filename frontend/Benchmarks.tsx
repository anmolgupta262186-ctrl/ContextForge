import { lazy, Suspense, useState } from "react";
import { ChartNoAxesCombined, Play } from "lucide-react";
import type { Run } from "./client";
import { dateLabel, Empty, number, Stat } from "./ui";

const BenchmarkChart = lazy(() => import("./BenchmarkChart"));
export type Suite = "heldout" | "stress-10k";

export default function Benchmarks({ runs, busy, problem, runSuite }: {
  runs: Run[]; busy: boolean; problem: boolean; runSuite: (suite: Suite) => void;
}) {
  const [selected, setSelected] = useState("");
  const run = runs.find(row => row.id === selected) ?? runs[0];
  const result = run?.result;
  const running = runs.some(row => row.status === "running");
  return <div className="stack">
    <section className="panel">
      <div className="panel-bar">
        <div className="panel-heading"><ChartNoAxesCombined size={18} /><h2>Benchmark runs</h2></div>
        <div className="flex flex-wrap gap-2">
          <button disabled={busy || running} onClick={() => { setSelected(""); runSuite("stress-10k"); }}><Play size={15} />Run stress-10k</button>
          <button className="primary" disabled={busy || running} onClick={() => { setSelected(""); runSuite("heldout"); }}><Play size={15} />Run heldout</button>
        </div>
      </div>
      {running && <p className="padded muted" role="status">A benchmark is running. Results update automatically.</p>}
      {!run && !busy && !problem && <Empty icon={ChartNoAxesCombined} title="No benchmark runs yet.">
        Run a suite to compare strategies and review recorded performance.
      </Empty>}
      {run && <div className="padded benchmark-summary">
        <label className="field">Run
          <select value={run.id} onChange={e => setSelected(e.target.value)}>
            {runs.map(row => <option key={row.id} value={row.id}>
              {row.result?.suite ?? "Benchmark"}{row.created ? ` · ${dateLabel(row.created)}` : ""} · {row.status}
            </option>)}
          </select>
        </label>
        <span className={`badge ${run.status === "complete" ? "positive" : run.status === "running" ? "accent" : "caution"}`}>{run.status}</span>
        {result?.model && <small>{result.model}</small>}
        {result?.detail && <p className="feedback error" role="alert">{result.detail}</p>}
        {run.status === "interrupted" && <p className="muted">This run ended before producing results.</p>}
      </div>}
    </section>
    {run?.status === "complete" && result && <section className="panel">
      <div className="panel-bar"><div className="panel-heading"><ChartNoAxesCombined size={18} /><h2>Run performance</h2></div></div>
      <div className="padded stack">
        <dl className="metrics-grid">
          {typeof result.record_count === "number" && <Stat label="Memory records">{number.format(result.record_count)}</Stat>}
          {typeof result.retrieval_p50 === "number" && <Stat label="Retrieval p50">{(1000 * result.retrieval_p50).toFixed(1)} ms</Stat>}
          {typeof result.retrieval_p95 === "number" && <Stat label="Retrieval p95">{(1000 * result.retrieval_p95).toFixed(1)} ms</Stat>}
          {typeof result.elapsed_seconds === "number" && <Stat label="Run duration">{result.elapsed_seconds.toFixed(1)} s</Stat>}
          {typeof result.failures === "number" && <Stat label="Provider failures">{number.format(result.failures)}</Stat>}
        </dl>
        {result.suite === "heldout" && result.rows && <Suspense fallback={<p role="status">Loading chart…</p>}>
          <BenchmarkChart key={run.id} rows={result.rows} />
        </Suspense>}
        <details className="data-detail">
          <summary>Run configuration and measurements</summary>
          <pre>{JSON.stringify(result, null, 2)}</pre>
        </details>
      </div>
    </section>}
  </div>;
}
