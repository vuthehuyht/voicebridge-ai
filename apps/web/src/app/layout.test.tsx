import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import RootLayout from "./layout";

describe("RootLayout", () => {
  it("renders the html/body shell, its children, and the shared site footer", () => {
    render(
      <RootLayout>
        <div data-testid="page-content">Page content</div>
      </RootLayout>
    );

    expect(screen.getByTestId("page-content")).toBeInTheDocument();
    expect(document.documentElement).toHaveAttribute("lang", "vi");
    expect(document.body.className).toContain("min-h-screen");
    expect(
      screen.getByText("© 2026 VoiceBridge AI. All rights reserved.")
    ).toBeInTheDocument();
  });
});
