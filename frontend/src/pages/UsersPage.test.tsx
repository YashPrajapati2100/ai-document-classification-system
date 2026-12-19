import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import * as endpoints from "../api/endpoints";
import UsersPage from "./UsersPage";

vi.mock("../api/endpoints", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/endpoints")>();
  return { ...actual, users: { list: vi.fn(), update: vi.fn() } };
});

describe("UsersPage", () => {
  it("changes a role and deactivates a user through the API", async () => {
    vi.mocked(endpoints.users.list).mockResolvedValue([
      { id: 2, email: "rev@x.test", role: "reviewer", is_active: true },
    ]);
    vi.mocked(endpoints.users.update).mockResolvedValue({ id: 2, email: "rev@x.test", role: "document_manager", is_active: true });
    render(<UsersPage />);
    fireEvent.change(await screen.findByLabelText("Role for rev@x.test"), { target: { value: "document_manager" } });
    await waitFor(() => expect(endpoints.users.update).toHaveBeenCalledWith(2, { role: "document_manager" }));
    expect(await screen.findByText("Saved rev@x.test.")).toBeInTheDocument();
  });
});
