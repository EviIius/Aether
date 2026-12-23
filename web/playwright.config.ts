import { defineConfig, devices } from "@playwright/test";
import { fakeAppPort, fakeAppURL } from "./test-runtime";
export default defineConfig({
  testDir: "./tests",
  fullyParallel: false,
  workers: 1,
  timeout: 45000,
  // /design draws every state there is, in React's development build: six seconds on two cores.
  expect: { timeout: 10_000 },
  use: { baseURL: "http://127.0.0.1:5173", trace: "retain-on-failure" },
  reporter: [["list"]],
  projects: [
    {
      name: "chromium",
      use: {
        ...devices["Desktop Chrome"],
        // Optional: a system Chrome on machines without Playwright's download.
        ...(process.env.PW_CHROMIUM_PATH
          ? { launchOptions: { executablePath: process.env.PW_CHROMIUM_PATH } }
          : {}),
      },
    },
    {
      name: "webkit",
      use: { ...devices["iPhone 13"], viewport: { width: 390, height: 844 } },
    },
  ],
  webServer: [
    {
      command:
        "cd .. && . scripts/tool-env.sh && uv run --directory server uvicorn tests.fake_runtime:app --host 127.0.0.1 --port 18080 --workers 1",
      url: "http://127.0.0.1:18080/api/tags",
      reuseExistingServer: false,
    },
    {
      command: `cd .. && . scripts/tool-env.sh && uv run --directory server uvicorn tests.serve_app:app --host 127.0.0.1 --port ${fakeAppPort} --workers 1`,
      url: fakeAppURL + "/api/health",
      reuseExistingServer: false,
    },
    {
      command: "npm run dev -- --port 5173 --strictPort",
      env: { WORKBENCH_E2E: "1" },
      url: "http://127.0.0.1:5173",
      reuseExistingServer: false,
    },
  ],
});
