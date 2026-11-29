import { useEffect, useRef, useState, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import {
  ChartNoAxesCombined, Database, Layers, Menu, MessagesSquare, Moon, PanelLeftClose,
  PanelLeftOpen, Server, Settings as SettingsIcon, Sun, X,
} from "lucide-react";
import { api, listMemories, workspaceToken, type ChatReply, type Health, type Memory, type Revision,
  type Run, type Settings, type Trace } from "./client";
import Benchmarks, { type Suite } from "./Benchmarks";
import Inspector from "./Inspector";
import MemoryExplorer, { type MemoryInput } from "./MemoryExplorer";
import Playground, { type Conversation } from "./Playground";
import { Feedback, Logo } from "./ui";
import "./style.css";

const pages = {
  Playground: { icon: MessagesSquare, summary: "Chat with your local model and inspect the context behind each reply." },
  "Memory Explorer": { icon: Database, summary: "Search, update, and review the history of memories in this workspace." },
  "Context Inspector": { icon: Layers, summary: "Explore how memories rank and what fits into the prompt." },
  Benchmarks: { icon: ChartNoAxesCombined, summary: "Compare retrieval strategies using recorded benchmark runs." },
  Settings: { icon: SettingsIcon, summary: "Configure your local model, workspace access, and memory budget." },
} as const;
type Page = keyof typeof pages;

function App() {
  const [page, setPage] = useState<Page>("Playground");
  const [theme, setTheme] = useState(localStorage.getItem("theme") === "light" ? "light" : "dark");
  const [compact, setCompact] = useState(false);
  const [mobileMenu, setMobileMenu] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");
  const action = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const mobileToggle = useRef<HTMLButtonElement>(null);
  const restoreMobileFocus = useRef(false);
  const nav = useRef<HTMLElement>(null);
  const focusPage = useRef(false);
  const workspaceRevision = useRef(0);

  const [health, setHealth] = useState<Health | null>(null);
  const [healthChecked, setHealthChecked] = useState(false);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [budget, setBudget] = useState(() => {
    const stored = Number(localStorage.getItem("budget") ?? 2048);
    return Number.isInteger(stored) && stored >= 0 && stored <= 4096 ? stored : 2048;
  });
  const [query, setQuery] = useState("");
  const [current, setCurrent] = useState<string | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [trace, setTrace] = useState<Trace | null>(null);
  const [memories, setMemories] = useState<Memory[]>([]);
  const [runs, setRuns] = useState<Run[]>([]);
  const hasRunning = runs.some(r => r.status === "running");

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("theme", theme);
  }, [theme]);

  useEffect(() => {
    let active = true;
    const revision = workspaceRevision.current;
    api<Health>("health", "GET", undefined, "")
      .then(data => { if (active) setHealth(data); })
      .catch(() => {})
      .finally(() => { if (active) setHealthChecked(true); });
    if (workspaceToken()) {
      api<Settings>("settings").then(data => {
        if (active && revision === workspaceRevision.current) setSettings(data);
      }).catch(() => {});
    }
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (focusPage.current) {
      heading.current?.focus();
      focusPage.current = false;
    }
  }, [page]);

  useEffect(() => {
    if (mobileMenu) nav.current?.querySelector<HTMLButtonElement>("button:not(:disabled)")?.focus();
    else if (restoreMobileFocus.current) {
      mobileToggle.current?.focus();
      restoreMobileFocus.current = false;
    }
  }, [mobileMenu]);

  useEffect(() => {
    if (page !== "Benchmarks" || !hasRunning) return;
    let active = true;
    let pending = false;
    const timer = setInterval(async () => {
      if (pending) return;
      pending = true;
      try {
        const results = await api<Run[]>("benchmarks/results");
        if (active) setRuns(results);
      } catch {
        if (active) setError("Could not refresh run status.");
      } finally {
        pending = false;
      }
    }, 5000);
    return () => { active = false; clearInterval(timer); };
  }, [page, hasRunning]);

  useEffect(() => {
    if (!mobileMenu) return;
    const desktop = matchMedia("(min-width: 761px)");
    const onResize = () => { if (desktop.matches) setMobileMenu(false); };
    desktop.addEventListener("change", onResize);
    return () => desktop.removeEventListener("change", onResize);
  }, [mobileMenu]);

  function closeNavigation() {
    restoreMobileFocus.current = true;
    setMobileMenu(false);
  }

  async function act(label: string, fn: () => Promise<void>) {
    if (action.current) return;
    action.current = true;
    setBusy(label);
    setError("");
    setNotice("");
    try {
      await fn();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Request failed.");
    } finally {
      action.current = false;
      setBusy("");
    }
  }

  const refresh = async () => setMemories(await listMemories());

  function navigate(next: Page) {
    if (action.current) return;
    setMobileMenu(false);
    if (next === page) {
      heading.current?.focus();
      return;
    }
    focusPage.current = true;
    setPage(next);
    setError("");
    setNotice("");
    if (next === "Memory Explorer") void act("Loading memories…", refresh);
    if (next === "Benchmarks") void act("Loading benchmark runs…", async () => setRuns(await api<Run[]>("benchmarks/results")));
    if (next === "Settings") void act("Loading settings…", async () => {
      if (workspaceToken()) {
        try {
          setSettings(await api<Settings>("settings"));
        } catch (problem) {
          setSettings(null);
          throw problem;
        }
      } else setHealth(await api<Health>("health", "GET", undefined, ""));
    });
  }

  function select(id: string | null) {
    if (action.current || id === current && id !== null) return;
    setCurrent(id);
    setQuery("");
    setError("");
    setNotice("");
  }

  function send(message: string) {
    void act("Waiting for the local model…", async () => {
      const reply = await api<ChatReply>("chat", "POST", { message, conversation_id: current, budget });
      const id = reply.conversation_id;
      setConversations(previous => [{
        id, updated: new Date().toISOString(),
        turns: [...(previous.find(c => c.id === id)?.turns ?? []), { message, reply }],
      }, ...previous.filter(c => c.id !== id)]);
      setCurrent(id);
      setQuery(value => value.trim() === message ? "" : value);
    });
  }

  function inspect(reply: ChatReply) {
    if (reply.trace) {
      setTrace(reply.trace);
      navigate("Context Inspector");
    }
  }

  function clearTraces() {
    setTrace(null);
    setConversations(previous => previous.map(conversation => ({
      ...conversation,
      turns: conversation.turns.map(turn => ({ ...turn, reply: { ...turn.reply, trace: null } })),
    })));
  }

  function saveMemory(item: Memory | null, values: MemoryInput, done: () => void) {
    void act("Saving memory…", async () => {
      await api(item ? "memories/" + item.id : "memories", item ? "PATCH" : "POST", {
        ...values, expected_version: item?.version,
      });
      clearTraces();
      done();
      setNotice(item ? "Memory updated." : "Memory saved.");
      await refresh();
    });
  }

  function deleteMemory(item: Memory) {
    void act("Deleting memory…", async () => {
      const result = await api<{ retention: string }>("memories/" + item.id, "DELETE");
      clearTraces();
      setMemories(previous => previous.filter(memory => memory.id !== item.id));
      setNotice("Memory deleted. " + result.retention);
      await refresh();
    });
  }

  function saveSettings(token: string, model: string, cap: number) {
    void act("Saving settings…", async () => {
      ++workspaceRevision.current;
      const saved = await api<Settings>("settings", "PUT", { model }, token);
      if (token !== workspaceToken()) {
        setConversations([]);
        setCurrent(null);
        setQuery("");
        setTrace(null);
        setMemories([]);
        setRuns([]);
      }
      sessionStorage.setItem("workspace", token);
      localStorage.setItem("budget", String(cap));
      setBudget(cap);
      setSettings(saved);
      setNotice("Settings saved.");
    });
  }

  function runSuite(suite: Suite) {
    void act("Starting benchmark…", async () => {
      const run = await api<Pick<Run, "id" | "status">>("benchmarks/run", "POST", { suite });
      setRuns(previous => [{ ...run, created: null, result: null }, ...previous]);
      setRuns(await api<Run[]>("benchmarks/results"));
    });
  }

  const configuredModel = settings?.model ?? health?.configured_model;
  return <div className={`shell ${compact ? "compact" : ""} ${mobileMenu ? "menu-open" : ""}`}
    onKeyDown={event => {
      if (event.key === "Escape" && mobileMenu) {
        closeNavigation();
      }
    }}>
    <a className="skip-link" href="#main" inert={mobileMenu}>Skip to content</a>
    {mobileMenu && <button className="scrim" tabIndex={-1} aria-label="Close navigation" onClick={() => {
      closeNavigation();
    }} />}
    <aside className="sidebar" aria-label="Workspace">
      <div className="brand">
        <span className="brand-mark"><Logo size={24} /></span><span className="brand-name">Context<span>Forge</span></span>
        <button className="icon-button mobile-close" aria-label="Close navigation" onClick={closeNavigation}><X size={18} /></button>
      </div>
      <div className="nav-group">
        <p className="nav-label">Workspace</p>
        <nav id="workspace-nav" ref={nav} aria-label="Workspace navigation">
          {(Object.keys(pages) as Page[]).map(name => {
            const Icon = pages[name].icon;
            return <button className="nav-item" key={name} aria-current={page === name ? "page" : undefined}
              aria-label={name} title={compact ? name : undefined} disabled={!!busy} onClick={() => navigate(name)}>
              <Icon size={19} /><span>{name}</span>
            </button>;
          })}
        </nav>
      </div>
      <div className="sidebar-bottom">
        <div className="local"><Server size={18} /><div><strong>Local workspace</strong><small>Single-user demo</small></div></div>
        <button className="quiet sidebar-collapse" aria-label={compact ? "Expand sidebar" : "Collapse sidebar"}
          title={compact ? "Expand sidebar" : "Collapse sidebar"} onClick={() => setCompact(!compact)}>
          {compact ? <PanelLeftOpen size={19} /> : <PanelLeftClose size={19} />}
          <span>Collapse sidebar</span>
        </button>
      </div>
    </aside>
    <div className="workspace" inert={mobileMenu}>
      <header className="topbar">
        <div className="breadcrumbs">
          <button ref={mobileToggle} className="icon-button mobile-toggle" aria-label={mobileMenu ? "Close navigation" : "Open navigation"}
            aria-expanded={mobileMenu} aria-controls="workspace-nav" onClick={() => setMobileMenu(!mobileMenu)}><Menu size={20} /></button>
          <span className="breadcrumb-root">Workspace</span><span className="breadcrumb-separator" aria-hidden="true">/</span><strong>{page}</strong>
        </div>
        <div className="top-actions">
          <span className={`service-status ${health?.storage === "ready" ? "ready" : ""}`}>
            <span aria-hidden="true" />{health?.storage === "ready" ? "Backend ready" : healthChecked ? "Backend unavailable" : "Checking backend"}
          </span>
          <button className="icon-button" aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
            title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"} onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
            {theme === "dark" ? <Sun size={19} /> : <Moon size={19} />}
          </button>
        </div>
      </header>
      <main id="main" tabIndex={-1} className="main">
        <header className="page-heading">
          <div><h1 ref={heading} tabIndex={-1}>{page}</h1><p>{pages[page].summary}</p></div>
          {page === "Playground" && configuredModel && <span className="model-chip" title={configuredModel}><Server size={16} /><span>{configuredModel}</span></span>}
        </header>
        <Feedback error={error} notice={notice} busy={busy} />
        {page === "Playground" && <Playground conversations={conversations} current={conversations.find(c => c.id === current)}
          query={query} setQuery={setQuery} busy={!!busy} send={send} select={select} inspect={inspect} />}
        {page === "Context Inspector" && <Inspector trace={trace} budget={budget} busy={!!busy}
          retrieve={text => void act("Retrieving context…", async () => {
            setTrace(null);
            setTrace(await api<Trace>("context/retrieve", "POST", { query: text, budget }));
          })} />}
        {page === "Memory Explorer" && <MemoryExplorer memories={memories} busy={!!busy} error={error}
          refresh={() => void act("Refreshing memories…", refresh)}
          read={(item, done) => void act("Loading revision history…", async () => {
            done(await api<Memory & { revisions: Revision[] }>("memories/" + item.id));
          })} save={saveMemory} remove={deleteMemory} />}
        {page === "Benchmarks" && <Benchmarks runs={runs} busy={!!busy} problem={!!error} runSuite={runSuite} />}
        {page === "Settings" && !busy.startsWith("Loading") && <SettingsForm model={configuredModel ?? ""}
          budget={budget} busy={!!busy} save={saveSettings} />}
      </main>
    </div>
  </div>;
}

