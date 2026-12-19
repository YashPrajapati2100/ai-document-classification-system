// End-to-end test in headless Chromium, in open mode: the app opens straight to the dashboard. Upload and review run
// through the real screens.
import chromium from "@sparticuz/chromium";
import { chromium as pw } from "playwright-core";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const BASE = process.env.APP_URL ?? "http://localhost:5173";
const results = [];
const browser = await pw.launch({ executablePath: await chromium.executablePath(), args: chromium.args, headless: true });
const page = await (await browser.newContext()).newPage();
page.setDefaultTimeout(30000);

async function step(name, fn) {
  try { await fn(); results.push({ step: name, result: "PASS" }); console.log("PASS", name); }
  catch (e) { results.push({ step: name, result: "FAIL", detail: e.message.split("\n")[0] }); console.log("FAIL", name, "-", e.message.split("\n")[0]); throw e; }
}

const memo = path.join(here, "e2e-memo.txt");
fs.writeFileSync(memo, "Quarterly memo about the parking garage closure.\n");
const invoice = path.join(here, "..", "sample_documents", "invoice-txt.txt");

async function uploadAndWait(file, name) {
  await page.goto(`${BASE}/upload`);
  await page.locator('input[type="file"]').setInputFiles(file);
  const row = page.locator("tr", { hasText: name });
  await row.waitFor();
  await page.waitForFunction((n) => {
    const r = [...document.querySelectorAll("tr")].find((tr) => tr.textContent.includes(n));
    return r && !/Uploading|Queued|Processing/.test(r.textContent);
  }, name);
  return row;
}

await step("the app opens to the dashboard without a sign-in step", async () => {
  await page.goto(`${BASE}/`);
  await page.getByRole("link", { name: "Overview" }).waitFor();
  if (await page.getByRole("button", { name: /sign in/i }).count()) throw new Error("a sign-in button is shown");
  await page.screenshot({ path: path.join(here, "screens", "01-dashboard.png"), fullPage: true });
});
await step("upload a document and see it classified", async () => {
  const row = await uploadAndWait(invoice, "invoice-txt.txt");
  await page.screenshot({ path: path.join(here, "screens", "02-upload.png"), fullPage: true });
  if (!(await row.textContent()).includes("Invoice")) throw new Error("the invoice was not labelled Invoice");
});
await step("review an unknown document through the screen", async () => {
  await uploadAndWait(memo, "e2e-memo.txt");
  await page.goto(`${BASE}/review`);
  await page.getByRole("link", { name: "e2e-memo.txt" }).click();
  await page.waitForURL(/\/documents\/\d+/);
  await page.locator("#label").selectOption("Claim Form");
  await page.getByRole("button", { name: "Save category" }).click();
  await page.getByText("is filed as Claim Form").waitFor();
  await page.screenshot({ path: path.join(here, "screens", "03-review.png"), fullPage: true });
});
await browser.close();
fs.writeFileSync(path.join(here, "results.json"), JSON.stringify(results, null, 2));
const failed = results.filter((r) => r.result !== "PASS").length;
console.log(`${results.length - failed}/${results.length} browser steps passed`);
process.exit(failed ? 1 : 0);
