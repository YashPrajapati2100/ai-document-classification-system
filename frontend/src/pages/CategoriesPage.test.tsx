import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import * as endpoints from "../api/endpoints";
import CategoriesPage from "./CategoriesPage";

vi.mock("../api/endpoints", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/endpoints")>();
  return { ...actual, categories: { list: vi.fn(), create: vi.fn(), update: vi.fn(), remove: vi.fn() } };
});

const invoice: endpoints.Category = {
  name: "Invoice", description: "Bills", keywords: ["invoice", "amount due"],
  auto_threshold: 0.9, unknown_below: 0.5, always_review: false,
};

describe("CategoriesPage", () => {
  it("creates a category with the entered keywords and thresholds", async () => {
    vi.mocked(endpoints.categories.list).mockResolvedValue([invoice]);
    vi.mocked(endpoints.categories.create).mockResolvedValue({ name: "Receipt" });
    render(<MemoryRouter><CategoriesPage /></MemoryRouter>);
    await screen.findByText("Invoice");
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Receipt" } });
    fireEvent.change(screen.getByLabelText("Keywords (comma separated)"), { target: { value: "receipt, till" } });
    fireEvent.click(screen.getByRole("button", { name: "Create category" }));
    await waitFor(() =>
      expect(endpoints.categories.create).toHaveBeenCalledWith({
        name: "Receipt", description: "", keywords: ["receipt", "till"],
        auto_threshold: 0.9, unknown_below: 0.5, always_review: false,
      }),
    );
  });

  it("asks for confirmation before deleting a category", async () => {
    vi.mocked(endpoints.categories.list).mockResolvedValue([invoice]);
    vi.mocked(endpoints.categories.remove).mockResolvedValue({ deleted: "Invoice" });
    render(<MemoryRouter><CategoriesPage /></MemoryRouter>);
    fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
    expect(endpoints.categories.remove).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Delete Invoice" }));
    await waitFor(() => expect(endpoints.categories.remove).toHaveBeenCalledWith("Invoice"));
  });
});
