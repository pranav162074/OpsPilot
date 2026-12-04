import { expect, test, type Page } from "@playwright/test";

/**
 * Records the demo video (docs/demo/): signing in, an investigation streaming step by step
 * to a cited answer, the incident it belongs to with its timeline, approving the proposed
 * rollback, and how the answer was reached. Not a test: run with playwright.demo.config.ts.
 *
 * Against the mock API by default (scripted, offline). DEMO_API_KEY and a running stack
 * (OPSPILOT_API_URL for `next start`) record a real one; see docs/demo/README.md.
 */
const KEY = process.env.DEMO_API_KEY ?? "ops_responder_key_0123456789abcdef";
const INCIDENT = process.env.DEMO_INCIDENT ?? "11111111-1111-4111-8111-000000000001";
const QUESTION = process.env.DEMO_QUESTION ?? "Why is checkout returning 502s?";

/** A pause the viewer can read in */
const beat = (page: Page, ms = 1200) => page.waitForTimeout(ms);

async function type(page: Page, label: string, text: string) {
  const field = page.getByLabel(label);
  await field.click();
  await field.pressSequentially(text, { delay: 35 });
}

test("demo", async ({ page, request }) => {
  test.setTimeout(180_000);
  if (!process.env.DEMO_API_KEY) await request.post("http://127.0.0.1:3199/__reset");

  await page.goto("/login");
  await beat(page, 800);
  await type(page, "API key", KEY);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByTestId("workspace")).toBeVisible();
  await beat(page);

  // Ask: the steps stream in as the agent takes them, then the answer with its sources
  await type(page, "Question", QUESTION);
  await beat(page, 500);
  await page.getByRole("button", { name: "Investigate" }).click();
  await expect(page.getByTestId("answer")).toBeVisible({ timeout: 120_000 });
  await beat(page, 2500);
  await page.getByRole("region", { name: "Sources" }).scrollIntoViewIfNeeded();
  await beat(page, 2000);
  await page.getByTestId("answer").locator("a.cite").first().click();
  await beat(page, 1500);

  // The incident: its answer, timeline, and a rollback waiting for a person
  await page.goto(`/incidents/${INCIDENT}`);
  await beat(page, 2000);
  const action = page.getByTestId("action").first();
  await action.scrollIntoViewIfNeeded();
  await beat(page, 1500);
  await action.getByRole("button", { name: "Approve" }).click();
  await expect(action).toContainText("approved");
  await beat(page, 1500);
  await page.getByRole("button", { name: "Acknowledge" }).click();
  await beat(page, 1500);
  await page.getByRole("region", { name: "Timeline" }).scrollIntoViewIfNeeded();
  await beat(page, 2000);

  // How an answer was reached: every model call and tool call, with what it returned
  await page.getByRole("link", { name: "Investigations" }).click();
  await beat(page, 1200);
  await page.locator("table.list tbody tr a").first().click();
  const steps = page.getByRole("region", { name: "Steps" }).locator(".step");
  await expect(steps.first()).toBeVisible();
  await steps.nth(2).locator("summary").click();
  await beat(page, 2500);
});
