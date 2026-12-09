import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { LiveBadge } from "./live-badge";

describe("LiveBadge", () => {
  it("renders its label", () => {
    render(<LiveBadge label="LIVE · 42:18" />);
    expect(screen.getByText("LIVE · 42:18")).toBeInTheDocument();
  });
});
