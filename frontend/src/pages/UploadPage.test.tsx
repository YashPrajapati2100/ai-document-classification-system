import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import * as endpoints from "../api/endpoints";
import UploadPage from "./UploadPage";

vi.mock("../api/endpoints", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/endpoints")>();
  return { ...actual, docs: { ...actual.docs, upload: vi.fn(), get: vi.fn() } };
});

describe("UploadPage", () => {
  it("uploads a selected file and shows its classification", async () => {
    vi.mocked(endpoints.docs.upload).mockResolvedValue({
      id: 7, filename: "invoice.txt", status: "auto", label: "Invoice", confidence: 0.97, method: "L0",
      evidence: "", reason: "", final_label: "", excerpt: "", model_version: null,
    });
    render(<MemoryRouter><UploadPage /></MemoryRouter>);
    const file = new File(["Invoice 1 amount due 5"], "invoice.txt", { type: "text/plain" });
    fireEvent.change(screen.getByLabelText("Choose files"), { target: { files: [file] } });
    expect(await screen.findByText("Classified automatically")).toBeInTheDocument();
    expect(endpoints.docs.upload).toHaveBeenCalledWith(file, expect.any(Function));
  });
});
