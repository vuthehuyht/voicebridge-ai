import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import PrivacyPage from "./page";

describe("PrivacyPage", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    resetLocaleStoreForTests();
  });

  it("renders the title and a mailto link using the configured support email", () => {
    vi.stubEnv("NEXT_PUBLIC_SUPPORT_EMAIL", "support@dev.voicesbridgeai.shop");
    render(<PrivacyPage />);
    expect(
      screen.getByRole("heading", { name: "Chính sách bảo mật" })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /support@dev\.voicesbridgeai\.shop/i })
    ).toHaveAttribute("href", "mailto:support@dev.voicesbridgeai.shop");
  });

  it("uses the configured support email in the GDPR deletion-request prose, not just the contact card", () => {
    vi.stubEnv("NEXT_PUBLIC_SUPPORT_EMAIL", "support@dev.voicesbridgeai.shop");
    const { container } = render(<PrivacyPage />);
    expect(container.textContent).toContain(
      "liên hệ support@dev.voicesbridgeai.shop"
    );
  });

  it("renders English privacy heading when locale is set to en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <PrivacyPage />
      </I18nProvider>
    );
    expect(
      screen.getByRole("heading", { name: "Privacy Policy" })
    ).toBeInTheDocument();
  });
});
