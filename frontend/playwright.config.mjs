import { defineConfig } from "@playwright/test";

const baseURL = "http://127.0.0.1:18081";

export default defineConfig({
  testDir: "./e2e",
  workers: 1,
  use: {
    baseURL,
    launchOptions: { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH },
  },
  webServer: {
    command: "uv run --locked --no-sync python tests/browser_server.py",
    cwd: "..",
    url: baseURL + "/api/v1/health",
    env: {
      PYTHONPATH: ".",
      HF_HUB_OFFLINE: "1",
      CONTEXTFORGE_TOKEN: "fixture-browser-workspace",
      CONTEXTFORGE_ORIGIN: baseURL,
      CONTEXTFORGE_OLLAMA_URL: "http://127.0.0.1:1",
    },
    timeout: 60000,
  },
});
