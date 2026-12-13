import { describe, expect, it } from "vitest";
import type { AdminPromoItem } from "@/lib/admin-api";
import { type PromoFormValues, validateAndBuildPromoPayload } from "./promo-form-validation";

const VALID_REASON = "Campaign launch for Q1 hosts";

function values(overrides: Partial<PromoFormValues> = {}): PromoFormValues {
  return {
    code: "save20",
    promoType: "CREDIT_GRANT",
    creditAmount: "100",
    discountType: "PERCENT",
    discountValue: "20",
    appliesTo: "BOTH",
    minAmountUsd: "",
    duration: "once",
    durationInMonths: "",
    maxRedemptions: "50",
    expiresAt: "",
    clearExpiresAt: false,
    isActive: true,
    reason: VALID_REASON,
    ...overrides,
  };
}

function promo(overrides: Partial<AdminPromoItem> = {}): AdminPromoItem {
  return {
    id: "promo-1",
    code: "SAVE20",
    promoType: "CREDIT_GRANT",
    creditAmount: "100.0000",
    redemptionsCount: 5,
    maxRedemptions: 50,
    expiresAt: null,
    isActive: true,
    ...overrides,
  } as AdminPromoItem;
}

describe("validateAndBuildPromoPayload", () => {
  it("reports an invalid code before a missing audit reason", () => {
    const result = validateAndBuildPromoPayload(values({ code: "x", reason: "" }), null);
    expect(result).toEqual({ ok: false, errorKey: "promos.formModal.invalidCode" });
  });

  it("reports invalid numbers before a missing audit reason", () => {
    const result = validateAndBuildPromoPayload(
      values({ creditAmount: "0", reason: "" }),
      null);
    expect(result).toEqual({ ok: false, errorKey: "promos.formModal.invalidNumbers" });
  });

  it("rejects lowering max redemptions below the used count", () => {
    const result = validateAndBuildPromoPayload(values({ maxRedemptions: "2" }), promo());
    expect(result).toEqual({
      ok: false,
      errorKey: "promos.formModal.minRedemptionsError",
      errorParams: { used: 5 },
    });
  });

  it("requires a valid audit reason", () => {
    const result = validateAndBuildPromoPayload(values({ reason: "  " }), null);
    expect(result).toEqual({ ok: false, errorKey: "confirmModal.reasonErrorLength" });
  });

  it("builds an uppercase CREDIT_GRANT create payload", () => {
    const result = validateAndBuildPromoPayload(values(), null);
    expect(result).toEqual({
      ok: true,
      mode: "create",
      payload: {
        code: "SAVE20",
        creditAmount: 100,
        maxRedemptions: 50,
        expiresAt: null,
        isActive: true,
        reason: VALID_REASON,
      },
    });
  });

  it("builds a STRIPE_DISCOUNT create payload without requiring credits", () => {
    const result = validateAndBuildPromoPayload(
      values({
        promoType: "STRIPE_DISCOUNT",
        creditAmount: "",
        appliesTo: "SUBSCRIPTION",
        duration: "repeating",
        durationInMonths: "3",
        minAmountUsd: "10",
      }),
      null);
    expect(result).toMatchObject({
      ok: true,
      mode: "create",
      payload: {
        code: "SAVE20",
        promoType: "STRIPE_DISCOUNT",
        discountType: "PERCENT",
        discountValue: 20,
        appliesTo: "SUBSCRIPTION",
        minAmountUsd: 10,
        duration: "repeating",
        durationInMonths: 3,
      },
    });
  });

  it("forces once duration for non-subscription STRIPE_DISCOUNT codes", () => {
    const result = validateAndBuildPromoPayload(
      values({ promoType: "STRIPE_DISCOUNT", appliesTo: "TOPUP", duration: "repeating" }),
      null);
    expect(result).toMatchObject({
      ok: true,
      payload: { duration: "once", durationInMonths: null },
    });
  });

  it.each([
    { discountType: "PERCENT" as const, discountValue: "101" },
    { discountType: "AMOUNT_USD" as const, discountValue: "0" },
  ])("rejects out-of-range discount $discountType=$discountValue", (overrides) => {
    const result = validateAndBuildPromoPayload(
      values({ promoType: "STRIPE_DISCOUNT", ...overrides }),
      null);
    expect(result).toEqual({ ok: false, errorKey: "promos.formModal.invalidStripeFields" });
  });

  it("rejects repeating subscription discounts outside 1-12 months", () => {
    const result = validateAndBuildPromoPayload(
      values({
        promoType: "STRIPE_DISCOUNT",
        appliesTo: "SUBSCRIPTION",
        duration: "repeating",
        durationInMonths: "13",
      }),
      null);
    expect(result).toEqual({ ok: false, errorKey: "promos.formModal.invalidStripeFields" });
  });

  it("only sends isActive and reason when editing a STRIPE_DISCOUNT code", () => {
    const result = validateAndBuildPromoPayload(
      values({ isActive: false, maxRedemptions: "1" }),
      promo({ promoType: "STRIPE_DISCOUNT" }));
    expect(result).toEqual({
      ok: true,
      mode: "update",
      promoId: "promo-1",
      payload: { isActive: false, reason: VALID_REASON },
    });
  });
});
