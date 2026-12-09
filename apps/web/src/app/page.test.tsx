import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import HomePage, { metadata } from "./page";

describe("HomePage (/)", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("renders the scenario-first landing with every section anchor", () => {
    const { container } = render(<HomePage />);
    expect(
      screen.getByRole("heading", { level: 1, name: /Bạn nói tiếng của bạn/ })
    ).toBeInTheDocument();
    for (const id of ["use", "feat", "price", "faq"]) {
      expect(container.querySelector(`section#${id}`)).not.toBeNull();
    }
    // The custom vocabulary feature was removed, so the home page no longer links to it.
    expect(document.querySelector('a[href="/products/custom-vocabularies"]')).toBeNull();
  });

  it("embeds FAQPage structured data with the five FAQ entries", () => {
    const { container } = render(<HomePage />);
    const script = container.querySelector('script[type="application/ld+json"]');
    expect(script).not.toBeNull();
    const data = JSON.parse(script?.innerHTML ?? "{}");
    expect(data["@type"]).toBe("FAQPage");
    expect(data.mainEntity).toHaveLength(5);
  });

  it("uses plain-language metadata with share previews", () => {
    expect(String(metadata.description)).not.toMatch(/500ms|Speech-to-Speech/);
    expect(metadata.openGraph?.title).toBeTruthy();
    expect(metadata.twitter).toMatchObject({ card: "summary_large_image" });
  });

  it("pins the canonical and Open Graph URL to the site root", () => {
    expect(metadata.alternates?.canonical).toBe("/");
    expect(metadata.openGraph).toMatchObject({ url: "/" });
    expect(String(metadata.title)).toMatch(/VoiceBridge AI/);
  });

  it("renders English copy when locale is set to en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <HomePage />
      </I18nProvider>
    );
    expect(
      screen.getByRole("heading", { level: 1, name: /You speak your language/i })
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/login");
  });
});
