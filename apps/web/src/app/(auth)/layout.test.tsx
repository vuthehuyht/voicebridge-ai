import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import AuthLayout from "./layout";

describe("AuthLayout", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("renders its children and the VI/EN language switcher", () => {
    render(
      <I18nProvider>
        <AuthLayout>
          <div data-testid="auth-child">Hello</div>
        </AuthLayout>
      </I18nProvider>
    );

    expect(screen.getByTestId("auth-child")).toBeInTheDocument();
    expect(screen.getByRole("group", { name: /chọn ngôn ngữ/i })).toBeInTheDocument();
  });
});
