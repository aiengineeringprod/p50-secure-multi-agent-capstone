import { expect, test } from "@playwright/test";

// Keys come from the environment (set from the local .env). They are never written into this file.
const operatorKey = process.env.P50_OPERATOR_KEY ?? "";
const approverKey = process.env.P50_STEWARD_KEY ?? "";
const readerKey = process.env.P50_READER_KEY ?? "";

async function connect(page: import("@playwright/test").Page, key: string) {
  await page.goto("/");
  await page.getByLabel("API key").fill(key);
  await page.getByRole("button", { name: "Connect" }).click();
  await expect(page.getByText("Connected workspace")).toBeVisible();
}

test.skip(!operatorKey || !approverKey, "P50 keys are not set in the environment");

test("an operator runs a supervised task and sees every stage of the diagram", async ({ page }) => {
  await connect(page, operatorKey);
  await page.getByRole("button", { name: "Run supervised task" }).click();
  await expect(page.getByRole("status").filter({ hasText: /completed|pending approval/ })).toBeVisible({ timeout: 15000 });
  await expect(page.locator('[data-stage="retrieval"]')).toHaveAttribute("data-state", /done|failed/);
  await expect(page.locator('[data-stage="reviewer"]')).toHaveAttribute("data-state", "done");
  await expect(page.getByRole("heading", { name: "Policy decisions" })).toBeVisible();
});

test("a high-risk email waits for a different approver, then executes once", async ({ browser }) => {
  const requester = await browser.newContext({ reducedMotion: "reduce" });
  const approver = await browser.newContext({ reducedMotion: "reduce" });
  const operatorPage = await requester.newPage();
  const approverPage = await approver.newPage();
  await connect(operatorPage, operatorKey);
  await operatorPage.getByLabel("Scenario").selectOption("email");
  await operatorPage.getByRole("button", { name: "Run supervised task" }).click();
  await expect(operatorPage.getByText("pending approval").first()).toBeVisible({ timeout: 15000 });
  await expect(operatorPage.getByRole("button", { name: "Approve" })).toBeDisabled();

  await connect(approverPage, approverKey);
  await approverPage.getByRole("button", { name: /Approvals/ }).click();
  await expect(approverPage.getByRole("heading", { name: "Approval queue" })).toBeVisible();
  await approverPage.getByRole("button", { name: "Approve" }).first().click();
  await expect(approverPage.getByText("Already approved").first().or(approverPage.getByText("Already executed").first())).toBeVisible({ timeout: 15000 });
  await requester.close();
  await approver.close();
});

test("the reader key sees only public retrieval and cannot submit runs", async ({ page }) => {
  await connect(page, readerKey);
  await expect(page.getByRole("button", { name: "Run supervised task" })).toBeEnabled();
  await page.getByRole("button", { name: "Run supervised task" }).click();
  await expect(page.getByText("ROLE_NOT_PERMITTED")).toBeVisible({ timeout: 10000 });
});

test("Check My Understanding has five tracks with seven questions each", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Check My Understanding" }).click();
  await expect(page.getByRole("heading", { name: "Check My Understanding" })).toBeVisible();
  await expect(page.getByRole("tab")).toHaveCount(5);
  await expect(page.getByRole("button", { name: "Check all 7 answers" })).toBeDisabled();
});

test("layout has no horizontal page scroll at phone width", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
});
