import { lazy, Suspense, useEffect, useState, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  Database,
  Layers,
  MessagesSquare,
  Settings,
  ArrowUpRight,
} from "lucide-react";
import "./style.css";

const BenchmarkChart = lazy(() => import("./BenchmarkChart"));

type Memory = {
  id: string;
  content: string;
  kind: string;
  importance: number;
  status: string;
  updated: string;
  version: number;
  source: string | null;
  subject: string;
  attribute: string;
};
type Candidate = Memory & {
  reason: string;
  score: number;
  relevance: number;
  recency: number;
  frequency_score: number;
};
type Trace = {
  candidates: Candidate[];
  memory_tokens: number;
  budget: number;
  input_tokens: number;
  output_reserve: number;
  count_method: string;
};
type Run = {
  id: string;
  status: string;
  created: string;
  result: null | {
    suite: string;
    record_count: number;
    retrieval_p50: number;
    rows: Record<string, unknown>[];
  };
};
const tabs = [
  ["Playground", MessagesSquare],
  ["Memory Explorer", Database],
  ["Context Inspector", Layers],
  ["Benchmarks", Activity],
  ["Settings", Settings],
] as const;
type Tab = (typeof tabs)[number][0];

function App() {
  const [tab, setTab] = useState<Tab>("Playground"),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const [token, setToken] = useState(sessionStorage.getItem("workspace") || ""),
    [budget, setBudget] = useState(
      Number(localStorage.getItem("budget") || 2048),
    );
  const [query, setQuery] = useState(""),
    [conversation, setConversation] = useState(""),
    [turns, setTurns] = useState<string[]>([]),
    [trace, setTrace] = useState<Trace | null>(null);
  const [memories, setMemories] = useState<Memory[]>([]),
    [draft, setDraft] = useState(""),
    [kind, setKind] = useState("fact"),
    [item, setItem] = useState<Memory | null>(null),
    [revision, setRevision] = useState(""),
    [runs, setRuns] = useState<Run[]>([]),
    [model, setModel] = useState(""),
    [notice, setNotice] = useState("");
  async function api<A>(
    path: string,
    method = "GET",
    data?: unknown,
  ): Promise<A> {
    const r = await fetch("/api/v1/" + path, {
      method,
      headers: {
        Authorization: "Bearer " + (sessionStorage.getItem("workspace") || ""),
        "Content-Type": "application/json",
      },
      body: data === undefined ? undefined : JSON.stringify(data),
    });
    const obj = await r.json();
    if (!r.ok) throw Error(obj.detail || "Request failed");
    return obj;
  }
  async function act(fn: () => Promise<void>) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Request failed");
    } finally {
      setBusy(false);
    }
  }
  async function refresh() {
    setMemories(await api<Memory[]>("memories?limit=200"));
  }
  async function navigate(next: Tab) {
    setTab(next);
    await act(async () => {
      if (next === "Memory Explorer") await refresh();
      if (next === "Benchmarks")
        setRuns(await api<Run[]>("benchmarks/results"));
      if (next === "Settings") {
        if (sessionStorage.getItem("workspace"))
          setModel((await api<{ model: string }>("settings")).model);
        else
          setModel(
            (await api<{ configured_model: string }>("health"))
              .configured_model,
          );
      }
    });
  }
  useEffect(() => {
    if (tab !== "Benchmarks" || !runs.some((r) => r.status === "running"))
      return;
    let active = true;
    const t = setInterval(
      () =>
        api<Run[]>("benchmarks/results")
          .then((x) => {
            if (active) setRuns(x);
          })
          .catch(() => {
            if (active) setError("Could not refresh run status");
          }),
      5000,
    );
    return () => {
      active = false;
      clearInterval(t);
    };
  }, [tab, runs]);
  function submit(e: FormEvent) {
    e.preventDefault();
    void act(async () => {
      if (tab === "Context Inspector") {
        setTrace(
          await api<Trace>("context/retrieve", "POST", { query, budget }),
        );
        return;
      }
      const r = await api<{
        conversation_id: string;
        answer: string;
        trace: Trace;
        warnings: string[];
      }>("chat", "POST", {
        message: query,
        conversation_id: conversation || null,
        budget,
      });
      setTurns([...turns, query, r.answer]);
      setConversation(r.conversation_id);
      setTrace(r.trace);
      setQuery("");
      setNotice(r.warnings.join(" "));
    });
  }
  return (
    <div className="shell">
      <aside>
        <div className="brand">
          <svg width="38" height="40" viewBox="0 0 40 42" aria-hidden="true">
            <path
              d="M20 2 37 12v19L20 41 3 31V12Z M3 12l17 10 17-10 M20 22v19"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
            />
            {[
              [3, 12],
              [20, 22],
              [37, 12],
            ].map(([x, y]) => (
              <circle key={x} cx={x} cy={y} r="3" fill="currentColor" />
            ))}
          </svg>
          ContextForge
        </div>
        <nav>
          {tabs.map(([name, Icon]) => (
            <button
              key={name}
              disabled={busy}
              aria-current={tab === name ? "page" : undefined}
              onClick={() => navigate(name)}
            >
              <Icon size={17} />
              {name}
            </button>
          ))}
        </nav>
        <small>Local workspace</small>
      </aside>
      <main>
        <header>
          <h1>{tab}</h1>
          {tab === "Playground" && (
            <button
              disabled={busy}
              onClick={() => {
                setTurns([]);
                setConversation("");
                setTrace(null);
                setQuery("");
              }}
            >
              New conversation
            </button>
          )}
        </header>
        {error && <p role="alert">{error}</p>}
        {notice && <p role="status">{notice}</p>}
        {busy && <p role="status">Working…</p>}
        {(tab === "Playground" || tab === "Context Inspector") && (
          <>
            {tab === "Playground" && (
              <section>
                {turns.length === 0 ? (
                  <p>Start a conversation in this workspace.</p>
                ) : (
                  turns.map((v, i) => (
                    <article key={i}>
                      <strong>{i % 2 ? "Assistant" : "You"}</strong>
                      <p>{v}</p>
                    </article>
                  ))
                )}
              </section>
            )}
            <form onSubmit={submit}>
              <label>
                {tab === "Playground" ? "Message" : "Retrieval query"}
                <textarea
                  required
                  maxLength={5000}
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
              </label>
              <button className="primary" disabled={busy}>
                {tab === "Playground" ? "Send message" : "Inspect context"}{" "}
                <ArrowUpRight size={16} />
              </button>
            </form>
            {trace && (
              <section>
                <h2>Context trace</h2>
                <p>
                  {trace.memory_tokens} / {trace.budget} memory tokens ·{" "}
                  {trace.input_tokens} input · {trace.output_reserve} reserved
                  output
                </p>
                <small>{trace.count_method}</small>
                {trace.candidates.map((r) => (
                  <article key={r.id}>
                    <strong>
                      {r.reason} · {r.score.toFixed(3)}
                    </strong>
                    <p>{r.content}</p>
                    <small>
                      Relevance {r.relevance.toFixed(2)} · Importance{" "}
                      {r.importance} · Recency {r.recency.toFixed(2)} ·
                      Frequency {r.frequency_score.toFixed(2)}
                    </small>
                  </article>
                ))}
              </section>
            )}
          </>
        )}
        {tab === "Memory Explorer" && (
          <>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                act(async () => {
                  await api(
                    item ? "memories/" + item.id : "memories",
                    item ? "PATCH" : "POST",
                    {
                      content: draft,
                      expected_version: item?.version,
                      kind,
                      importance: item?.importance ?? 0.5,
                      subject: item?.subject || "",
                      attribute: item?.attribute || "",
                    },
                  );
                  setItem(null);
                  setDraft("");
                  setRevision("");
                  setTrace(null);
                  await refresh();
                });
              }}
            >
              <label>
                {item ? "Edit memory" : "New memory"}
                <textarea
                  required
                  maxLength={1500}
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                />
              </label>
              <label>
                Type
                <select value={kind} onChange={(e) => setKind(e.target.value)}>
                  {["fact", "project", "preference", "episode"].map((k) => (
                    <option key={k}>{k}</option>
                  ))}
                </select>
              </label>
              <button className="primary" disabled={busy}>
                Save memory
              </button>
              {item && (
                <button
                  type="button"
                  onClick={() => {
                    setItem(null);
                    setDraft("");
                    setRevision("");
                  }}
                >
                  Cancel edit
                </button>
              )}
            </form>
            {revision && <pre>{revision}</pre>}
            {!memories.length && !busy && !error && <p>No saved memories.</p>}
            {memories.map((m) => (
              <article key={m.id}>
                <strong>
                  {m.kind} · {m.status}
                </strong>
                <p>{m.content}</p>
                <small>
                  {new Date(m.updated).toLocaleString()} · Importance{" "}
                  {m.importance} · Source {m.source || "manual"}
                </small>
                <footer>
                  <button
                    disabled={busy}
                    onClick={() =>
                      act(async () => {
                        const detail = await api<{ revisions: unknown[] }>(
                          "memories/" + m.id,
                        );
                        setItem(m);
                        setDraft(m.content);
                        setKind(m.kind);
                        setRevision(
                          detail.revisions.length
                            ? JSON.stringify(detail.revisions, null, 2)
                            : "No previous revisions.",
                        );
                      })
                    }
                  >
                    Edit &amp; history
                  </button>
                  <button
                    disabled={busy}
                    onClick={() => {
                      if (
                        confirm(
                          "Delete memory and revisions? Original messages and backups are retained.",
                        )
                      )
                        act(async () => {
                          await api("memories/" + m.id, "DELETE");
                          setItem(null);
                          setDraft("");
                          setRevision("");
                          setTrace(null);
                          await refresh();
                        });
                    }}
                  >
                    Delete
                  </button>
                </footer>
              </article>
            ))}
          </>
        )}
        {tab === "Settings" && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              sessionStorage.setItem("workspace", token);
              localStorage.setItem("budget", String(budget));
              setTurns([]);
              setConversation("");
              setTrace(null);
              setMemories([]);
              setItem(null);
              setDraft("");
              setRevision("");
              setRuns([]);
              void act(async () => {
                await api("settings", "PUT", { model });
                setNotice("Settings saved");
              });
            }}
          >
            <label>
              Local Ollama model
              <input
                required
                value={model}
                onChange={(e) => setModel(e.target.value)}
              />
            </label>
            <label>
              Workspace token
              <input
                type="password"
                autoComplete="off"
                value={token}
                onChange={(e) => setToken(e.target.value)}
              />
            </label>
            <label>
              Maximum memory tokens
              <input
                type="number"
                min="0"
                max="4096"
                value={budget}
                onChange={(e) => setBudget(Number(e.target.value))}
              />
            </label>
            <button className="primary">Save settings</button>
            <small>
              Set the Ollama model with CONTEXTFORGE_MODEL before starting the
              backend.
            </small>
          </form>
        )}
        {tab === "Benchmarks" && (
          <>
            <div className="actions">
              {["heldout", "stress-10k"].map((suite) => (
                <button
                  disabled={busy || runs.some((r) => r.status === "running")}
                  key={suite}
                  onClick={() =>
                    act(async () => {
                      await api("benchmarks/run", "POST", { suite });
                      setRuns(await api<Run[]>("benchmarks/results"));
                    })
                  }
                >
                  Run {suite}
                </button>
              ))}
            </div>
            {runs.length === 0 && !busy && !error && (
              <p>No benchmark runs yet.</p>
            )}
            {runs.map((r) => (
              <article key={r.id}>
                <h2>
                  {r.result?.suite || "Benchmark"} · {r.status}
                </h2>
                <small>{r.created}</small>
                {r.result?.rows && (
                  <>
                    <p>
                      {r.result.record_count} memories · Median retrieval{" "}
                      {(1000 * r.result.retrieval_p50).toFixed(1)} ms
                    </p>
                    {r.result.suite === "heldout" && (
                      <Suspense fallback={<p>Loading chart…</p>}>
                        <BenchmarkChart rows={r.result.rows} />
                      </Suspense>
                    )}
                    <details>
                      <summary>Run configuration and measurements</summary>
                      <pre>{JSON.stringify(r.result, null, 2)}</pre>
                    </details>
                  </>
                )}
              </article>
            ))}
          </>
        )}
      </main>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
