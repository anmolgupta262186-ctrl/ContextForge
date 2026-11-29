import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

const metrics = {
  tokens: { label: "Provider input tokens", read: (row: Record<string, unknown>) =>
    (row.usage as { input_tokens?: number } | null)?.input_tokens, format: (v: number) => v.toFixed(0) },
  recall: { label: "Packed memory recall", read: (row: Record<string, unknown>) => row.packed_recall,
    format: (v: number) => `${(v * 100).toFixed(1)}%` },
  accuracy: { label: "Answer correctness", read: (row: Record<string, unknown>) => row.correct,
    format: (v: number) => `${(v * 100).toFixed(1)}%` },
  latency: { label: "End-to-end latency", read: (row: Record<string, unknown>) => row.seconds,
    format: (v: number) => `${v.toFixed(2)} s` },
};
const strategyNames: Record<string, string> = {
  full_history: "Full history", sliding_window: "Sliding window", semantic: "Semantic RAG",
  semantic_rag: "Semantic RAG", hybrid: "Standard hybrid", standard_hybrid: "Standard hybrid", contextforge: "ContextForge",
};

export default function BenchmarkChart({ rows }: { rows: Record<string, unknown>[] }) {
  const [mode, setMode] = useState("natural");
  const [metricKey, setMetricKey] = useState<keyof typeof metrics>("tokens");
  const metric = metrics[metricKey];
  const totals = new Map<string, { sum: number; count: number }>();
  for (const row of rows) {
    if (row.mode !== mode || row.status !== "ok") continue;
    const value = metric.read(row);
    if (typeof value !== "number" || !Number.isFinite(value)) continue;
    const key = String(row.strategy);
    const total = totals.get(key) ?? { sum: 0, count: 0 };
    totals.set(key, { sum: total.sum + value, count: total.count + 1 });
  }
  const data = Array.from(totals, ([key, { sum, count }]) => ({
    strategy: strategyNames[key] || key.replaceAll("_", " "), count, value: sum / count,
  }));
  const ratio = metricKey === "recall" || metricKey === "accuracy";

  return <figure className="chart stack">
    <header className="chart-header">
      <figcaption><h3>Strategy comparison</h3><small>Mean across successful rows with a reported value</small></figcaption>
      <div className="flex flex-wrap gap-3">
        <label className="inline-field">Metric<select value={metricKey} onChange={e => setMetricKey(e.target.value as keyof typeof metrics)}>
          {Object.entries(metrics).map(([key, { label }]) => <option value={key} key={key}>{label}</option>)}
        </select></label>
        <label className="inline-field">Budget<select value={mode} onChange={e => setMode(e.target.value)}>
          <option value="natural">Natural</option><option value="equal">Equal</option>
        </select></label>
      </div>
    </header>
    {data.length ? <>
      <div className="chart-plot">
        <ResponsiveContainer width="100%" height={255}>
          <BarChart data={data} layout="vertical" margin={{ top: 6, right: 18, bottom: 0, left: 1 }}>
            <CartesianGrid horizontal={false} stroke="var(--line)" strokeDasharray="3 5" />
            <YAxis type="category" dataKey="strategy" width={112} tickLine={false} axisLine={false} tick={{ fill: "var(--muted)", fontSize: 12 }} />
            <XAxis type="number" domain={ratio ? [0, 1] : [0, "auto"]} tickFormatter={metric.format}
              tick={{ fill: "var(--muted)", fontSize: 12 }} tickLine={false} stroke="var(--line)" />
            <Tooltip cursor={{ fill: "var(--hover)" }} contentStyle={{ background: "var(--panel)", borderColor: "var(--line)", borderRadius: 8 }}
              labelStyle={{ color: "var(--text)" }} itemStyle={{ color: "var(--text)" }}
              formatter={value => typeof value === "number" ? [metric.format(value), metric.label] : "—"} />
            <Bar name={metric.label} dataKey="value" fill="var(--chart)" radius={[0, 5, 5, 0]} barSize={22} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <details className="data-detail"><summary>View chart data</summary>
        <table>
          <thead><tr><th scope="col">Strategy</th><th scope="col">{metric.label}</th><th scope="col">Samples</th></tr></thead>
          <tbody>{data.map(row => <tr key={row.strategy}><th scope="row">{row.strategy}</th><td>{metric.format(row.value)}</td><td>{row.count}</td></tr>)}</tbody>
        </table>
      </details>
    </> : <p className="muted">No successful rows reported this metric for the selected budget.</p>}
  </figure>;
}
