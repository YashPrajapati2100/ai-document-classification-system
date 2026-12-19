import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { StatusBadge } from "./StatusBadge";

describe("StatusBadge", () => {
  it("names an automatic classification in plain language", () => {
    render(<StatusBadge status="auto" />);
    expect(screen.getByText("Classified automatically")).toBeInTheDocument();
  });

  it("shows unrecognized statuses as they are", () => {
    render(<StatusBadge status="archived" />);
    expect(screen.getByText("archived")).toBeInTheDocument();
  });
});
