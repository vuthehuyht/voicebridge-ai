import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { ProductPageShell } from "./product-page-shell";

describe("ProductPageShell", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });
  it("renders the badge, title, subtitle, children, and nav/CTA links", () => {
    render(
      <ProductPageShell
        badge="Phiên dịch trực tiếp"
        title="Hội thoại 1-on-1 & hội thảo quốc tế"
        subtitle="Dịch song song 10 ngôn ngữ với độ trễ dưới 500ms."
      >
        <div data-testid="product-body">Body content</div>
      </ProductPageShell>
    );

    expect(screen.getByText("Phiên dịch trực tiếp")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", {
        name: "Hội thoại 1-on-1 & hội thảo quốc tế",
      })
    ).toBeInTheDocument();
    expect(
      screen.getByText("Dịch song song 10 ngôn ngữ với độ trễ dưới 500ms.")
    ).toBeInTheDocument();
    expect(screen.getByTestId("product-body")).toBeInTheDocument();

    expect(screen.getByRole("link", { name: /Dashboard/i })).toHaveAttribute(
      "href",
      "/dashboard"
    );
    expect(
      screen.getByRole("link", { name: /Dùng thử miễn phí/i })
    ).toHaveAttribute("href", "/register");
    expect(screen.getByRole("link", { name: "VoiceBridge AI" })).toHaveAttribute(
      "href",
      "/"
    );
  });

  it("renders English CTA and language switcher when locale is set to en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <ProductPageShell
          badge="Live translation"
          title="1-on-1 & global events"
          subtitle="Parallel translation."
        >
          <div>Body</div>
        </ProductPageShell>
      </I18nProvider>
    );

    expect(screen.getByText("Start now with 200 free Credits")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /Start free trial/i })
    ).toHaveAttribute("href", "/register");
  });
});
