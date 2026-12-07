import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests } from "@/lib/i18n/locale-store";
import RootLayout, { metadata } from "./layout";

describe("RootLayout", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });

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

  it("provides I18nProvider so switching language updates document lang and footer copy", () => {
    render(
      <RootLayout>
        <div>Content</div>
      </RootLayout>
    );

    fireEvent.click(screen.getByRole("button", { name: "English" }));

    expect(document.documentElement).toHaveAttribute("lang", "en");
    expect(screen.getByText("Product")).toBeInTheDocument();
  });

  it("uses the bare brand as default title so other pages do not copy the landing title", () => {
    expect(metadata.title).toBe("VoiceBridge AI");
    expect(String(metadata.description)).not.toMatch(/500ms|Transcribe|Polly|AWS/);
  });
});
