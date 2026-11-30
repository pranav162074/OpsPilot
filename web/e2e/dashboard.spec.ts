import { expect, test, type Page } from "@playwright/test";

const MOCK_API = "http://127.0.0.1:3199";
const RESPONDER = "ops_responder_key_0123456789abcdef";
const VIEWER = "ops_viewer_key_0123456789abcdefghij";
const INCIDENT = "11111111-1111-4111-8111-000000000001";

test.beforeEach(async ({ request }) => {
  await request.post(`${MOCK_API}/__reset`);
});

/** Our error messages. (Next.js keeps an empty role="alert" route announcer on every page) */
const alert = (page: Page) => page.locator('[role="alert"]:not(#__next-route-announcer__)');

async function signIn(page: Page, key = RESPONDER) {
  await page.goto("/login");
  await page.getByLabel("API key").fill(key);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByTestId("workspace")).toHaveText("Acme Payments");
}

test.describe("signing in", () => {
  test("sends you to sign in, refuses a bad key, and keeps the good one out of reach of scripts", async ({
    page,
    context,
  }) => {
    await page.goto("/incidents");
    await expect(page).toHaveURL(/\/login$/);

    await page.getByLabel("API key").fill("not-a-key");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(alert(page)).toContainText("doesn't look like an OpsPilot API key");

    await page.getByLabel("API key").fill("ops_wrong_key_000000000000000000");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(alert(page)).toContainText("didn't accept that key");

    await signIn(page);
    const [cookie] = await context.cookies();
    expect(cookie).toMatchObject({ name: "opspilot_session", httpOnly: true, sameSite: "Strict" });
    // Page scripts can't see it: an XSS bug couldn't steal the key
    expect(await page.evaluate(() => document.cookie)).not.toContain("ops_");

    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page).toHaveURL(/\/login$/);
    expect(await context.cookies()).toHaveLength(0);
  });
});

