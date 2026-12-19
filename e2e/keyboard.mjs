// Keyboard-only check in open mode: Tab through the navigation and confirm each link gets focus and shows a focus ring.
import chromium from "@sparticuz/chromium";
import { chromium as pw } from "playwright-core";

const BASE = process.env.APP_URL ?? "http://localhost:5173";
const browser = await pw.launch({ executablePath: await chromium.executablePath(), args: chromium.args, headless: true });
const page = await (await browser.newContext()).newPage();
page.setDefaultTimeout(30000);
await page.goto(`${BASE}/`);
await page.getByRole("link", { name: "Overview" }).waitFor();
await page.focus("body");
const nav = [];
for (let i = 0; i < 12; i++) {
  await page.keyboard.press("Tab");
  nav.push(await page.evaluate(() => {
    const el = document.activeElement;
    return { tag: el.tagName, text: (el.textContent || "").trim().slice(0, 40), ring: getComputedStyle(el).outlineStyle };
  }));
}
const links = nav.filter((s) => s.tag === "A");
console.log("keyboard reached navigation links:", links.map((l) => l.text).join(", "));
const failures = [];
for (const want of ["Overview", "Upload", "Documents", "Review queue"]) {
  if (!links.some((l) => l.text.includes(want))) failures.push(`navigation link not reached by keyboard: ${want}`);
}
if (links.some((l) => l.ring === "none")) failures.push("a focused link shows no focus ring");
await browser.close();
console.log(failures.length ? `keyboard check FAILED: ${failures.join("; ")}` : "keyboard check passed");
process.exit(failures.length ? 1 : 0);
