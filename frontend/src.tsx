import { useEffect, useRef, useState, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import {
  ChartNoAxesCombined, Database, Layers, Menu, MessagesSquare, Moon, PanelLeftClose,
  PanelLeftOpen, Server, Settings as SettingsIcon, Sun, X,
} from "lucide-react";
import { api, ApiError, listConversations, listMemories, readConversation, type ChatReply,
  type Conversation, type ConversationDetail, type Health, type Memory, type Revision,
  type Run, type Settings, type Trace } from "./client";
import Benchmarks, { type Suite } from "./Benchmarks";
import Inspector from "./Inspector";
import MemoryExplorer, { type MemoryInput } from "./MemoryExplorer";
import Playground from "./Playground";
import { Feedback, Logo } from "./ui";
import "./style.css";

const pages = {
  Playground: { icon: MessagesSquare, summary: "Chat with your local model and inspect the context behind each reply." },
  "Memory Explorer": { icon: Database, summary: "Search, update, and review the history of memories in this workspace." },
  "Context Inspector": { icon: Layers, summary: "Explore how memories rank and what fits into the prompt." },
  Benchmarks: { icon: ChartNoAxesCombined, summary: "Compare retrieval strategies using recorded benchmark runs." },
  Settings: { icon: SettingsIcon, summary: "Configure your local model and memory budget." },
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
  const sessionChannel = useRef<BroadcastChannel | null>(null);
  const [authenticated, setAuthenticated] = useState(false);
  const [authChecked, setAuthChecked] = useState(false);
  const [health, setHealth] = useState<Health | null>(null);
  const [healthChecked, setHealthChecked] = useState(false);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [budget, setBudget] = useState(() => {
    const stored = Number(localStorage.getItem("budget") ?? 2048);
    return Number.isInteger(stored) && stored >= 0 && stored <= 4096 ? stored : 2048;
  });
  const [query, setQuery] = useState("");
  const [current, setCurrent] = useState<ConversationDetail | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [replies, setReplies] = useState<Record<string, ChatReply>>({});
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
    sessionStorage.removeItem("workspace");
    api<Health>("health")
      .then(data => { if (active) setHealth(data); })
      .catch(() => {})
      .finally(() => { if (active) setHealthChecked(true); });
    void act("Checking session…", async () => {
      try {
        await api("auth/session");
      } catch (problem) {
        if (problem instanceof ApiError && problem.status === 401) return;
        throw problem;
      }
      await loadWorkspace();
    }).finally(() => setAuthChecked(true));
    return () => { active = false; };
  }, []);

  useEffect(() => {
    const channel = new BroadcastChannel("contextforge-session");
    channel.onmessage = () => window.location.reload();
    sessionChannel.current = channel;
    return () => {
      sessionChannel.current = null;
      channel.close();
    };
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
      } catch (problem) {
        if (active) handleError(problem);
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

  function clearWorkspace() {
    setAuthenticated(false);
    setPage("Playground");
    setCurrent(null);
    setConversations([]);
    setReplies({});
    setQuery("");
    setTrace(null);
    setMemories([]);
    setRuns([]);
    setSettings(null);
  }

  function handleError(problem: unknown) {
    if (problem instanceof ApiError && problem.status === 401) clearWorkspace();
    setError(problem instanceof Error ? problem.message : "Request failed.");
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
      handleError(problem);
    } finally {
      action.current = false;
      setBusy("");
    }
  }

  const refresh = async () => setMemories(await listMemories());

  async function loadWorkspace() {
    setAuthenticated(true);
    const [configuration, history] = await Promise.all([api<Settings>("settings"), listConversations()]);
    setSettings(configuration);
    setConversations(history);
    if (history.length) setCurrent(await readConversation(history[0].id));
  }

  function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const token = new FormData(form).get("token");
    form.reset();
    void act("Signing in…", async () => {
      await api("auth/login", "POST", { token });
      sessionChannel.current?.postMessage("changed");
      await loadWorkspace();
    });
  }

  function signOut() {
    void act("Signing out…", async () => {
      await api("auth/logout", "POST");
      clearWorkspace();
      sessionChannel.current?.postMessage("changed");
    });
  }

  function navigate(next: Page) {
    if (action.current || !authenticated) return;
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
      setSettings(await api<Settings>("settings"));
    });
  }

  async function newConversation() {
    const item = await api<Conversation>("conversations", "POST");
    setCurrent({ ...item, messages: [] });
    setConversations(previous => [item, ...previous]);
    return item.id;
  }

  function select(id: string) {
    void act("Loading conversation…", async () => {
      setCurrent(await readConversation(id));
      setQuery("");
    });
  }

  function createConversation() {
    void act("Creating conversation…", async () => {
      await newConversation();
      setQuery("");
    });
  }

  function renameConversation(id: string, title: string) {
    void act("Renaming conversation…", async () => {
      const item = await api<Conversation>("conversations/" + id, "PATCH", { title });
      setConversations(previous => previous.map(c => c.id === id ? item : c));
      setCurrent(previous => previous?.id === id ? { ...previous, title: item.title } : previous);
    });
  }

  function deleteConversation(id: string) {
    void act("Deleting conversation…", async () => {
      await api("conversations/" + id, "DELETE");
      setConversations(previous => previous.filter(c => c.id !== id));
      setReplies(previous => Object.fromEntries(Object.entries(previous).filter(([, reply]) => reply.conversation_id !== id)));
      setCurrent(null);
      setQuery("");
      setTrace(null);
      setNotice("Conversation deleted. Saved memories were kept.");
    });
  }

  function send(message: string) {
    void act("Waiting for the local model…", async () => {
      const id = current?.id ?? await newConversation();
      try {
        const reply = await api<ChatReply>("chat", "POST", { message, conversation_id: id, budget });
        setReplies(previous => ({ ...previous, [reply.message_id]: reply }));
        setQuery(value => value.trim() === message ? "" : value);
      } catch (problem) {
        if (problem instanceof ApiError && problem.status === 503) await refreshConversation(id);
        throw problem;
      }
      await refreshConversation(id);
    });
  }

  async function refreshConversation(id: string) {
    const { messages, ...item } = await readConversation(id);
    setCurrent({ ...item, messages });
    setConversations(previous => [item, ...previous.filter(c => c.id !== id)]);
  }

  function inspect(reply: ChatReply) {
    if (reply.trace) {
      setTrace(reply.trace);
      navigate("Context Inspector");
    }
  }

  function clearTraces() {
    setTrace(null);
    setReplies(previous => Object.fromEntries(Object.entries(previous).map(([id, reply]) => [id, { ...reply, trace: null }])));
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

  function saveSettings(model: string, cap: number) {
    void act("Saving settings…", async () => {
      const saved = await api<Settings>("settings", "PUT", { model });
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
              aria-label={name} title={compact ? name : undefined} disabled={!!busy || !authenticated} onClick={() => navigate(name)}>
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
          {authenticated && <button className="quiet" disabled={!!busy} onClick={signOut}>Sign out</button>}
        </div>
      </header>
      <main id="main" tabIndex={-1} className="main">
        <header className="page-heading">
          <div><h1 ref={heading} tabIndex={-1}>{page}</h1><p>{pages[page].summary}</p></div>
          {page === "Playground" && configuredModel && <span className="model-chip" title={configuredModel}><Server size={16} /><span>{configuredModel}</span></span>}
        </header>
        <Feedback error={error} notice={notice} busy={busy} />
        {authChecked && !authenticated && <form className="panel settings" onSubmit={signIn}>
          <div className="panel-bar"><h2>Sign in to your workspace</h2></div>
          <div className="padded">
            <label className="field">Workspace token
              <input type="password" name="token" autoComplete="off" required maxLength={4096} />
              <small>Use the token configured on the backend. The default startup script saves it in .local/workspace-token.</small>
            </label>
          </div>
          <footer className="panel-bar"><button className="primary" disabled={!!busy}>Sign in</button></footer>
        </form>}
        {authenticated && page === "Playground" && <Playground conversations={conversations} current={current}
          replies={replies} query={query} setQuery={setQuery} busy={!!busy}
          send={send} select={select} create={createConversation} rename={renameConversation}
          remove={deleteConversation} inspect={inspect} />}
        {authenticated && page === "Context Inspector" && <Inspector trace={trace} budget={budget} busy={!!busy}
          retrieve={text => void act("Retrieving context…", async () => {
            setTrace(null);
            setTrace(await api<Trace>("context/retrieve", "POST", { query: text, budget }));
          })} />}
        {authenticated && page === "Memory Explorer" && <MemoryExplorer memories={memories} busy={!!busy} error={error}
          refresh={() => void act("Refreshing memories…", refresh)}
          read={(item, done) => void act("Loading revision history…", async () => {
            done(await api<Memory & { revisions: Revision[] }>("memories/" + item.id));
          })} save={saveMemory} remove={deleteMemory} />}
        {authenticated && page === "Benchmarks" && <Benchmarks runs={runs} busy={!!busy} problem={!!error} runSuite={runSuite} />}
        {authenticated && page === "Settings" && !busy.startsWith("Loading") && <SettingsForm model={configuredModel ?? ""}
          budget={budget} busy={!!busy} save={saveSettings} />}
      </main>
    </div>
  </div>;
}

function SettingsForm({ model, budget, busy, save }: {
  model: string; budget: number; busy: boolean; save: (model: string, cap: number) => void;
}) {
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    save(String(fields.get("model")).trim(), Number(fields.get("budget")));
  }
  return <form className="panel settings" onSubmit={submit}>
    <div className="panel-bar"><div className="panel-heading"><SettingsIcon size={18} /><h2>Workspace configuration</h2></div></div>
    <div className="padded stack">
      <label className="field">Local Ollama model
        <input name="model" required maxLength={140} defaultValue={model} aria-describedby="model-help" />
        <small id="model-help">Use a model tag installed in Ollama.</small>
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
