import { execFileSync, spawn } from "node:child_process";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { setTimeout as wait } from "node:timers/promises";
const dir = mkdtempSync("/tmp/contextforge-chrome-");
const dashboard = process.env.CONTEXTFORGE_SMOKE_UI + "/";
const chrome = spawn(
  "/usr/bin/google-chrome",
  [
    "--headless",
    "--disable-background-networking",
    "--no-proxy-server",
    "--disable-sync",
    "--no-first-run",
    "--disable-extensions",
    "--remote-debugging-port=0",
    "--user-data-dir=" + dir,
    dashboard,
  ],
  { stdio: "ignore" },
);
let socket;
try {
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
  let id = 0;
  const pending = new Map();
  let browserError;
  socket.onmessage = (e) => {
    let m = JSON.parse(e.data);
    if (m.id) pending.get(m.id)?.(m);
    if (m.method === "Runtime.exceptionThrown") {
      const details = m.params.exceptionDetails;
      browserError = details.exception?.description || details.text;
    }
  };
  const send = (method, params = {}) =>
    new Promise((r) => {
      let key = ++id;
      pending.set(key, (message) => {
        pending.delete(key);
        r(message);
      });
      socket.send(JSON.stringify({ id: key, method, params }));
    });
  const js = async (expression) =>
    (await send("Runtime.evaluate", { expression, returnByValue: true })).result
      .result.value;
  const until = async (expr, allowAlert = false) => {
    for (let i = 0; i < 600; i++) {
      if (browserError) throw Error(browserError);
      if (await js(expr)) return;
      const alert = await js('document.querySelector("[role=alert]")?.textContent');
      if (alert && !allowAlert) throw Error(alert);
      await wait(150);
    }
    throw Error("Timed out: " + expr);
  };
  const click = async (name) => {
    let expr =
      'Array.from(document.querySelectorAll("button")).find(b=>b.textContent.trim()===' +
      JSON.stringify(name) +
      " && !b.disabled)";
    await until("Boolean(" + expr + ")");
    await js(expr + ".click()");
  };
  const choose = async (sel, v) => {
    await js(`(()=>{const el=document.querySelector(${JSON.stringify(sel)});el.value=${JSON.stringify(v)};el.dispatchEvent(new Event("change",{bubbles:true}));})()`);
  };
  const input = async (sel, v) => {
    await js(
      `(()=>{const el=document.querySelector(${JSON.stringify(sel)});Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el),"value").set.call(el,${JSON.stringify(v)});el.dispatchEvent(new Event("input",{bubbles:true}));})()`,
    );
  };
  await send("Runtime.enable");
  await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
  await until('document.body?.innerText.includes("Playground")');
  await until('document.body.innerText.includes("Backend ready")');
  await until('document.documentElement.scrollWidth === document.documentElement.clientWidth && document.querySelector(".sidebar-collapse").checkVisibility()');
  await click("Collapse sidebar");
  await until('Boolean(document.querySelector(".shell.compact"))');
  await js('document.querySelector(\'button[aria-label="Expand sidebar"]\').click()');
  await js('document.querySelector(\'button[aria-label="Switch to light mode"]\').click()');
  await until('document.documentElement.dataset.theme === "light" && localStorage.getItem("theme") === "light"');
  await js('document.querySelector(\'button[aria-label="Switch to dark mode"]\').click()');
  await click("Settings");
  await until('document.activeElement === document.querySelector("h1")');
  await until('Boolean(document.querySelector("input[type=password]"))');
  await input("input[type=password]", "invalid-browser-workspace-token");
  await click("Save settings");
  await until('document.querySelector("[role=alert]")?.textContent.includes("workspace token")', true);
  if (await js('sessionStorage.getItem("workspace")')) throw Error("Invalid token was persisted");
  await input("input[type=password]", process.env.CONTEXTFORGE_TOKEN);
  await js('document.querySelector(".settings button").click()');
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
  await click("Context Inspector");
  await input("textarea", "pine notebook");
  await click("Inspect context");
  await until('document.querySelector(".candidate")?.textContent.includes("selected")');
  await until('Number(document.querySelector(".budget meter").value) > 0');
  await js('document.querySelector(".candidate summary").click()');
  await until('document.querySelector(".candidate[open]")?.innerText.includes("Relevance")');
  await choose(".inspector-grid select", "excluded");
  await until('!document.querySelector(".candidate")');
  await click("Memory Explorer");
  await click("Delete");
  await until('document.querySelector("dialog[open]")?.innerText.includes("backups are retained")');
  await click("Delete memory");
  await until('document.body.innerText.includes("No saved memories.")');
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
    await click("Playground");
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
  await click("Playground");
  await input("textarea", "What is a memory index? Answer in one short sentence.");
  await js('document.querySelector("textarea").dispatchEvent(new KeyboardEvent("keydown",{key:"Enter",ctrlKey:true,bubbles:true}))');
  await until('Boolean(document.querySelector(".assistant-message .content-text")?.textContent.trim())');
  await until('document.querySelector(".history-list button")?.textContent.includes("What is a memory index?")');
  await click("Inspect reply context");
  await until('Boolean(document.querySelector(".budget meter"))');
  await click("Playground");
  await click("New conversation");
  await until('document.querySelector(".chat-welcome")?.textContent.includes("Start a conversation")');
  await js('document.querySelector(".history-list button").click()');
  await until('Boolean(document.querySelector(".assistant-message .content-text")?.textContent.trim())');

  await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await until('document.documentElement.scrollWidth === document.documentElement.clientWidth && getComputedStyle(document.querySelector(".sidebar")).display === "none"');
  await js('document.querySelector(".mobile-toggle").click()');
  await until('document.querySelector(".workspace").inert && document.activeElement.matches(".nav-item")');
  await send("Input.dispatchKeyEvent", { type: "keyDown", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
  await send("Input.dispatchKeyEvent", { type: "keyUp", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
  await until('!document.querySelector(".workspace").inert && document.activeElement.matches(".mobile-toggle")');
  await send("Emulation.clearDeviceMetricsOverride");
  if (browserError) throw Error(browserError);
  console.log("Browser auth, theme, sidebar, mobile keyboard, memory CRUD, filters, revisions, retrieval, live chat and history passed");
  if (!process.argv.includes("--skip-benchmark")) {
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
} finally {
  socket?.close();
  chrome.kill();
}
