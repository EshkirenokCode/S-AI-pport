import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await expect(
    page.getByRole("button", { name: "Start investigation", exact: true }),
  ).toBeVisible();
});

test("unsaved reply survives switching tickets and reloading", async ({
  page,
}) => {
  await page
    .getByRole("button", { name: "Start investigation", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Approve & execute", exact: true })
    .click();
  await expect(
    page.getByText("Outcome verified", { exact: true }),
  ).toBeVisible();
  await page
    .getByRole("textbox", { name: "Customer reply draft" })
    .fill("A locally preserved reply awaiting review.");
  await page
    .getByRole("button")
    .filter({ hasText: "Webhook deliveries have stopped" })
    .click();
  await page
    .getByRole("button")
    .filter({ hasText: "Paid for Pro, still on Free" })
    .click();
  await expect(
    page.getByRole("textbox", { name: "Customer reply draft" }),
  ).toHaveValue("A locally preserved reply awaiting review.");
  await page.reload();
  await expect(
    page.getByRole("textbox", { name: "Customer reply draft" }),
  ).toHaveValue("A locally preserved reply awaiting review.");
});

test("decline shows final review state and keeps access unchanged", async ({
  page,
}) => {
  await page
    .getByRole("button", { name: "Start investigation", exact: true })
    .click();
  await page.getByRole("button", { name: "Decline", exact: true }).click();
  await expect(page.locator(".run-heading strong")).toHaveText("Needs review");
  await expect(page.locator(".findings")).toContainText("declined");
  await expect(
    page.getByRole("textbox", { name: "Customer reply draft" }),
  ).toHaveValue(/support operator needs to review/);
  await expect(page.locator(".plan-pill")).toHaveText("Free");
});

test("dialog traps focus, closes with Escape, and restores focus", async ({
  page,
}) => {
  const settings = page.getByRole("button", {
    name: "Workspace settings",
    exact: true,
  });
  await settings.click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  for (let i = 0; i < 9; i++) {
    await page.keyboard.press("Tab");
    expect(
      await dialog.evaluate((el) => el.contains(document.activeElement)),
    ).toBe(true);
  }
  await page.keyboard.press("Escape");
  await expect(dialog).not.toBeVisible();
  await expect(settings).toBeFocused();
});

test("session outage has a recovery control without creating extra workspaces", async ({
  page,
}) => {
  let sessions = 0;
  await page.route("**/api/session", (route) =>
    route.fulfill({ status: 503, json: { detail: "Temporarily unavailable" } }),
  );
  await page.route("**/api/demo/session", (route) => {
    sessions++;
    return route.continue();
  });
  await page.reload();
  await expect(page.getByRole("alert")).toHaveText("Temporarily unavailable");
  await expect(
    page.getByRole("button", { name: "Retry connection" }),
  ).toBeVisible();
  expect(sessions).toBe(0);
  await page.unroute("**/api/session");
  await page.getByRole("button", { name: "Retry connection" }).click();
  await expect(
    page.getByRole("button", { name: "Start investigation", exact: true }),
  ).toBeVisible();
});

test("tablet and mobile expose account context without horizontal overflow", async ({
  page,
}) => {
  for (const width of [1024, 768, 390, 320]) {
    await page.setViewportSize({ width, height: 900 });
    await page
      .getByRole("button", { name: "Account details", exact: true })
      .click();
    await expect(
      page.getByRole("complementary", { name: "Account context" }),
    ).toBeVisible();
    await expect(page.locator(".plan-pill")).toHaveText("Free");
    await page.getByRole("button", { name: "Close account details" }).click();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
  }
});

test("workspace, approval and settings meet automated WCAG A/AA checks", async ({
  page,
}) => {
  const check = async () => {
    const result = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
      .analyze();
    expect(
      result.violations.map((v) => ({
        id: v.id,
        nodes: v.nodes.map((n) => ({
          target: n.target,
          summary: n.failureSummary,
        })),
      })),
    ).toEqual([]);
  };
  await check();
  await page
    .getByRole("button", { name: "Start investigation", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Approve & execute", exact: true }),
  ).toBeVisible();
  await check();
  await page
    .getByRole("button", { name: "Workspace settings", exact: true })
    .click();
  await check();
});

test("unavailable live access explains the deployment restriction", async ({
  page,
}) => {
  await page.route("**/api/session", async (route) => {
    const response = await route.fetch();
    await route.fulfill({
      response,
      json: {
        ...(await response.json()),
        live_available: false,
        live_unavailable_reason:
          "Provider access is unavailable from this deployment network.",
      },
    });
  });
  await page.reload();
  await page
    .getByRole("button", { name: "Workspace settings", exact: true })
    .click();
  await expect(page.getByRole("dialog")).toContainText(
    "Provider access is unavailable from this deployment network.",
  );
  const provider = page.getByLabel("Investigation provider", { exact: true });
  await provider.press("ArrowDown");
  await provider.press("Enter");
  await expect(provider).toHaveValue("deterministic");
});

test("failed ticket load can be retried without replacing the workspace", async ({
  page,
}) => {
  const ticketRoute = /\/api\/tickets\/[0-9a-f-]+$/;
  await page.route(ticketRoute, (route) =>
    route.fulfill({
      status: 503,
      json: { detail: "Ticket service unavailable" },
    }),
  );
  await page
    .getByRole("button")
    .filter({ hasText: "Webhook deliveries have stopped" })
    .click();
  await expect(page.getByRole("alert")).toHaveText(
    "Ticket service unavailable",
  );
  await page.unroute(ticketRoute);
  await page.getByRole("button", { name: "Retry ticket" }).click();
  await expect(page.locator("#ticket-workspace h2")).toHaveText(
    "Webhook deliveries have stopped",
  );
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("a failed rerun keeps verified findings and the current draft", async ({
  page,
}) => {
  await page
    .getByRole("button", { name: "Start investigation", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Approve & execute", exact: true })
    .click();
  await expect(
    page.getByText("Outcome verified", { exact: true }),
  ).toBeVisible();
  const reply = page.getByRole("textbox", { name: "Customer reply draft" });
  await reply.fill("Access verified. Please sign in again.");
  await page.route("**/api/tickets/*/runs", (route) =>
    route.fulfill({ status: 429, json: { detail: "The demo is busy." } }),
  );
  await page.getByRole("button", { name: "Run another investigation" }).click();
  await expect(page.getByRole("alert")).toContainText("The demo is busy.");
  await expect(
    page.getByText("Outcome verified", { exact: true }),
  ).toBeVisible();
  await expect(reply).toHaveValue("Access verified. Please sign in again.");
});

test("a pending save cannot overwrite edits made while it is in flight", async ({
  page,
}) => {
  await page
    .getByRole("button")
    .filter({ hasText: "How do I configure webhook retries?" })
    .click();
  await page
    .getByRole("button", { name: "Start investigation", exact: true })
    .click();
  const reply = page.getByRole("textbox", { name: "Customer reply draft" });
  await expect(reply).toBeVisible();
  let release!: () => void;
  let received!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  const requested = new Promise<void>((resolve) => {
    received = resolve;
  });
  let writes = 0;
  await page.route("**/api/runs/*/draft", async (route) => {
    writes++;
    if (writes === 1) {
      received();
      await gate;
    }
    await route.continue();
  });
  await reply.fill("First saved wording.");
  await page.getByRole("button", { name: "Save draft", exact: true }).click();
  await requested;
  await expect(
    page.getByRole("button", { name: "Saving…", exact: true }),
  ).toBeDisabled();
  await reply.fill("Revised wording written during the save.");
  expect(writes).toBe(1);
  release();
  await expect(
    page.getByRole("button", { name: "Save draft", exact: true }),
  ).toBeEnabled();
  await expect(page.locator(".reply-heading > span")).toHaveText(
    "Unsaved changes",
  );
  await expect(reply).toHaveValue("Revised wording written during the save.");
  await page.getByRole("button", { name: "Save draft", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Saved", exact: true }),
  ).toBeVisible();
  expect(writes).toBe(2);
  await page.evaluate(() => sessionStorage.clear());
  await page.reload();
  await page
    .getByRole("button")
    .filter({ hasText: "How do I configure webhook retries?" })
    .click();
  await expect(reply).toHaveValue("Revised wording written during the save.");
});

test("an earlier ticket's delayed error does not appear on the selected ticket", async ({
  page,
}) => {
  let release!: () => void;
  let received!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  const requested = new Promise<void>((resolve) => {
    received = resolve;
  });
  await page.route("**/api/tickets/*/runs", async (route) => {
    received();
    await gate;
    await route.fulfill({
      status: 503,
      json: { detail: "First ticket request failed" },
    });
  });
  await page
    .getByRole("button", { name: "Start investigation", exact: true })
    .click();
  await requested;
  await page
    .getByRole("button")
    .filter({ hasText: "Webhook deliveries have stopped" })
    .click();
  await expect(page.locator("#ticket-workspace h2")).toHaveText(
    "Webhook deliveries have stopped",
  );
  release();
  await expect(
    page.getByRole("button", { name: "Start investigation", exact: true }),
  ).toBeEnabled();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("a delayed poll cannot undo a declined repair on screen", async ({
  page,
}) => {
  await page
    .getByRole("button", { name: "Start investigation", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Decline", exact: true }),
  ).toBeVisible();
  let release!: () => void;
  let received!: () => void;
  let delayed = false;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  const requested = new Promise<void>((resolve) => {
    received = resolve;
  });
  await page.route(/\/api\/runs\/[0-9a-f-]+$/, async (route) => {
    const response = await route.fetch();
    const snapshot = await response.json();
    if (!delayed && snapshot.status === "waiting_for_approval") {
      delayed = true;
      received();
      await gate;
    }
    await route.fulfill({ response, json: snapshot });
  });
  await requested;
  await page.getByRole("button", { name: "Decline", exact: true }).click();
  await expect(page.locator(".run-heading strong")).toHaveText("Needs review");
  const staleResponse = page.waitForResponse(async (response) => {
    if (!/\/api\/runs\/[0-9a-f-]+$/.test(response.url())) return false;
    return (await response.json()).status === "waiting_for_approval";
  });
  release();
  await (await staleResponse).finished();
  await page.evaluate(
    () =>
      new Promise<void>((resolve) =>
        requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
      ),
  );
  await expect(page.locator(".run-heading strong")).toHaveText("Needs review");
  await expect(
    page.getByRole("button", { name: "Approve & execute", exact: true }),
  ).toHaveCount(0);
});
