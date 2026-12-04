import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import ForgotPasswordPage from "./page";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
}));

describe("ForgotPasswordPage (/forgot-password)", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("renders the security brand hero and the forgot-password form", () => {
    render(<ForgotPasswordPage />);

    expect(
      screen.getByText("Bảo mật tài khoản Host")
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Quên mật khẩu?" })
    ).toBeInTheDocument();
    expect(screen.getByText("support@voicebridgeai.com")).toBeInTheDocument();
  });

  it("renders English hero and forgot-password form when locale is en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <ForgotPasswordPage />
      </I18nProvider>
    );

    expect(screen.getByText("Host Account Security")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Forgot password?" })
    ).toBeInTheDocument();
  });
});
