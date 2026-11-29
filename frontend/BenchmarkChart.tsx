import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
} from "recharts";

export default function BenchmarkChart({
  rows,
}: {
  rows: Record<string, unknown>[];
}) {
  const totals = new Map<string, number[]>();
  for (const r of rows) {
    if (r.mode !== "natural" || r.status !== "ok") continue;
    const tokens = (r.usage as { input_tokens?: number } | null)?.input_tokens;
    if (typeof tokens !== "number") continue;
    const key = String(r.strategy);
    totals.set(key, [...(totals.get(key) ?? []), tokens]);
  }
  const data = Array.from(totals, ([strategy, values]) => ({
    strategy,
    tokens: Math.round(values.reduce((a, b) => a + b, 0) / values.length),
  }));
  return (
    <figure>
      <figcaption>Mean provider input tokens · natural budget</figcaption>
      <ResponsiveContainer width="100%" height={240}>
        <BarChart data={data} layout="vertical" margin={{ left: 28 }}>
          <YAxis type="category" dataKey="strategy" width={108} />
          <XAxis type="number" />
          <Tooltip />
          <Bar name="Input tokens" dataKey="tokens" fill="#39705b" />
        </BarChart>
      </ResponsiveContainer>
    </figure>
  );
}
