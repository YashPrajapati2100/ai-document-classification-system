import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as endpoints from "../api/endpoints";
import DocumentDetailPage from "./DocumentDetailPage";

vi.mock("../api/endpoints", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/endpoints")>();
  return {
    ...actual,
    docs: { ...actual.docs, get: vi.fn(), review: vi.fn(), reviews: vi.fn() },
    categories: { list: vi.fn() },
  };
});

function detail(overrides: Partial<endpoints.DocDetail> = {}): endpoints.DocDetail {
  return {
    id: 7, filename: "invoice.txt", status: "review", label: "Invoice", confidence: 0.6, method: "L1",
    evidence: "", reason: "", final_label: "", excerpt: "Amount due 50 usd", model_version: 1, stages: [],
    ...overrides,
  };
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/documents/7"]}>
      <Routes>
        <Route path="/documents/:id" element={<DocumentDetailPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(endpoints.docs.get).mockResolvedValue(detail());
  vi.mocked(endpoints.categories.list).mockResolvedValue([
    { name: "Invoice", description: "", keywords: [], auto_threshold: 0.9, unknown_below: 0.5, always_review: false },
    { name: "Contract", description: "", keywords: [], auto_threshold: 0.9, unknown_below: 0.5, always_review: false },
  ]);
  vi.mocked(endpoints.docs.reviews).mockResolvedValue([]);
  vi.mocked(endpoints.docs.review).mockResolvedValue({ ...detail(), status: "reviewed", final_label: "Invoice" } as endpoints.Doc);
});

describe("review decisions", () => {
  it("approves the classifier's label with an explicit approve decision", async () => {
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Approve Invoice" }));
    await waitFor(() => expect(endpoints.docs.review).toHaveBeenCalledWith(7, { decision: "approve" }));
  });

  it("will not correct a prediction without a reason", async () => {
    renderPage();
    fireEvent.change(await screen.findByLabelText("Correct to"), { target: { value: "Contract" } });
    fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
    expect(await screen.findByText("Give a reason when you correct the classifier's label.")).toBeInTheDocument();
    expect(endpoints.docs.review).not.toHaveBeenCalled();
  });

  it("sends a correction with its reason and shows the review history", async () => {
    vi.mocked(endpoints.docs.reviews).mockResolvedValue([{
      id: 3, reviewer_email: "reviewer@example.test", decision: "correct", previous_label: "Invoice", label: "Contract",
      reason: "A supply agreement", comment: "", created_at: "2026-11-16T09:00:00+00:00",
    }]);
    renderPage();
    fireEvent.change(await screen.findByLabelText("Correct to"), { target: { value: "Contract" } });
    fireEvent.change(screen.getByLabelText("Reason for the correction"), { target: { value: "A supply agreement" } });
    fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
    await waitFor(() => expect(endpoints.docs.review).toHaveBeenCalledWith(7, expect.objectContaining({
      label: "Contract", decision: "correct", reason: "A supply agreement",
    })));
    expect(await screen.findByText("reviewer@example.test")).toBeInTheDocument();
    expect(screen.getByText(/classifier said Invoice/)).toBeInTheDocument();
  });
});
