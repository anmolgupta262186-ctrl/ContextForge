import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { createRoot } from "react-dom/client";
import {
  ChartNoAxesCombined, ChevronDown, Code2, Database, Layers, Menu, Moon, PanelLeftClose,
  PanelLeftOpen, Plus, Settings as SettingsIcon, Sun, X,
} from "lucide-react";
import { api, ApiError, listConversations, listMemories, readConversation, type ChatReply,
  type Conversation, type ConversationDetail, type Health, type Memory, type Revision,
  type Run, type Settings, type Trace } from "./client";
import ChatHistory, { ConversationDialog } from "./ChatHistory";
import Benchmarks, { type Suite } from "./Benchmarks";
import Inspector from "./Inspector";
import MemoryExplorer, { type MemoryInput } from "./MemoryExplorer";
import Playground from "./Playground";
import { Feedback, Logo } from "./ui";
import "./style.css";

const pages = {
  "Memory Explorer": { icon: Database, summary: "Search, update, and review the history of memories in this workspace." },
  "Context Inspector": { icon: Layers, summary: "Explore how memories rank and what fits into the prompt." },
  Benchmarks: { icon: ChartNoAxesCombined, summary: "Compare retrieval strategies using recorded benchmark runs." },
  Settings: { icon: SettingsIcon, summary: "" },
} as const;
type ToolPage = keyof typeof pages;
type Page = "Chat" | ToolPage;

