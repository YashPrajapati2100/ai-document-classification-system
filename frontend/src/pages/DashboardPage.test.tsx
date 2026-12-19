import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import * as endpoints from "../api/endpoints";
import DashboardPage from "./DashboardPage";

let role = "org_admin";

vi.mock("../context/AuthContext", () => ({ useAuth: () => ({ me: { role } }) }));

vi.mock("../api/endpoints", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/endpoints")>();
  return { ...actual, analytics: { summary: vi.fn() }, review: { summary: vi.fn() } };
});

beforeAll(() => {
  // Recharts measures its container with ResizeObserver, which jsdom doesn't provide.
  if (!("ResizeObserver" in globalThis)) {
    (globalThis as unknown as { ResizeObserver: unknown }).ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    };
  }
});

beforeEach(() => {
  role = "org_admin";
  vi.clearAllMocks();
});

describe("DashboardPage", () => {
  it("shows the analytics summary the API returns to administrators", async () => {
    vi.mocked(endpoints.analytics.summary).mockResolvedValue({
      total: 12, by_status: { auto: 7, review: 3, unknown: 1, failed: 1 }, by_method: {},
      reviewed: 4, reviewer_agreement: 0.75,
    });
    render(<MemoryRouter><DashboardPage /></MemoryRouter>);
    expect(await screen.findByText("Waiting for a person")).toBeInTheDocument();
    expect(screen.getByText("Classified automatically")).toBeInTheDocument();
    expect(screen.getByText("75%")).toBeInTheDocument();
  });

  it("shows a reviewer their own queue and never calls admin analytics", async () => {
    role = "reviewer";
    vi.mocked(endpoints.review.summary).mockResolvedValue({ pending: 7, reviewed_by_me: 3 });
    render(<MemoryRouter><DashboardPage /></MemoryRouter>);
    expect(await screen.findByText("Waiting for a person")).toBeInTheDocument();
    expect(screen.getByText("7")).toBeInTheDocument();
    expect(screen.getByText("Reviewed by you")).toBeInTheDocument();
    expect(endpoints.analytics.summary).not.toHaveBeenCalled();
  });

  it("guides a new organization to its first upload instead of an empty chart", async () => {
    vi.mocked(endpoints.analytics.summary).mockResolvedValue({
      total: 0, by_status: {}, by_method: {}, reviewed: 0, reviewer_agreement: null,
    });
    render(<MemoryRouter><DashboardPage /></MemoryRouter>);
    expect(await screen.findByText("No documents yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Upload your first document" })).toHaveAttribute("href", "/upload");
  });
});
