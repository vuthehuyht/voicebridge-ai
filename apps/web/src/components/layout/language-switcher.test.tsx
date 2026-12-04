import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { LOCALE_STORAGE_KEY } from "@/lib/i18n/types";
import { resetLocaleStoreForTests } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { LanguageSwitcher } from "./language-switcher";

describe("LanguageSwitcher", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("defaults to VI active and switches to EN cleanly", () => {
    render(
      <I18nProvider>
        <LanguageSwitcher />
      </I18nProvider>
    );

    const viBtn = screen.getByRole("button", { name: "Tiếng Việt" });
    const enBtn = screen.getByRole("button", { name: "English" });

    expect(viBtn).toHaveAttribute("aria-pressed", "true");
    expect(enBtn).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(enBtn);

    expect(viBtn).toHaveAttribute("aria-pressed", "false");
    expect(enBtn).toHaveAttribute("aria-pressed", "true");
    expect(window.localStorage.getItem(LOCALE_STORAGE_KEY)).toBe("en");
    expect(document.documentElement.lang).toBe("en");
  });
});
