import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { PromoStripeFields } from "./promo-stripe-fields";

function renderFields(overrides: Partial<React.ComponentProps<typeof PromoStripeFields>> = {}) {
  const handlers = {
    onDiscountTypeChange: vi.fn(),
    onDiscountValueChange: vi.fn(),
    onAppliesToChange: vi.fn(),
    onMinAmountUsdChange: vi.fn(),
    onDurationChange: vi.fn(),
    onDurationInMonthsChange: vi.fn(),
  };
  render(
    <I18nProvider>
      <PromoStripeFields
        discountType="PERCENT"
        discountValue=""
        appliesTo="BOTH"
        minAmountUsd=""
        duration="once"
        durationInMonths=""
        disabled={false}
        {...handlers}
        {...overrides}
      />
    </I18nProvider>
  );
  return handlers;
}

describe("PromoStripeFields", () => {
  beforeEach(() => {
    setCurrentLocale("en");
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("reports edits to the discount and minimum amount fields", () => {
    const handlers = renderFields();

    fireEvent.change(screen.getByLabelText("Discount Type"), { target: { value: "AMOUNT_USD" } });
    fireEvent.change(screen.getByLabelText("Discount Value"), { target: { value: "5" } });
    fireEvent.change(screen.getByLabelText("Minimum Order USD (optional)"), {
      target: { value: "20" },
    });

    expect(handlers.onDiscountTypeChange).toHaveBeenCalledWith("AMOUNT_USD");
    expect(handlers.onDiscountValueChange).toHaveBeenCalledWith("5");
    expect(handlers.onMinAmountUsdChange).toHaveBeenCalledWith("20");
  });

  it("hides the duration controls unless the code applies to subscriptions only", () => {
    renderFields();
    expect(screen.queryByLabelText("Subscription Discount Duration")).not.toBeInTheDocument();
  });

  it("resets duration to once when switching away from subscriptions", () => {
    const handlers = renderFields({ appliesTo: "SUBSCRIPTION" });

    fireEvent.change(screen.getByLabelText("Applies To"), { target: { value: "TOPUP" } });

    expect(handlers.onAppliesToChange).toHaveBeenCalledWith("TOPUP");
    expect(handlers.onDurationChange).toHaveBeenCalledWith("once");
  });

  it("asks for the month count only for repeating subscription discounts", () => {
    const handlers = renderFields({ appliesTo: "SUBSCRIPTION", duration: "repeating" });

    fireEvent.change(screen.getByLabelText("Duration Months (1-12)"), { target: { value: "6" } });

    expect(handlers.onDurationInMonthsChange).toHaveBeenCalledWith("6");
  });
});
