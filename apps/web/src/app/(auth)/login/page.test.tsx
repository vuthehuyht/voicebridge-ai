import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import LoginPage from "./page";

const mockSearchParams = new URLSearchParams();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => mockSearchParams,
}));

describe("LoginPage (/login)", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("renders the audio tech hero and the login form", () => {
    render(<LoginPage />);

    expect(
      screen.getByRole("heading", {
        name: "Xóa bỏ rào cản ngôn ngữ với tốc độ dưới 500ms",
      })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Chào mừng trở lại" })
    ).toBeInTheDocument();
  });

  it("renders English hero and login form when locale is en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <LoginPage />
      </I18nProvider>
    );

    expect(
      screen.getByRole("heading", {
        name: "Break language barriers under 500ms",
      })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Welcome back" })
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });
});
