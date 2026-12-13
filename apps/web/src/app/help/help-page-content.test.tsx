import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { HelpPageContent } from "./help-page-content";

describe("HelpPageContent", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("renders Vietnamese support heading and FAQ sections by default", () => {
    render(<HelpPageContent />);
    expect(
      screen.getByRole("heading", { name: "Trung tâm trợ giúp" })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "support@voicebridgeai.com" })
    ).toHaveAttribute("href", "mailto:support@voicebridgeai.com");
  });

  it("renders English heading when locale is en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <HelpPageContent />
      </I18nProvider>
    );
    expect(
      screen.getByRole("heading", { name: "Help Center" })
    ).toBeInTheDocument();
  });
});
