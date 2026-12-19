// Accessibility audit with axe-core in headless Chromium. Runs against the signed-in app and the public pages.
import chromium from "@sparticuz/chromium";
import { chromium as pw } from "playwright-core";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const BASE = process.env.APP_URL ?? "http://localhost:5173";
const axeSource = fs.readFileSync(path.join(here, "node_modules", "axe-core", "axe.min.js"), "utf8");
const browser = await pw.launch({ executablePath: await chromium.executablePath(), args: chromium.args, headless: true });
const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
const page = await context.newPage();
page.setDefaultTimeout(30000);


const pages = ["/", "/upload",
  "/documents", "/review", "/categories", "/models", "/audit", "/users"];
const report = [];
for (const route of pages) {
  await page.goto(`${BASE}${route}`);
  await page.waitForLoadState("networkidle");
  await page.addScriptTag({ content: axeSource });
  const result = await page.evaluate(async () => {
    const r = await window.axe.run(document, { resultTypes: ["violations"] });
    return r.violations.map((v) => ({ id: v.id, impact: v.impact, help: v.help, nodes: v.nodes.length,
      sample: v.nodes.slice(0, 2).map((n) => n.target.join(" ")),
      details: v.nodes.slice(0, 2).map((n) => ({ text: (n.html || "").slice(0, 120), fg: n.any[0]?.data?.fgColor, bg: n.any[0]?.data?.bgColor, ratio: n.any[0]?.data?.contrastRatio })) }));
  });
  report.push({ route, violations: result });
  console.log(route, result.length ? result.map((v) => `${v.id}(${v.impact},${v.nodes})`).join(" ") : "no violations");
}
await browser.close();
fs.writeFileSync(path.join(here, "a11y-report.json"), JSON.stringify(report, null, 2));
const total = report.reduce((n, r) => n + r.violations.length, 0);
console.log(`pages: ${report.length}, rule violations: ${total}`);
