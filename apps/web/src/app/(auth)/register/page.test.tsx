import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import RegisterPage from "./page";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
}));

describe("RegisterPage (/register)", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("renders the audio tech hero (register variant) and the register form", () => {
    render(<RegisterPage />);

    expect(
      screen.getByRole("heading", {
        name: "Bắt đầu tổ chức phiên dịch trong 30 giây",
      })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Tạo tài khoản mới" })
    ).toBeInTheDocument();
  });

  it("renders English hero and register form when locale is en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <RegisterPage />
      </I18nProvider>
    );

    expect(
      screen.getByRole("heading", {
        name: "Launch live translation in 30 seconds",
      })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Create a new account" })
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create account" })).toBeInTheDocument();
  });
});
