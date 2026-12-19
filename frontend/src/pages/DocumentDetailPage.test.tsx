import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import * as endpoints from "../api/endpoints";
import DocumentDetailPage from "./DocumentDetailPage";

vi.mock("../api/endpoints", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/endpoints")>();
  return {
    ...actual,
    docs: { ...actual.docs, get: vi.fn(), review: vi.fn() },
    categories: { list: vi.fn() },
  };
});

const detail: endpoints.DocDetail = {
  id: 5, filename: "invoice.txt", status: "review", label: "Invoice", confidence: 0.62, method: "L1",
  evidence: "Invoice 1", reason: "Confidence is in the review band.", final_label: "",
  excerpt: "Invoice 1 amount due 5", model_version: 1,
  stages: [{ method: "L1", label: "Invoice", confidence: 0.62, detail: "" }],
};

describe("DocumentDetailPage", () => {
  it("files the suggested category when a reviewer approves it", async () => {
    vi.mocked(endpoints.docs.get).mockResolvedValue(detail);
    vi.mocked(endpoints.categories.list).mockResolvedValue([
      { name: "Invoice", description: "", keywords: [], auto_threshold: 0.9, unknown_below: 0.5, always_review: false },
    ]);
    vi.mocked(endpoints.docs.review).mockResolvedValue({ ...detail, status: "reviewed", final_label: "Invoice" });
    render(
      <MemoryRouter initialEntries={["/documents/5"]}>
        <Routes>
          <Route path="/documents/:id" element={<DocumentDetailPage />} />
        </Routes>
      </MemoryRouter>,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Approve Invoice" }));
    await waitFor(() => expect(endpoints.docs.review).toHaveBeenCalledWith(5, { decision: "approve" }));
  });
});
