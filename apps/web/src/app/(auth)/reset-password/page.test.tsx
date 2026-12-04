import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import ResetPasswordPage from "./page";

let mockSearchParams = new URLSearchParams();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => mockSearchParams,
}));

describe("ResetPasswordPage (/reset-password)", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("renders the reset-password form when an email query param is present", () => {
    mockSearchParams = new URLSearchParams("email=host@example.com");

    render(<ResetPasswordPage />);

    expect(
      screen.getByRole("heading", { name: "Đặt lại mật khẩu mới" })
    ).toBeInTheDocument();
  });

  it("renders a missing-email fallback with a link back to /forgot-password", () => {
    mockSearchParams = new URLSearchParams();

    render(<ResetPasswordPage />);

    expect(screen.getByText("Thiếu thông tin email")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Quay lại Quên mật khẩu" })
    ).toHaveAttribute("href", "/forgot-password");
  });

  it("renders English hero and reset-password form when locale is en", () => {
    mockSearchParams = new URLSearchParams("email=host@example.com");
    setCurrentLocale("en");

    render(
      <I18nProvider>
        <ResetPasswordPage />
      </I18nProvider>
    );

    expect(screen.getByText("Check your inbox")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Set a new password" })
    ).toBeInTheDocument();
  });
});