test.describe("asking", () => {
  test("streams each step as it happens, then the answer with numbered sources", async ({ page, request }) => {
    await signIn(page);
    await page.getByLabel("Question").fill("Why is checkout returning 502s?");
    await page.getByRole("button", { name: "Investigate" }).click();

    // A step shows before the answer exists: it's streamed, not loaded at the end
    await expect(page.getByText("Checked recent deploys and changes")).toBeVisible();
    await expect(page.getByTestId("answer")).toHaveCount(0);
    await expect(page.getByRole("status")).toContainText("Investigating");

    const answer = page.getByTestId("answer");
    await expect(answer).toContainText("two minutes after checkout v2.14.0 was deployed");
    // [c:<uuid>] markers became numbers, in order of first mention, never shown raw
    await expect(answer).not.toContainText("[c:");
    await expect(answer.locator("a.cite")).toHaveText(["1", "2", "3", "1", "3"]);
    await expect(answer.locator("strong")).toHaveText("checkout v2.14.0");
    await expect(answer.locator("li")).toHaveCount(2);

    const sources = page.getByRole("region", { name: "Sources" });
    await expect(sources.locator("li")).toHaveCount(3);
    await expect(sources.locator("#source-3")).toContainText("Postgres connection pool runbook");
    await answer.locator("a.cite").first().click();
    await expect(page).toHaveURL(/#source-1$/);

    await expect(page.getByText("5 steps so far")).toHaveCount(0);
    await expect(page.locator(".step")).toHaveCount(5);
    await expect(page.getByText("$0.0086")).toBeVisible();

    // The browser never called the API itself: the server did, with the key
    const sent = (await (await request.get(`${MOCK_API}/__requests`)).json()) as { path: string; auth: string }[];
    const stream = sent.find((r) => r.path === "/v1/investigations/stream");
    expect(stream?.auth).toBe(`Bearer ${RESPONDER}`);
  });

  test("renders an answer quoting HTML as text, running nothing", async ({ page }) => {
    await signIn(page);
    await page.getByLabel("Question").fill("What does the runbook script say?");
    await page.getByRole("button", { name: "Investigate" }).click();
    const answer = page.getByTestId("answer");
    await expect(answer).toContainText('<img src=x onerror="window.__xss=1">');
    await expect(answer.locator("img, script")).toHaveCount(0);
    expect(await page.evaluate(() => (window as unknown as { __xss?: number }).__xss)).toBeUndefined();
  });

  test("shows a failed investigation's error, with the steps it got through", async ({ page }) => {
    await signIn(page);
    await page.getByLabel("Question").fill("Please fail this one");
    await page.getByRole("button", { name: "Investigate" }).click();
    await expect(alert(page)).toHaveText("The model provider returned an error");
    await expect(page.locator(".step")).toHaveCount(4);
  });

  test("a viewer can read but not start investigations", async ({ page }) => {
    await signIn(page, VIEWER);
    await expect(page.getByLabel("Question")).toBeDisabled();
    await expect(page.getByText("This key is a viewer")).toBeVisible();
  });

  test("the stream endpoint refuses other sites and anonymous callers", async ({ request, page }) => {
    const anonymous = await request.post("/api/investigations/stream", {
      headers: { Origin: "http://127.0.0.1:3100" },
      data: { question: "Why?" },
    });
    expect(anonymous.status()).toBe(401);
    await signIn(page);
    const crossSite = await page.request.post("/api/investigations/stream", {
      headers: { Origin: "https://evil.example" },
      data: { question: "Spend their tokens" },
    });
    expect(crossSite.status()).toBe(403);
  });
});

test.describe("incidents", () => {
  test("lists open incidents, filters by status, and shows one with its answer and timeline", async ({ page }) => {
    await signIn(page);
    await page.getByRole("link", { name: "Incidents" }).click();
    const rows = page.locator("table.list tbody tr");
    await expect(rows).toHaveCount(1);
    await expect(rows.first()).toContainText("Checkout 5xx rate above 5%");
    await expect(rows.first()).toContainText("critical");

    await page.getByRole("link", { name: "All" }).click();
    await expect(rows).toHaveCount(2);
    await page.getByRole("link", { name: "Acknowledged" }).click();
    await expect(rows).toHaveCount(1);
    await expect(rows.first()).toContainText("Disk 85% full");

    await page.goto(`/incidents/${INCIDENT}`);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Checkout 5xx rate above 5%");
    await expect(page.getByTestId("answer")).toContainText("ERR_POOL_TIMEOUT");
    const timeline = page.getByRole("region", { name: "Timeline" });
    await expect(timeline).toContainText("Opened");
    await expect(timeline).toContainText("Investigation finished");
  });

  test("acknowledges and resolves, and the timeline records it", async ({ page }) => {
    await signIn(page);
    await page.goto(`/incidents/${INCIDENT}`);
    await page.getByRole("button", { name: "Acknowledge" }).click();
    await expect(page.locator(".title-row .badge").nth(1)).toHaveText("acknowledged");
    await expect(page.getByRole("button", { name: "Acknowledge" })).toHaveCount(0);
    await expect(page.getByRole("region", { name: "Timeline" })).toContainText("Acknowledged · on-call");
    await page.getByRole("button", { name: "Resolve" }).click();
    await expect(page.locator(".title-row .badge").nth(1)).toHaveText("resolved");
  });

  test("tells a viewer they can't, instead of failing silently", async ({ page }) => {
    await signIn(page, VIEWER);
    await page.goto(`/incidents/${INCIDENT}`);
    await page.getByRole("button", { name: "Acknowledge" }).click();
    await expect(alert(page)).toHaveText("This API key's role isn't allowed to do that.");
    await expect(page.locator(".title-row .badge").nth(1)).toHaveText("open");
  });

  test("a missing incident is a 404 page", async ({ page }) => {
    await signIn(page);
    const res = await page.goto("/incidents/11111111-1111-4111-8111-999999999999");
    expect(res?.status()).toBe(404);
  });
});

test.describe("proposed actions", () => {
  test("approves a verified action; an unverified one needs explicit confirmation", async ({ page }) => {
    await signIn(page);
    await page.goto(`/incidents/${INCIDENT}`);
    const [rollback, restart] = [page.getByTestId("action").nth(0), page.getByTestId("action").nth(1)];
    await expect(rollback).toContainText("kubectl rollout undo deployment/checkout");

    await rollback.getByRole("button", { name: "Approve" }).click();
    await expect(rollback).toContainText("approved by on-call");

    await expect(restart.getByRole("note")).toContainText("doesn't appear in any of the sources");
    await restart.getByRole("button", { name: "Approve" }).click();
    await expect(restart.getByRole("alert")).toContainText("To approve it anyway");
    await restart.getByLabel("I checked it").check();
    await restart.getByRole("button", { name: "Approve" }).click();
    await expect(restart).toContainText("approved by on-call");
  });

  test("rejects", async ({ page }) => {
    await signIn(page);
    await page.goto(`/incidents/${INCIDENT}`);
    const restart = page.getByTestId("action").nth(1);
    await restart.getByRole("button", { name: "Reject" }).click();
    await expect(restart).toContainText("rejected by on-call");
  });
});

test.describe("investigations", () => {
  test("lists them and shows how one got its answer, step by step", async ({ page }) => {
    await signIn(page);
    await page.getByRole("link", { name: "Investigations" }).click();
    await page.getByRole("link", { name: "Why is checkout returning 5xx?" }).click();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Why is checkout returning 5xx?");
    await expect(page.getByText("gemini-3.8-flash")).toBeVisible();
    const steps = page.getByRole("region", { name: "Steps" }).locator(".step");
    await expect(steps).toHaveCount(5);
    await steps.nth(2).locator("summary").click();
    await expect(steps.nth(2)).toContainText("0.001 -> 0.18");
  });
});

test("every page sends the security headers", async ({ request }) => {
  const res = await request.get("/login");
  const csp = res.headers()["content-security-policy"] ?? "";
  expect(csp).toContain("frame-ancestors 'none'");
  expect(csp).toContain("object-src 'none'");
  expect(res.headers()["x-frame-options"]).toBe("DENY");
  expect(res.headers()["x-powered-by"]).toBeUndefined();
});
