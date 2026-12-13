import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { PrivacyPageContent } from "./privacy-page-content";

describe("PrivacyPageContent", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    resetLocaleStoreForTests();
  });

  it("renders Vietnamese heading and configured support email by default", () => {
    vi.stubEnv("NEXT_PUBLIC_SUPPORT_EMAIL", "support@dev.voicesbridgeai.shop");
    render(<PrivacyPageContent />);
    expect(
      screen.getByRole("heading", { name: "Chính sách bảo mật" })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /support@dev\.voicesbridgeai\.shop/i })
    ).toHaveAttribute("href", "mailto:support@dev.voicesbridgeai.shop");
  });

  it("renders English heading when locale is en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <PrivacyPageContent />
      </I18nProvider>
    );
    expect(
      screen.getByRole("heading", { name: "Privacy Policy" })
    ).toBeInTheDocument();
  });
});
