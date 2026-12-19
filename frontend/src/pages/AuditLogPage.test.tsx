import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import * as endpoints from "../api/endpoints";
import AuditLogPage from "./AuditLogPage";

vi.mock("../api/endpoints", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/endpoints")>();
  return { ...actual, audit: { list: vi.fn() } };
});

describe("AuditLogPage", () => {
  it("shows the audit trail and filters the entries that are loaded", async () => {
    vi.mocked(endpoints.audit.list).mockResolvedValue([
      { id: 2, action: "upload", detail: "document 5", user_email: "a@x.test", created_at: "2026-11-16T09:00:00+00:00" },
      { id: 1, action: "register", detail: "Acme", user_email: "a@x.test", created_at: "2026-11-16T08:00:00+00:00" },
    ]);
    render(<AuditLogPage />);
    expect(await screen.findByText("document 5")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Filter loaded entries"), { target: { value: "register" } });
    expect(screen.queryByText("document 5")).not.toBeInTheDocument();
    expect(screen.getByText("Acme")).toBeInTheDocument();
  });
});
