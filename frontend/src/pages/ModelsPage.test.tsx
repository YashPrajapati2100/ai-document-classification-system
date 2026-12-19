import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import * as endpoints from "../api/endpoints";
import ModelsPage from "./ModelsPage";

vi.mock("../api/endpoints", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/endpoints")>();
  return { ...actual, models: { list: vi.fn(), get: vi.fn(), train: vi.fn(), activate: vi.fn() } };
});

const detail = (version: number): endpoints.ModelDetail => ({
  version,
  is_active: version === 2,
  created_at: "2026-11-01T10:00:00",
  accuracy: 0.9,
  macro_f1: 0.88,
  labels: ["Invoice", "Contract"],
  metrics: {
    n_train: 9,
    n_test: 3,
    labels: ["Invoice", "Contract"],
    accuracy: 0.9,
    macro_f1: 0.88,
    per_class: {
      Invoice: { precision: 1, recall: 0.5, "f1-score": 0.67, support: 2 },
      Contract: { precision: 0.8, recall: 1, "f1-score": 0.89, support: 1 },
    },
    confusion_matrix: [[1, 1], [0, 1]],
    auto_threshold: 0.9,
    auto_precision: 0.95,
    auto_coverage: 0.6,
    calibration: { method: "sigmoid", cv: 3, ece_raw: 0.2, ece_calibrated: 0.05 },
  },
});

describe("ModelsPage", () => {
  it("shows a version's metrics and makes an older version active", async () => {
    vi.mocked(endpoints.models.list).mockResolvedValue([
      { version: 2, is_active: true, created_at: "2026-11-01T10:00:00", accuracy: 0.9, macro_f1: 0.88, labels: ["Invoice", "Contract"] },
      { version: 1, is_active: false, created_at: "2026-10-30T10:00:00", accuracy: 0.8, macro_f1: 0.79, labels: ["Invoice", "Contract"] },
    ]);
    vi.mocked(endpoints.models.get).mockImplementation(async (v: number) => detail(v));
    vi.mocked(endpoints.models.activate).mockResolvedValue({
      version: 1, is_active: true, created_at: "2026-10-30T10:00:00", accuracy: 0.8, macro_f1: 0.79, labels: [],
    });
    render(<MemoryRouter><ModelsPage /></MemoryRouter>);
    expect(await screen.findByText(/Calibration error fell from 20% to 5%/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Version 1/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Make version 1 active" }));
    await waitFor(() => expect(endpoints.models.activate).toHaveBeenCalledWith(1));
  });
});
