import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import HelpPage from "./page";

describe("HelpPage", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("renders the page heading and a contact mailto link using the configured support email", () => {
    render(<HelpPage />);
    expect(
      screen.getByRole("heading", { name: "Trung tâm trợ giúp" })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "support@voicebridgeai.com" })
    ).toHaveAttribute("href", "mailto:support@voicebridgeai.com");
  });

  it("renders English heading and FAQ categories when locale is set to en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <HelpPage />
      </I18nProvider>
    );
    expect(
      screen.getByRole("heading", { name: "Help Center" })
    ).toBeInTheDocument();
    expect(screen.getByText("Account & sign-in")).toBeInTheDocument();
  });
});
