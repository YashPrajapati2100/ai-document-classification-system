import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as endpoints from "./api/endpoints";
import App from "./App";

vi.mock("./api/endpoints", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./api/endpoints")>();
  return {
    ...actual,
    auth: { ...actual.auth, me: vi.fn() },
    analytics: { summary: vi.fn() },
    review: { summary: vi.fn() },
  };
});

beforeEach(() => {
  vi.mocked(endpoints.auth.me).mockResolvedValue({ id: 1, email: "local@localhost", role: "org_admin", tenant_id: 1 } as endpoints.Me);
  vi.mocked(endpoints.analytics.summary).mockResolvedValue({
    total: 0, by_status: {}, by_method: {}, reviewed: 0, reviewer_agreement: null,
  });
});

describe("open mode", () => {
  it("opens straight to the dashboard with no sign-in step", async () => {
    render(<MemoryRouter initialEntries={["/"]}><App /></MemoryRouter>);
    expect(await screen.findByRole("link", { name: "Upload" })).toBeInTheDocument();
    expect(screen.getByText("local@localhost")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /sign in/i })).not.toBeInTheDocument();
  });
});
