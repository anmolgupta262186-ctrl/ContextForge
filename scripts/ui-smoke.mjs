import { execFileSync, spawn } from "node:child_process";
import { once } from "node:events";
import { mkdtempSync, openSync, closeSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { setTimeout as wait } from "node:timers/promises";
const dir = mkdtempSync("/tmp/contextforge-chrome-");
const dashboard = process.env.CONTEXTFORGE_SMOKE_UI + "/";
let socket;
let chrome;
let backend;
let id = 0;
const pending = new Map();
let browserError;
const send = (method, params = {}) =>
  new Promise((r) => {
    let key = ++id;
    pending.set(key, (message) => {
      pending.delete(key);
      r(message);
    });
    socket.send(JSON.stringify({ id: key, method, params }));
  });

async function startChrome() {
  rmSync(dir + "/DevToolsActivePort", { force: true });
  chrome = spawn("/usr/bin/google-chrome", [
    "--headless", "--disable-background-networking", "--no-proxy-server",
    "--disable-sync", "--no-first-run", "--disable-extensions",
    "--remote-debugging-port=0", "--user-data-dir=" + dir, dashboard,
  ], { stdio: "ignore" });
  let port;
  for (let i = 0; i < 100 && !port; i++) {
    try {
      port = readFileSync(dir + "/DevToolsActivePort", "utf8").split("\n")[0];
    } catch {
      await wait(100);
    }
  }
  if (!port) throw Error("Chrome DevTools did not start");
  let page;
  for (let i = 0; i < 100 && !page; i++) {
    const pages = await (
      await fetch("http://127.0.0.1:" + port + "/json/list")
    ).json();
    page = pages.find((target) => target.type === "page" && target.url === dashboard);
    if (!page) await wait(100);
  }
  if (!page) throw Error("Chrome did not open the dashboard");
  socket = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((r) => (socket.onopen = r));
  socket.onmessage = (e) => {
    let m = JSON.parse(e.data);
    if (m.id) pending.get(m.id)?.(m);
    if (m.method === "Runtime.exceptionThrown") {
      const details = m.params.exceptionDetails;
      browserError = details.exception?.description || details.text;
    }
  };
  await send("Runtime.enable");
}

async function restartBackend() {
  const pid = Number(process.env.CONTEXTFORGE_SMOKE_API_PID);
  process.kill(pid, "SIGTERM");
  let stopped = false;
  for (let i = 0; i < 100 && !stopped; i++) {
    try {
      process.kill(pid, 0);
      await wait(100);
    } catch (error) {
      if (error.code !== "ESRCH") throw error;
      stopped = true;
    }
  }
  if (!stopped) throw Error("The original backend did not exit");
  const url = new URL(process.env.CONTEXTFORGE_SMOKE_API);
  const log = openSync(process.env.CONTEXTFORGE_DATA + "/backend.log", "a");
  backend = spawn(".venv/bin/uvicorn", [
    "backend.main:app", "--host", url.hostname, "--port", url.port, "--no-access-log",
  ], { stdio: ["ignore", log, log] });
  closeSync(log);
  for (let i = 0; i < 100 && backend.exitCode === null; i++) {
    const response = await fetch(url + "api/v1/health").catch(() => null);
    if (response?.ok) return;
    await wait(150);
  }
  throw Error("The backend did not restart");
}

try {
  await startChrome();
  const js = async (expression) => {
    const reply = await send("Runtime.evaluate", { expression, returnByValue: true });
    if (reply.error) {
      if (/context.*(destroyed|not found)|Cannot find (default )?context/i.test(reply.error.message)) return undefined;
      throw Error(reply.error.message);
    }
    return reply.result.result.value;
  };
  const until = async (expr, allowAlert = false) => {
    for (let i = 0; i < 600; i++) {
      if (browserError) throw Error(browserError);
      if (await js(expr)) return;
      const alert = await js('document.querySelector("[role=alert]")?.textContent');
      if (alert && !allowAlert) throw Error(alert);
      await wait(150);
    }
    const alert = await js('document.querySelector("[role=alert]")?.textContent');
    throw Error("Timed out: " + expr + (alert ? ` (${alert})` : ""));
  };
  const clickSelector = async (selector) => {
    const element = 'document.querySelector(' + JSON.stringify(selector) + ')';
    await until('Boolean(' + element + '?.checkVisibility() && !' + element + '.disabled)');
    await js(element + '.focus();' + element + '.click()');
  };
  const click = async (name) => {
    let expr =
      'Array.from(document.querySelectorAll("button")).find(b=>b.textContent.trim()===' +
      JSON.stringify(name) +
      " && !b.disabled && b.checkVisibility())";
    await until("Boolean(" + expr + ")");
    await js(expr + ".focus();" + expr + ".click()");
  };
  const choose = async (sel, v) => {
    await js(`(()=>{const el=document.querySelector(${JSON.stringify(sel)});el.value=${JSON.stringify(v)};el.dispatchEvent(new Event("change",{bubbles:true}));})()`);
  };
  const input = async (sel, v) => {
    await js(
      `(()=>{const el=document.querySelector(${JSON.stringify(sel)});Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el),"value").set.call(el,${JSON.stringify(v)});el.dispatchEvent(new Event("input",{bubbles:true}));})()`,
    );
  };
  await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
  await until('document.querySelector("h1")?.textContent === "ContextForge"');
  await until('document.body.innerText.includes("Backend ready")');
  await until('document.documentElement.scrollWidth === document.documentElement.clientWidth && document.querySelector(".sidebar-collapse").checkVisibility()');
  await clickSelector('[aria-label="Collapse sidebar"]');
  await until('Boolean(document.querySelector(".shell.compact"))');
  await js('document.querySelector(\'button[aria-label="Expand sidebar"]\').click()');
  await js('document.querySelector(\'button[aria-label="Switch to light mode"]\').click()');
  await until('document.documentElement.dataset.theme === "light" && localStorage.getItem("theme") === "light"');
  await js('document.querySelector(\'button[aria-label="Switch to dark mode"]\').click()');
  await until('Boolean(document.querySelector("input[type=password]"))');
  await input("input[type=password]", "invalid-browser-workspace-token");
  await click("Sign in");
  await until('Boolean(document.querySelector("[role=alert]"))', true);
  const loginError = await js('document.querySelector("[role=alert]").textContent');
  if (!loginError.includes("workspace token")) throw Error(loginError);
  if (await js('sessionStorage.getItem("workspace")')) throw Error("Invalid token was persisted");
  await input("input[type=password]", process.env.CONTEXTFORGE_TOKEN);
  await click("Sign in");
  await until('document.querySelector(".chat-welcome")?.innerText.includes("How can I help?")');
  await until('document.querySelector(".chat-welcome .emblem svg") && !document.querySelector(".playground-grid")');
  if (await js('document.cookie.includes("contextforge_session") || sessionStorage.getItem("workspace")')) {
    throw Error("A JavaScript-readable credential was found");
  }
  await click("Settings");
  await until('document.activeElement === document.querySelector("h1")');
  await click("Save settings");
  await until('document.body.innerText.includes("Settings saved.")');
  await click("Memory Explorer");
  await click("New memory");
  await until('document.activeElement === document.querySelector("dialog textarea")');
  await input("dialog textarea", "Browser fixture memory: cedar notebook");
  await click("Save memory");
  await until('document.querySelector(".memory-row")?.innerText.includes("cedar notebook")');
  await input('input[type="search"]', "missing phrase");
  await until('document.body.innerText.includes("No matching memories")');
  await input('input[type="search"]', "CEDAR");
  await until('Boolean(document.querySelector(".memory-row"))');
  await choose(".memory-filters select", "preference");
  await until('document.body.innerText.includes("No matching memories")');
  await choose(".memory-filters select", "fact");
  await until('Boolean(document.querySelector(".memory-row"))');
  await input('input[type="search"]', "");
  await click("Edit & history");
  await until('document.querySelector("dialog[open]")?.innerText.includes("No previous revisions.")');
  await input("dialog textarea", "Browser fixture memory: pine notebook");
  await click("Save memory");
  await until('document.querySelector(".memory-row")?.innerText.includes("pine notebook")');
  await click("Edit & history");
  await until('document.querySelector(".revisions")?.innerText.includes("cedar notebook")');
  await click("Cancel edit");
  await clickSelector(".developer-tools summary");
  await click("Context Inspector");
  await input("textarea", "pine notebook");
  await click("Inspect context");
  await until('document.querySelector(".candidate")?.textContent.includes("selected")');
  await until('Number(document.querySelector(".budget meter").value) > 0');
  await js('document.querySelector(".candidate summary").click()');
  await until('document.querySelector(".candidate[open]")?.innerText.includes("Relevance")');
  await choose(".inspector-grid select", "excluded");
  await until('!document.querySelector(".candidate")');
  await click("Benchmarks");
  await until('document.body.innerText.includes("No benchmark runs yet.")');
  if (process.argv.includes("--archived-report")) {
    execFileSync(".venv/bin/python", ["-c", `
import hashlib, os, sqlite3
from pathlib import Path
from datetime import datetime, UTC
workspace = hashlib.sha256(os.environ["CONTEXTFORGE_TOKEN"].encode()).hexdigest()
report = Path("benchmarks/results/heldout.json").read_text()
with sqlite3.connect(Path(os.environ["CONTEXTFORGE_DATA"]) / "contextforge.sqlite") as db:
    db.execute("INSERT INTO benchmark_runs VALUES(?,?,?,?,?)",
               ("browser-archived-heldout", workspace, "complete", datetime.now(UTC).isoformat(), report))
`], { stdio: "pipe" });
    await click("New chat");
    await click("Benchmarks");
    await until('Boolean(document.querySelector(".recharts-wrapper"))');
    const report = JSON.parse(readFileSync("benchmarks/results/heldout.json", "utf8"));
    await until(`document.querySelector(".metrics-grid").innerText.includes(${JSON.stringify((report.retrieval_p95 * 1000).toFixed(1) + " ms")})`);
    const samples = report.rows.filter(row => row.mode === "equal" && row.status === "ok" && row.strategy === "contextforge");
    const meanRecall = (samples.reduce((sum, row) => sum + row.packed_recall, 0) / samples.length * 100).toFixed(1) + "%";
    await choose(".chart-header select", "recall");
    await choose(".chart-header label:nth-child(2) select", "equal");
    await js('document.querySelector(".chart summary").click()');
    await until(`Array.from(document.querySelectorAll(".chart tbody tr")).some(row =>
      row.cells[0].textContent === "ContextForge" && row.cells[1].textContent === ${JSON.stringify(meanRecall)} &&
        row.cells[2].textContent === ${JSON.stringify(String(samples.length))})`);
    console.log("Browser chart, recorded performance and comparison filters matched the archived held-out report");
  }
  await click("New chat");
  await until('document.activeElement.id === "message"');
  await input("#message", "What kind of notebook is in my browser fixture memory? Reply in one short sentence.");
  await js('document.querySelector("#message").dispatchEvent(new KeyboardEvent("keydown",{key:"Enter",shiftKey:true,bubbles:true}))');
  await until('!document.querySelector(".chat-progress")');
  await js('document.querySelector("#message").dispatchEvent(new KeyboardEvent("keydown",{key:"Enter",bubbles:true}))');
  await until('document.querySelector(".chat-progress")?.textContent.includes("Generating response") && document.querySelector(".user-message")?.textContent.includes("notebook")');
  await until('document.querySelector(".assistant-message .markdown")?.textContent.toLowerCase().includes("pine")');
  await until('document.querySelector(".history-group h3")?.textContent === "Today"');
  await clickSelector(".reply-context summary");
  await until('document.querySelector(".reply-context[open] .selected-memories")?.textContent.includes("pine notebook")');
  await until('["Retrieval score", "Prompt tokens (estimated)", "Provider input tokens", "Provider output tokens", "Response latency"].every(label => document.querySelector(".context-details").innerText.includes(label))');
  await until('Number(document.querySelector(".budget meter").value) > 0');

  const original = 'Array.from(document.querySelectorAll(".history-link")).find(b => b.textContent.includes("What kind of notebook"))';
  const answer = await js('document.querySelector(".assistant-message .markdown").textContent');
  await click("New chat");
  await until('document.querySelector(".chat-welcome") && document.activeElement.id === "message"');
  await until('document.querySelectorAll(".history-link").length === 1');
  await js(original + ".click()");
  await until(`document.querySelector(".assistant-message .markdown")?.textContent === ${JSON.stringify(answer)}`);
  await clickSelector(".history-actions button[aria-label^=Rename]");
  await until('document.querySelector("dialog[open] input") === document.activeElement');
  await input('dialog input', "Persistent browser chat");
  await click("Save title");
  await until('document.querySelector(".history-list").innerText.includes("Persistent browser chat") && !document.querySelector("dialog")');
  await click("Memory Explorer");
  await click("Delete");
  await until('document.querySelector("dialog[open]")?.innerText.includes("backups are retained")');
  await click("Delete memory");
  await until('document.body.innerText.includes("No saved memories.")');
  const reopen = 'Array.from(document.querySelectorAll(".history-link")).find(b => b.textContent.includes("Persistent browser chat"))';
  await js(reopen + ".click()");
  await until('Boolean(document.querySelector(".assistant-message"))');
  await clickSelector(".reply-context summary");
  await until('document.querySelector(".reply-context[open]")?.innerText.includes("trace was cleared")');

  // A stored response fixture gives deterministic Markdown coverage independent of model formatting.
  const markdown = [
    "## Markdown fixture", "", "**Bold**", "", "- A list item", "",
    "```python", "print('context')", "```", "",
    '<img src="https://example.test/raw" onerror="window.rawHtmlRan=true">',
    "![external media](https://example.test/markdown.png)",
    "[unsafe](javascript:alert%281%29) [safe](https://example.org/)",
  ].join("\n");
  execFileSync(".venv/bin/python", ["-c", `
import hashlib, os, sqlite3, sys
from pathlib import Path
from datetime import datetime, UTC, timedelta
workspace = hashlib.sha256(os.environ["CONTEXTFORGE_TOKEN"].encode()).hexdigest()
stamp = (datetime.now(UTC) - timedelta(days=3)).isoformat()
with sqlite3.connect(Path(os.environ["CONTEXTFORGE_DATA"]) / "contextforge.sqlite") as db:
    db.execute("INSERT INTO conversations(id,workspace,created,updated,title) VALUES (?,?,?,?,?)",
               ("browser-markdown", workspace, stamp, stamp, "Archived Markdown fixture"))
    db.execute("INSERT INTO messages VALUES (?,?,?,?,?,?)",
               ("browser-markdown-reply", workspace, "browser-markdown", "assistant", sys.argv[1], stamp))
`, markdown], { stdio: "pipe" });
  await send("Page.reload");
  await until('document.querySelector(".chat-welcome") && document.querySelectorAll(".history-group h3").length === 2');
  await click("Archived Markdown fixture");
  await until('document.querySelector(".markdown h2")?.textContent === "Markdown fixture"');
  await until('document.querySelector(".markdown strong")?.textContent === "Bold" && document.querySelector(".markdown ul li").textContent === "A list item"');
  await until('document.querySelector(".markdown pre code")?.textContent.includes("print")');
  await until('!document.querySelector(".markdown img") && !window.rawHtmlRan && document.querySelectorAll(".markdown a").length === 1 && document.querySelector(".markdown a").href === "https://example.org/"');
  await send("Browser.grantPermissions", { origin: new URL(dashboard).origin, permissions: ["clipboardReadWrite", "clipboardSanitizedWrite"] });
  await clickSelector('[aria-label="Copy response"]');
  await until('document.querySelector(".copy-status")?.textContent === "Response copied."');
  const clipboard = await send("Runtime.evaluate", { expression: "navigator.clipboard.readText()", awaitPromise: true, returnByValue: true });
  if (clipboard.result?.result.value !== markdown) throw Error("Copied response did not match the saved Markdown");

  await js(reopen + ".click()");
  await until(`document.querySelector(".assistant-message .markdown")?.textContent === ${JSON.stringify(answer)}`);
  await clickSelector(".reply-context summary");
  await until('document.querySelector(".reply-context[open]")?.innerText.includes("replies generated in this tab")');

  const exited = once(chrome, "exit", { signal: AbortSignal.timeout(10000) });
  void send("Browser.close");
  await exited;
  socket.close();
  await restartBackend();
  await startChrome();
  await until(`Boolean(${reopen} && !${reopen}.disabled && document.querySelector(".chat-welcome"))`);
  await js(reopen + ".click()");
  await until(`document.querySelector(".assistant-message .markdown")?.textContent === ${JSON.stringify(answer)}`);
  await clickSelector('.history-row[data-active] .history-actions button[aria-label^=Delete]');
  await until('document.querySelector("dialog[open]")?.textContent.includes("Saved memories")');
  await click("Delete chat");
  await until('!document.querySelector(".history-list").innerText.includes("Persistent browser chat") && !document.querySelector(".assistant-message")');

  await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await until('document.documentElement.scrollWidth === document.documentElement.clientWidth && getComputedStyle(document.querySelector(".sidebar")).display === "none"');
  await js('document.querySelector(".mobile-toggle").click()');
  await until('document.querySelector(".workspace").inert && document.activeElement.matches(".nav-item")');
  await send("Input.dispatchKeyEvent", { type: "keyDown", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
  await send("Input.dispatchKeyEvent", { type: "keyUp", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
  await until('!document.querySelector(".workspace").inert && document.activeElement.matches(".mobile-toggle")');
  await send("Emulation.clearDeviceMetricsOverride");
  if (browserError) throw Error(browserError);
  console.log("Chrome passed live Ollama, context metrics, Markdown, clipboard, date grouping, keyboard and mobile navigation, memory CRUD, rename and delete. Session and transcript survived refresh and process restarts.");
  if (!process.argv.includes("--skip-benchmark")) {
    await clickSelector(".developer-tools summary");
    await click("Benchmarks");
    await click("Run heldout");
    const longDeadline = Date.now() + 900000;
    while (Date.now() < longDeadline) {
      const runs = await (
        await fetch(process.env.CONTEXTFORGE_SMOKE_API + "/api/v1/benchmarks/results", {
          headers: { Authorization: "Bearer " + process.env.CONTEXTFORGE_TOKEN },
        })
      ).json();
      if (runs[0]?.status === "failed") throw Error("heldout benchmark failed");
      if (runs[0]?.status === "complete") {
        writeFileSync(
          process.env.CONTEXTFORGE_REPORT || process.env.CONTEXTFORGE_DATA + "/heldout.json",
          JSON.stringify(runs[0].result, null, 2) + "\n",
        );
        break;
      }
      await wait(2000);
    }
    await until('Boolean(document.querySelector(".recharts-wrapper"))');
    console.log("Browser persisted benchmark and chart passed");
  }
  await click("Settings");
  await click("Sign out");
  await until('Boolean(document.querySelector("input[type=password]"))');
  await send("Page.reload");
  await until('Boolean(document.querySelector("input[type=password]")) && !document.querySelector(".history-list")');
  console.log("Browser logout persisted after reload");
} finally {
  socket?.close();
  chrome?.kill();
  backend?.kill();
}
