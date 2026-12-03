// Captures the running app into docs/screenshots with Playwright. Run with node directly:
//   node frontend/e2e/screenshots.mjs
// Requires P50_BASE_URL, P50_OPERATOR_KEY, P50_STEWARD_KEY, P50_READER_KEY and P50_SCREENSHOT_DIR in the environment.
import { chromium } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { join } from "node:path";

const baseURL = process.env.P50_BASE_URL || "http://127.0.0.1:5250";
const outDir = process.env.P50_SCREENSHOT_DIR;
const keys = { operator: process.env.P50_OPERATOR_KEY, approver: process.env.P50_STEWARD_KEY, reader: process.env.P50_READER_KEY };
if (!outDir || !keys.operator || !keys.approver || !keys.reader) {
  console.error("Missing P50_SCREENSHOT_DIR or keys");
  process.exit(2);
}
mkdirSync(outDir, { recursive: true });

const shots = [];
async function snap(page, name) {
  const file = join(outDir, name);
  await page.screenshot({ path: file, fullPage: true });
  shots.push(name);
}

async function connect(page, key) {
  await page.goto(baseURL);
  await page.getByLabel("API key").fill(key);
  await page.getByRole("button", { name: "Connect" }).click();
  await page.getByText("Connected workspace").waitFor();
}

async function runScenario(page, scenario) {
  await page.getByLabel("Scenario").selectOption(scenario);
  await page.getByRole("button", { name: "Run supervised task" }).click();
  await page.getByRole("status").filter({ hasText: /completed|pending|failed|needs|denied|rejected|timed/ }).first().waitFor({ timeout: 20000 });
}

const browser = await chromium.launch();
try {
  const operator = await browser.newContext({ viewport: { width: 1440, height: 1100 }, reducedMotion: "reduce" });
  const page = await operator.newPage();
  await connect(page, keys.operator);
  await snap(page, "01-flow-lab-ready.png");

  await runScenario(page, "injection");
  await snap(page, "02-injected-document-flagged.png");

  await runScenario(page, "email");
  await page.getByRole("heading", { name: "Approval prompts" }).scrollIntoViewIfNeeded();
  await snap(page, "03-approval-prompt-pending.png");

  await runScenario(page, "egress");
  await snap(page, "04-egress-denied-by-policy.png");

  await runScenario(page, "unknown");
  await snap(page, "05-unknown-outcome-reconcile.png");

  const approverCtx = await browser.newContext({ viewport: { width: 1440, height: 1100 }, reducedMotion: "reduce" });
  const approverPage = await approverCtx.newPage();
  await connect(approverPage, keys.approver);
  await approverPage.getByRole("button", { name: /Approvals/ }).click();
  await approverPage.getByRole("heading", { name: "Approval queue" }).waitFor();
  await snap(approverPage, "06-approval-queue.png");

  await approverPage.getByRole("button", { name: "Run History" }).click();
  await approverPage.getByRole("heading", { name: "Run history" }).waitFor();
  await snap(approverPage, "07-run-history.png");

  await approverPage.getByRole("button", { name: "About this Project" }).click();
  await approverPage.getByRole("heading", { name: "About this Project" }).waitFor();
  await snap(approverPage, "08-knowledge-about.png");

  await approverPage.getByRole("button", { name: "Code Explained" }).click();
  await approverPage.getByRole("tab", { name: "gateway.py" }).click();
  await approverPage.getByText("class Gateway").waitFor({ timeout: 10000 });
  await snap(approverPage, "09-code-explained.png");

  await approverPage.getByRole("button", { name: "API Explorer" }).click();
  await approverPage.getByRole("heading", { name: "API Explorer" }).waitFor();
  await snap(approverPage, "10-api-explorer.png");

  await approverPage.getByRole("button", { name: "Check My Understanding" }).click();
  await approverPage.getByRole("heading", { name: "Check My Understanding" }).waitFor();
  await snap(approverPage, "11-check-my-understanding.png");

  const reader = await browser.newContext({ viewport: { width: 390, height: 844 }, reducedMotion: "reduce" });
  const readerPage = await reader.newPage();
  await connect(readerPage, keys.reader);
  await snap(readerPage, "12-phone-width-reader.png");
  console.log(JSON.stringify({ screenshots: shots.length, files: shots }));
} finally {
  await browser.close();
}
