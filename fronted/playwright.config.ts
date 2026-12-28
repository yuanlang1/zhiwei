import { defineConfig, devices } from "@playwright/test";

const python =
  process.platform === "win32"
    ? "../backend/.venv/Scripts/python.exe"
    : "../backend/.venv/bin/python";

export default defineConfig({
  testDir: "./tests",
  timeout: 60_000,
  workers: 1,
  reporter: "list",
  use: { baseURL: "http://localhost:19301", trace: "retain-on-failure" },
  projects: [
    {
      name: process.env.ZHIWEI_E2E_CHANNEL ?? "chromium",
      use: {
        ...devices["Desktop Chrome"],
        channel: process.env.ZHIWEI_E2E_CHANNEL,
      },
    },
  ],
  webServer: [
    {
      command: `"${python}" tests/support/backend.py`,
      url: "http://127.0.0.1:19302/health",
    },
    {
      command:
        "node node_modules/next/dist/bin/next dev --hostname localhost --port 19301",
      url: "http://localhost:19301",
      env: { ZHIWEI_BACKEND_URL: "http://127.0.0.1:19302" },
      timeout: 120_000,
    },
  ],
});
