import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import HomePage from "./page";

describe("HomePage (/)", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });
  it("renders the hero headline and the top-nav auth/CTA links", () => {
    render(<HomePage />);

    expect(
      screen.getByRole("heading", {
        level: 1,
        name: /Dịch giọng nói thời gian thực cho mọi/,
      })
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Đăng nhập" })).toHaveAttribute(
      "href",
      "/login"
    );
    expect(
      screen.getByRole("link", { name: /Dùng thử miễn phí/ })
    ).toHaveAttribute("href", "/register");
  });

  it("renders a link into every capability section (pricing, realtime, transcripts)", () => {
    render(<HomePage />);

    expect(
      screen.getByRole("link", { name: /Hội thoại 1-on-1/ })
    ).toHaveAttribute("href", "/products/realtime-translation");
    expect(
      screen.getByRole("link", { name: /4 gói cố định/ })
    ).toHaveAttribute("href", "/pricing");
    expect(
      screen.getByRole("link", { name: /Xuất phụ đề đa định dạng/ })
    ).toHaveAttribute("href", "/products/transcripts-ai-summary");
    // The custom vocabulary feature was removed, so the home page no longer links to it.
    expect(
      document.querySelector('a[href="/products/custom-vocabularies"]')
    ).toBeNull();
  });

  it("renders English hero and nav links when locale is set to en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <HomePage />
      </I18nProvider>
    );

    expect(
      screen.getByRole("heading", {
        level: 1,
        name: /Real-time speech translation for every/i,
      })
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute(
      "href",
      "/login"
    );
  });
});
