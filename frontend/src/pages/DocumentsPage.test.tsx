import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import * as endpoints from "../api/endpoints";
import DocumentsPage from "./DocumentsPage";

vi.mock("../api/endpoints", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/endpoints")>();
  return { ...actual, docs: { ...actual.docs, list: vi.fn() } };
});

const row = (id: number, filename: string, status: string): endpoints.Doc => ({
  id, filename, status, label: "", confidence: 0.4, method: "", evidence: "", reason: "",
  final_label: "", excerpt: "", model_version: null,
});

describe("DocumentsPage", () => {
  it("lists only the documents that need a person, and filters them by name", async () => {
    vi.mocked(endpoints.docs.list).mockResolvedValue([
      row(1, "invoice.txt", "auto"),
      row(2, "parking.txt", "unknown"),
      row(3, "memo.txt", "review"),
    ]);
    render(<MemoryRouter><DocumentsPage mode="review" /></MemoryRouter>);
    expect(await screen.findByText("parking.txt")).toBeInTheDocument();
    expect(screen.getByText("memo.txt")).toBeInTheDocument();
    expect(screen.queryByText("invoice.txt")).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Search by file name"), { target: { value: "memo" } });
    expect(screen.queryByText("parking.txt")).not.toBeInTheDocument();
    expect(screen.getByText("memo.txt")).toBeInTheDocument();
  });
});
