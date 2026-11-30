import { defineConfig, devices } from "@playwright/test";

const MOCK_API = "http://127.0.0.1:3199";

/**
 * The dashboard, built and served as in production (`next start`), against a mock OpsPilot
 * API (e2e/mock-api.mjs). Run `npm run build` first; CI does.
 */
export default defineConfig({
  testDir: "e2e",
  // One mock API with state: tests run one at a time, each starting from a reset
  workers: 1,
  fullyParallel: false,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: "http://127.0.0.1:3100",
    trace: "retain-on-failure",
    // PLAYWRIGHT_CHANNEL=chrome uses an installed Chrome instead of Playwright's Chromium
    channel: process.env.PLAYWRIGHT_CHANNEL || undefined,
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: "node e2e/mock-api.mjs",
      url: `${MOCK_API}/__requests`,
      reuseExistingServer: !process.env.CI,
    },
    {
      command: "npx next start --port 3100 --hostname 127.0.0.1",
      url: "http://127.0.0.1:3100/login",
      reuseExistingServer: !process.env.CI,
      env: { OPSPILOT_API_URL: MOCK_API, INSECURE_COOKIES: "1" },
    },
  ],
});
