// @vitest-environment jsdom
import { spawn, type ChildProcess } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";

type Endpoints = typeof import("../api/endpoints");
type ClientModule = typeof import("../api/client");

// Starts the real FastAPI backend and drives it with the same API functions the screens use.
const BACKEND_ROOT = path.resolve(process.cwd(), ".."); // npm test runs in frontend/
const PYTHON = process.env.PYTHON ?? "python3";

let server: ChildProcess | undefined;
let logs = "";
let api: Endpoints;
let client: ClientModule;

function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const probe = net.createServer();
    probe.once("error", reject);
    probe.listen(0, "127.0.0.1", () => {
      const { port } = probe.address() as net.AddressInfo;
      probe.close(() => resolve(port));
    });
  });
}

function reachable(url: string): Promise<boolean> {
  return new Promise((resolve) => {
    const req = http.get(url, (res) => {
      res.resume();
      resolve((res.statusCode ?? 500) < 400);
    });
    req.on("error", () => resolve(false));
    req.setTimeout(2000, () => {
      req.destroy();
      resolve(false);
    });
  });
}

async function waitUntilReachable(url: string, timeoutMs: number): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (await reachable(url)) return;
    await new Promise((resolve) => setTimeout(resolve, 300));
  }
  throw new Error(`The backend did not start. Logs:\n${logs}`);
}

beforeAll(async () => {
  const port = await freePort();
  const base = `http://127.0.0.1:${port}`;
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "dcc-live-"));
  server = spawn(PYTHON, ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", String(port), "--log-level", "warning"], {
    cwd: BACKEND_ROOT,
    env: {
      ...process.env,
      DATABASE_URL: `sqlite:///${path.join(dir, "live.db")}`,
      STORAGE_DIR: path.join(dir, "storage"),
      JWT_SECRET: `live-test-secret-${"x".repeat(40)}`,
      CELERY_EAGER: "1",
      AUTH_MODE: "accounts",
      CORS_ORIGINS: "http://localhost:3000", // jsdom's default origin
      ENVIRONMENT: "development",
      LLM_BASE_URL: "",
      LLM_API_KEY: "",
      LLM_MODEL: "",
    },
  });
  server.stdout?.on("data", (chunk) => { logs += chunk; });
  server.stderr?.on("data", (chunk) => { logs += chunk; });
  await waitUntilReachable(`${base}/openapi.json`, 90_000);
  vi.stubEnv("VITE_API_URL", base);
  api = await import("../api/endpoints");
  client = await import("../api/client");
}, 120_000);

afterAll(() => {
  server?.kill();
});

describe("frontend against the live backend", () => {
  it("runs the workflow through the real HTTP API", async () => {
    const email = `live-${Date.now()}@integration.test`;
    client.setBearerToken(await api.auth.register("Live Co", email, "correct-horse-1"));
    expect((await api.auth.me()).role).toBe("org_admin");

    const invoiceText = "Invoice 7001 amount due 50 usd subtotal vat";
    const invoice = await api.docs.upload(new File([invoiceText], "invoice.txt", { type: "text/plain" }), () => {});
    expect(invoice).toMatchObject({ status: "auto", label: "Invoice", method: "L0" });
    const parking = await api.docs.upload(new File(["Routine notice 900 about the parking garage."], "parking.txt", { type: "text/plain" }), () => {});
    expect(parking.status).toBe("unknown");

    const ids = (await api.docs.list()).map((d) => d.id);
    expect(ids).toEqual(expect.arrayContaining([invoice.id, parking.id]));
    expect((await api.docs.get(invoice.id)).stages.length).toBeGreaterThan(0);

    expect((await api.docs.review(parking.id, { label: "Other", decision: "correct", reason: "No category fits" })).status).toBe("reviewed");
    expect(await api.analytics.summary()).toMatchObject({ total: 2, reviewed: 1 });

    expect((await api.categories.list()).map((c) => c.name)).toContain("Invoice");
    await api.categories.create({ name: "Receipt", description: "", keywords: ["receipt"], auto_threshold: 0.9, unknown_below: 0.5, always_review: false });
    expect((await api.categories.list()).map((c) => c.name)).toContain("Receipt");
    await api.categories.remove("Receipt");

    expect((await api.jobs.list()).every((j) => j.state === "succeeded")).toBe(true);
    expect((await api.docs.download(invoice.id)).size).toBe(invoiceText.length);
    expect(await api.models.list()).toEqual([]);

    const trainError = await api.models.train().catch((e: unknown) => e);
    expect(client.errorMessage(trainError)).toContain("Need at least 3 examples");
    const missing = await api.docs.get(999_999).catch((e: unknown) => e);
    expect(client.errorMessage(missing)).toBe("Document not found");
  }, 60_000);
});
