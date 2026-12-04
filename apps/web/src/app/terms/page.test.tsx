import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import TermsPage from "./page";

describe("TermsPage", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    resetLocaleStoreForTests();
  });

  it("renders the title and a mailto link using the configured support email", () => {
    vi.stubEnv("NEXT_PUBLIC_SUPPORT_EMAIL", "support@dev.voicesbridgeai.shop");
    render(<TermsPage />);
    expect(
      screen.getByRole("heading", { name: "Điều khoản sử dụng" })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /support@dev\.voicesbridgeai\.shop/i })
    ).toHaveAttribute("href", "mailto:support@dev.voicesbridgeai.shop");
  });

  it("uses the configured support email in the refund clause prose, not just the contact card", () => {
    vi.stubEnv("NEXT_PUBLIC_SUPPORT_EMAIL", "support@dev.voicesbridgeai.shop");
    const { container } = render(<TermsPage />);
    expect(container.textContent).toContain(
      "qua email support@dev.voicesbridgeai.shop kèm mã giao dịch"
    );
  });

  it("renders English terms heading when locale is set to en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <TermsPage />
      </I18nProvider>
    );
    expect(
      screen.getByRole("heading", { name: "Terms of Service" })
    ).toBeInTheDocument();
  });
});
