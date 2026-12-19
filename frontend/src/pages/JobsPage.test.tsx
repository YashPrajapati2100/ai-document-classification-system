import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import * as endpoints from "../api/endpoints";
import JobsPage from "./JobsPage";

vi.mock("../api/endpoints", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/endpoints")>();
  return { ...actual, jobs: { list: vi.fn(), retry: vi.fn() } };
});

describe("JobsPage", () => {
  it("retries a failed job", async () => {
    vi.mocked(endpoints.jobs.list).mockResolvedValue([
      { id: 3, document_id: 9, filename: "scan.png", state: "failed", attempts: 1, error: "Tesseract is not installed", status: "failed" },
    ]);
    vi.mocked(endpoints.jobs.retry).mockResolvedValue({
      id: 3, document_id: 9, filename: "scan.png", state: "failed", attempts: 2, error: "", status: "failed",
    });
    render(<MemoryRouter><JobsPage /></MemoryRouter>);
    fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
    await waitFor(() => expect(endpoints.jobs.retry).toHaveBeenCalledWith(3));
  });
});
