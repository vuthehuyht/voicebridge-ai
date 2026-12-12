import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { PaymentMethodSelector } from "./payment-method-selector";

describe("PaymentMethodSelector", () => {
  beforeEach(() => {
    setCurrentLocale("en");
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("toggles aria-pressed and notifies onChange for Stripe and VietQR", () => {
    const onChange = vi.fn();
    render(
      <I18nProvider>
        <PaymentMethodSelector value="STRIPE" onChange={onChange} />
      </I18nProvider>
    );

    const stripeBtn = screen.getByRole("button", { name: "International Card (Stripe)" });
    const vietqrBtn = screen.getByRole("button", { name: "VietQR Bank Transfer" });
    expect(stripeBtn).toHaveAttribute("aria-pressed", "true");
    expect(vietqrBtn).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(vietqrBtn);
    expect(onChange).toHaveBeenCalledWith("VIETQR");
  });
});
