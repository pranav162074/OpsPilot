import { defineConfig } from "@playwright/test";

import base from "./playwright.config";

/**
 * Records docs/demo's video: `npx playwright test -c playwright.demo.config.ts`, then
 * docs/demo/make.sh turns it into the GIF. Same servers as the browser tests.
 */
export default defineConfig({
  ...base,
  testMatch: "demo.record.ts",
  retries: 0,
  reporter: "list",
  outputDir: "test-results/demo",
  use: {
    ...base.use,
    viewport: { width: 1280, height: 760 },
    video: { mode: "on", size: { width: 1280, height: 760 } },
    trace: "off",
  },
  projects: [{ name: "chromium", use: { viewport: { width: 1280, height: 760 } } }],
});
