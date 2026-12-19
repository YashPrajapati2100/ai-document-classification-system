import chromium from "@sparticuz/chromium";
import { chromium as pw } from "playwright-core";
const executablePath = await chromium.executablePath();
const browser = await pw.launch({ executablePath, args: chromium.args, headless: true });
const page = await browser.newPage();
await page.setContent("<h1>hello</h1>");
console.log("title ok:", await page.textContent("h1"), "| exe:", executablePath);
await browser.close();
