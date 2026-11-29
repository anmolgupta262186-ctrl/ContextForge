import { spawn } from "node:child_process";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { setTimeout as wait } from "node:timers/promises";
const dir = mkdtempSync("/tmp/contextforge-chrome-");
const dashboard = "http://127.0.0.1:5173/";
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
  const until = async (expr) => {
    for (let i = 0; i < 600; i++) {
      if (browserError) throw Error(browserError);
      if (await js(expr)) return;
      const alert = await js('document.querySelector("[role=alert]")?.textContent');
      if (alert) throw Error(alert);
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
  const input = async (sel, v) => {
    await js(
      `(()=>{const el=document.querySelector(${JSON.stringify(sel)});Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el),"value").set.call(el,${JSON.stringify(v)});el.dispatchEvent(new Event("input",{bubbles:true}));})()`,
    );
  };
  await send("Runtime.enable");
  await until('document.body?.innerText.includes("Playground")');
  await click("Settings");
  await input("input[type=password]", process.env.CONTEXTFORGE_TOKEN);
  await click("Save settings");
  await click("Memory Explorer");
  await input("textarea", "Browser fixture memory: cedar notebook");
  await click("Save memory");
  await until(
    'document.querySelector("article")?.innerText.includes("cedar notebook")',
  );
  await click("Edit & history");
  await until(
    'document.querySelector("pre")?.innerText.includes("No previous revisions.")',
  );
  await input("textarea", "Browser fixture memory: pine notebook");
  await click("Save memory");
  await until(
    'document.querySelector("article")?.innerText.includes("pine notebook")',
  );
  await click("Edit & history");
  await until(
    'document.querySelector("pre")?.innerText.includes("cedar notebook")',
  );
  await click("Cancel edit");
  await click("Context Inspector");
  await input("textarea", "pine notebook");
  await click("Inspect context");
  await until(
    'document.querySelector("article")?.innerText.includes("selected")',
  );
  await click("Memory Explorer");
  await js("window.confirm=()=>true");
  await click("Delete");
  await until('document.body.innerText.includes("No saved memories.")');
  await click("Benchmarks");
  await until('document.body.innerText.includes("No benchmark runs yet.")');
  await click("Playground");
  await input(
    "textarea",
    "What is a memory index? Answer in one short sentence.",
  );
  await click("Send message");
  await until(
    'Array.from(document.querySelectorAll("article")).some(a => a.querySelector("strong")?.textContent === "Assistant" && a.querySelector("p")?.textContent.trim())',
  );
  console.log(
    "Browser settings, create, edit, history, inspection, delete, empty benchmarks and live chat passed",
  );
  if (!process.argv.includes("--skip-benchmark")) {
    await click("Benchmarks");
    await click("Run heldout");
    const longDeadline = Date.now() + 900000;
    while (Date.now() < longDeadline) {
      const runs = await (
        await fetch("http://127.0.0.1:8000/api/v1/benchmarks/results", {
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
