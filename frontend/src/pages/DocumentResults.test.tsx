import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import * as endpoints from "../api/endpoints";
import DocumentDetailPage from "./DocumentDetailPage";

vi.mock("../api/endpoints", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/endpoints")>();
  return { ...actual, docs: { ...actual.docs, get: vi.fn() }, categories: { list: vi.fn() } };
});

describe("classification results", () => {
  it("shows the predicted category, confidence, evidence and each classification step", async () => {
    vi.mocked(endpoints.docs.get).mockResolvedValue({
      id: 5, filename: "contract.txt", status: "auto", label: "Contract", confidence: 0.95, method: "L2",
      evidence: "governing law applies", reason: "", final_label: "", excerpt: "Governing law applies to this document.",
      model_version: null, stages: [{ method: "L2", label: "Contract", confidence: 0.95, detail: "" }],
    });
    vi.mocked(endpoints.categories.list).mockResolvedValue([]);
    render(
      <MemoryRouter initialEntries={["/documents/5"]}>
        <Routes>
          <Route path="/documents/:id" element={<DocumentDetailPage />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByRole("heading", { name: "contract.txt" })).toBeInTheDocument();
    expect(screen.getByText(/Method L2, confidence 95%/)).toBeInTheDocument();
    expect(screen.getByText("governing law applies")).toBeInTheDocument();
    expect(screen.getByText(/L2: Contract, 95%/)).toBeInTheDocument();
  });
});