function App() {
  const [page, setPage] = useState<Page>("Chat");
  const [theme, setTheme] = useState(localStorage.getItem("theme") === "light" ? "light" : "dark");
  const [compact, setCompact] = useState(false);
  const [mobileMenu, setMobileMenu] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");
  const action = useRef(false);
  const [pending, setPending] = useState("");
  const [dialog, setDialog] = useState<{ item: Conversation; kind: "rename" | "delete" } | null>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  const newChatButton = useRef<HTMLButtonElement>(null);
  const dialogTrigger = useRef<HTMLElement | null>(null);
  const returnDialogFocus = useRef(false);
  const focusComposer = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const mobileToggle = useRef<HTMLButtonElement>(null);
  const restoreMobileFocus = useRef(false);
  const sidebar = useRef<HTMLElement>(null);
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
    if (focusComposer.current && page === "Chat") {
      composer.current?.focus();
      focusComposer.current = false;
      focusPage.current = false;
    } else if (focusPage.current) {
      heading.current?.focus();
      focusPage.current = false;
    }
  }, [page, current?.id, mobileMenu]);

  useEffect(() => {
    if (dialog || !returnDialogFocus.current) return;
    returnDialogFocus.current = false;
    const trigger = dialogTrigger.current;
    if (trigger?.isConnected) trigger.focus();
    else newChatButton.current?.focus();
  }, [dialog]);

  useEffect(() => {
    if (mobileMenu) {
      const target = sidebar.current?.querySelector<HTMLButtonElement>(".nav-item:not(:disabled)") ??
        sidebar.current?.querySelector<HTMLButtonElement>(".mobile-close");
      target?.focus();
    } else if (restoreMobileFocus.current) {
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

  function handleMobileKeys(event: KeyboardEvent<HTMLDivElement>) {
    if (!mobileMenu || dialog || event.defaultPrevented) return;
    if (event.key === "Escape") {
      closeNavigation();
      return;
    }
    if (event.key !== "Tab") return;
    const controls = Array.from(sidebar.current?.querySelectorAll<HTMLElement>("button:not(:disabled), summary") ?? [])
      .filter(element => element.getClientRects().length > 0);
    const first = controls[0];
    const last = controls.at(-1);
    if (event.shiftKey ? document.activeElement === first : document.activeElement === last) {
      event.preventDefault();
      (event.shiftKey ? last : first)?.focus();
    }
  }

  function clearWorkspace() {
    setAuthenticated(false);
    setDialog(null);
    setPage("Chat");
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

  function select(id: string) {
    if (action.current) return;
    void act("Loading conversation…", async () => {
      const next = await readConversation(id);
      setMobileMenu(false);
      if (page === "Chat" && current?.id === id && !mobileMenu) heading.current?.focus();
      else focusPage.current = true;
      setCurrent(next);
      setPage("Chat");
      setQuery("");
    });
  }

  function startNewChat() {
    if (action.current) return;
    setMobileMenu(false);
    if (page === "Chat" && !current && !mobileMenu) composer.current?.focus();
    else focusComposer.current = true;
    setPage("Chat");
    setCurrent(null);
    setQuery("");
    setError("");
    setNotice("");
  }

  function openDialog(item: Conversation, kind: "rename" | "delete") {
    dialogTrigger.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setError("");
    setNotice("");
    setDialog({ item, kind });
  }

  function closeDialog() {
    returnDialogFocus.current = true;
    setDialog(null);
    setError("");
  }

  async function saveConversation(title: string) {
    if (!dialog) return;
    const { item, kind } = dialog;
    const path = "conversations/" + encodeURIComponent(item.id);
    await act(kind === "rename" ? "Renaming chat…" : "Deleting chat…", async () => {
      if (kind === "rename") {
        const updated = await api<Conversation>(path, "PATCH", { title });
        setConversations(previous => previous.map(chat => chat.id === item.id ? updated : chat));
        setCurrent(previous => previous?.id === item.id ? { ...previous, title: updated.title } : previous);
      } else {
        await api(path, "DELETE");
        setConversations(previous => previous.filter(chat => chat.id !== item.id));
        setReplies(previous => Object.fromEntries(Object.entries(previous).filter(([, reply]) => reply.conversation_id !== item.id)));
        if (current?.id === item.id) {
          setCurrent(null);
          setQuery("");
        }
        setNotice("Chat deleted. Saved memories were kept.");
      }
      closeDialog();
    });
  }

  function send(message: string) {
    if (action.current) return;
    setPending(message);
    void act("Generating response…", async () => {
      let id = current?.id;
      try {
        if (!id) {
          const item = await api<Conversation>("conversations", "POST");
          id = item.id;
          setCurrent({ ...item, messages: [] });
          setConversations(previous => [item, ...previous]);
        }
        const reply = await api<ChatReply>("chat", "POST", { message, conversation_id: id, budget });
        setReplies(previous => ({ ...previous, [reply.message_id]: reply }));
        setQuery(value => value.trim() === message ? "" : value);
        await refreshConversation(id);
      } catch (problem) {
        if (id && problem instanceof ApiError && problem.status === 503) {
          await refreshConversation(id).catch(() => {});
        }
        throw problem;
      } finally {
        setPending("");
      }
    });
  }

  async function refreshConversation(id: string) {
    const { messages, ...item } = await readConversation(id);
    setCurrent({ ...item, messages });
    setConversations(previous => [item, ...previous.filter(c => c.id !== id)]);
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
  const toolPage = page === "Chat" ? null : pages[page];
  function navButton(name: ToolPage) {
    const Icon = pages[name].icon;
    return <button className="nav-item" aria-current={page === name ? "page" : undefined}
      aria-label={name} title={name} disabled={!!busy} onClick={() => navigate(name)}>
      <Icon size={18} /><span>{name}</span>
    </button>;
  }

  return <div className={`shell ${compact ? "compact" : ""} ${mobileMenu ? "menu-open" : ""}`}
    onKeyDown={handleMobileKeys}>
    <a className="skip-link" href="#main" inert={mobileMenu}>Skip to content</a>
    {mobileMenu && <button className="scrim" tabIndex={-1} aria-label="Close navigation" onClick={closeNavigation} />}
    <aside id="workspace-sidebar" ref={sidebar} className="sidebar" aria-label="Workspace">
      <div className="brand">
        <span className="brand-mark"><Logo size={22} /></span><span className="brand-name">Context<span>Forge</span></span>
        <button className="quiet icon-button sidebar-collapse" aria-label={compact ? "Expand sidebar" : "Collapse sidebar"}
          title={compact ? "Expand sidebar" : "Collapse sidebar"} onClick={() => setCompact(!compact)}>
          {compact ? <PanelLeftOpen size={19} /> : <PanelLeftClose size={19} />}
        </button>
        <button className="quiet icon-button mobile-close" aria-label="Close navigation" onClick={closeNavigation}><X size={18} /></button>
      </div>
      {authenticated && <>
        <nav className="workspace-nav" aria-label="Workspace navigation">
          <button ref={newChatButton} className="nav-item new-chat" disabled={!!busy} aria-label="New chat"
            title="New chat" onClick={startNewChat}><Plus size={19} /><span>New chat</span></button>
          {navButton("Memory Explorer")}
        </nav>
        <ChatHistory conversations={conversations} active={page === "Chat" ? current?.id : undefined}
          busy={!!busy} select={select} edit={openDialog} />
        <div className="sidebar-bottom">
          <details className="developer-tools">
            <summary><Code2 size={18} /><span>Developer Tools</span><ChevronDown className="disclosure-chevron" size={15} /></summary>
            <nav aria-label="Developer Tools">{navButton("Context Inspector")}{navButton("Benchmarks")}</nav>
          </details>
          {navButton("Settings")}
        </div>
      </>}
      <div className="sidebar-status">
        <span className={`service-status ${health?.storage === "ready" ? "ready" : ""}`}><span aria-hidden="true" />
          {health?.storage === "ready" ? "Backend ready" : healthChecked ? "Backend unavailable" : "Checking backend"}
        </span>
      </div>
    </aside>
    <div className="workspace" inert={mobileMenu}>
      <header className="topbar">
        <div className="topbar-title">
          <button ref={mobileToggle} className="quiet icon-button mobile-toggle" aria-label="Open navigation"
            aria-expanded={mobileMenu} aria-controls="workspace-sidebar" onClick={() => setMobileMenu(true)}><Menu size={20} /></button>
          {page === "Chat" && <h1 ref={heading} tabIndex={-1} title={current?.title}>{current?.title ?? "ContextForge"}</h1>}
        </div>
        <button className="quiet icon-button" aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
          title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"} onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
          {theme === "dark" ? <Sun size={19} /> : <Moon size={19} />}
        </button>
      </header>
      <main id="main" tabIndex={-1} className={`main ${page === "Chat" && authenticated ? "chat-main" : ""} ${!authenticated ? "sign-in-main" : ""}`}>
        {toolPage && <header className="page-heading">
          <div><h1 ref={heading} tabIndex={-1}>{page}</h1>{toolPage.summary && <p>{toolPage.summary}</p>}</div>
        </header>}
        {!dialog && <Feedback error={error} notice={notice} busy={pending ? "" : busy} />}
        {authChecked && !authenticated && <form className="panel settings sign-in padded stack" onSubmit={signIn}>
          <span className="brand-mark"><Logo size={22} /></span>
          <h2>Sign in to your workspace</h2>
          <label className="field">Workspace token
            <input type="password" name="token" autoComplete="off" required maxLength={4096} />
            <small>Use the token configured on the backend. By default it’s saved in <code>.local/workspace-token</code>.</small>
          </label>
          <button className="primary self-start" disabled={!!busy}>Sign in</button>
        </form>}
        {authenticated && page === "Chat" && <Playground current={current} replies={replies} query={query}
          setQuery={setQuery} busy={!!busy} pending={pending} send={send} composer={composer} />}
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
          budget={budget} busy={!!busy} save={saveSettings} signOut={signOut} />}
      </main>
    </div>
    {authenticated && dialog && <ConversationDialog item={dialog.item} kind={dialog.kind} busy={!!busy}
      error={error} close={closeDialog} save={saveConversation} />}
  </div>;
}

function SettingsForm({ model, budget, busy, save, signOut }: {
  model: string; budget: number; busy: boolean; save: (model: string, cap: number) => void; signOut: () => void;
}) {
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    save(String(fields.get("model")).trim(), Number(fields.get("budget")));
  }
  return <div className="settings stack">
    <form className="panel padded stack" onSubmit={submit}>
      <h2>Model and memory</h2>
      <label className="field">Local Ollama model
        <input name="model" required maxLength={140} defaultValue={model} aria-describedby="model-help" />
        <small id="model-help">Use a model tag installed in Ollama.</small>
      </label>
      <label className="field">Maximum memory tokens
        <input name="budget" type="number" min={0} max={4096} required defaultValue={budget} />
        <small>The retrieval engine may use a lower budget for shorter queries.</small>
      </label>
      <button className="primary self-start" disabled={busy}>Save settings</button>
    </form>
    <section className="panel padded settings-session" aria-label="Workspace session">
      <div><h2>Local workspace</h2><small>Signed in · Single-user demo</small></div>
      <button className="quiet" disabled={busy} onClick={signOut}>Sign out</button>
    </section>
  </div>;
}

createRoot(document.getElementById("root")!).render(<App />);