function SettingsForm({ model, budget, busy, save }: {
  model: string; budget: number; busy: boolean; save: (token: string, model: string, cap: number) => void;
}) {
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    save(String(fields.get("token")).trim(), String(fields.get("model")).trim(), Number(fields.get("budget")));
  }
  return <form className="panel settings" onSubmit={submit}>
    <div className="panel-bar"><div className="panel-heading"><SettingsIcon size={18} /><h2>Workspace configuration</h2></div></div>
    <div className="padded stack">
      <label className="field">Local Ollama model
        <input name="model" required maxLength={140} defaultValue={model} aria-describedby="model-help" />
        <small id="model-help">Use a model tag installed in Ollama.</small>
      </label>
      <label className="field">Workspace token
        <input name="token" type="password" autoComplete="off" defaultValue={workspaceToken()} aria-describedby="token-help" />
        <small id="token-help">Use the workspace token configured on the backend.</small>
      </label>
      <label className="field">Maximum memory tokens
        <input name="budget" type="number" min={0} max={4096} required defaultValue={budget} />
        <small>The retrieval engine may use a lower budget for shorter queries.</small>
      </label>
    </div>
    <footer className="panel-bar"><button className="primary" disabled={busy}>Save settings</button></footer>
  </form>;
}

createRoot(document.getElementById("root")!).render(<App />);
