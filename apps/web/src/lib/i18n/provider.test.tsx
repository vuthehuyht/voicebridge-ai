import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { resetLocaleStoreForTests } from "./locale-store";
import { I18nProvider, useDomainTranslator, useI18n } from "./provider";
import { LOCALE_STORAGE_KEY, type LocaleMessages } from "./types";

const sampleMessages: LocaleMessages<"hello"> = {
  vi: { hello: "Xin chào" },
  en: { hello: "Hello" },
};

function Probe() {
  const { locale, setLocale } = useI18n();
  const t = useDomainTranslator(sampleMessages);
  return (
    <div>
      <span data-testid="locale">{locale}</span>
      <span data-testid="greeting">{t("hello")}</span>
      <button type="button" onClick={() => setLocale("en")}>
        to-en
      </button>
      <button type="button" onClick={() => setLocale("vi")}>
        to-vi
      </button>
    </div>
  );
}

describe("I18nProvider", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("defaults to 'vi' and updates children when setLocale is called", () => {
    render(
      <I18nProvider>
        <Probe />
      </I18nProvider>
    );

    expect(screen.getByTestId("locale")).toHaveTextContent("vi");
    expect(screen.getByTestId("greeting")).toHaveTextContent("Xin chào");

    fireEvent.click(screen.getByRole("button", { name: "to-en" }));
    expect(screen.getByTestId("locale")).toHaveTextContent("en");
    expect(screen.getByTestId("greeting")).toHaveTextContent("Hello");

    fireEvent.click(screen.getByRole("button", { name: "to-vi" }));
    expect(screen.getByTestId("locale")).toHaveTextContent("vi");
  });

  it("hydrates stored 'en' locale from localStorage on mount", async () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "en");
    render(
      <I18nProvider>
        <Probe />
      </I18nProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId("locale")).toHaveTextContent("en");
    });
    expect(screen.getByTestId("greeting")).toHaveTextContent("Hello");
  });
});
