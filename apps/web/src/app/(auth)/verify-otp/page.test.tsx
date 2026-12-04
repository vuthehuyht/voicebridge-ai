import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import VerifyOtpPage from "./page";

const mockSearchParams = new URLSearchParams("email=host@example.com");

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => mockSearchParams,
}));

describe("VerifyOtpPage (/verify-otp)", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("renders the audio tech hero (register variant) and the verify-otp form", () => {
    render(<VerifyOtpPage />);

    expect(
      screen.getByRole("heading", {
        name: "Bắt đầu tổ chức phiên dịch trong 30 giây",
      })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Xác thực email của bạn" })
    ).toBeInTheDocument();
  });

  it("renders English hero and verify-otp form when locale is en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <VerifyOtpPage />
      </I18nProvider>
    );

    expect(
      screen.getByRole("heading", {
        name: "Launch live translation in 30 seconds",
      })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Verify your email" })
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Confirm OTP" })).toBeInTheDocument();
  });
});
