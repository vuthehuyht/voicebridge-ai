import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AdminPromoItem } from "@/lib/admin-api";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { PromoFormModal } from "./promo-form-modal";

const mockPromo: AdminPromoItem = {
  id: "promo-1",
  code: "VIP_2026",
  promoType: "CREDIT_GRANT",
  creditAmount: 100,
  discountType: null,
  discountValue: null,
  appliesTo: null,
  minAmountUsd: null,
  duration: null,
  durationInMonths: null,
  stripeCouponId: null,
  stripePromotionCodeId: null,
  maxRedemptions: 50,
  redemptionsCount: 10,
  expiresAt: "2026-12-31T23:59:00Z",
  isActive: true,
  createdAt: "2026-12-01T00:00:00Z",
  stats: {
    totalCreditsGranted: 1000,
    consumedCredits: 400,
    activeRemainingCredits: 600,
    expiredCredits: 0,
    utilizationRatePct: 40,
  },
};

describe("PromoFormModal", () => {
  beforeEach(() => {
    setCurrentLocale("en");
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("validates code and submits create payload in uppercase", () => {
    const onCreate = vi.fn();
    render(
      <I18nProvider>
        <PromoFormModal
          isOpen={true}
          promo={null}
          onClose={vi.fn()}
          onCreate={onCreate}
          onUpdate={vi.fn()}
        />
      </I18nProvider>
    );

    fireEvent.change(screen.getByLabelText("Promo Code (3-32 chars A-Z, 0-9, -, _)"), {
      target: { value: "bad code!" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create Promo" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/3-32 characters/i);
    expect(onCreate).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("Promo Code (3-32 chars A-Z, 0-9, -, _)"), {
      target: { value: "winter_2026" },
    });
    fireEvent.change(screen.getByLabelText("Credits per Redemption"), {
      target: { value: "75" },
    });
    fireEvent.change(screen.getByLabelText("Audit reason (required)"), {
      target: { value: "Winter promo launch" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create Promo" }));

    expect(onCreate).toHaveBeenCalledWith({
      code: "WINTER_2026",
      creditAmount: 75,
      maxRedemptions: 100,
      expiresAt: null,
      isActive: true,
      reason: "Winter promo launch",
    });
  });

  it("blocks reducing maxRedemptions below redemptionsCount in edit mode", () => {
    const onUpdate = vi.fn();
    render(
      <I18nProvider>
        <PromoFormModal
          isOpen={true}
          promo={mockPromo}
          onClose={vi.fn()}
          onCreate={vi.fn()}
          onUpdate={onUpdate}
        />
      </I18nProvider>
    );

    fireEvent.change(screen.getByLabelText("Max Redemptions"), {
      target: { value: "5" },
    });
    fireEvent.change(screen.getByLabelText("Audit reason (required)"), {
      target: { value: "Lower cap" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/already redeemed count \(10\)/i);
    expect(onUpdate).not.toHaveBeenCalled();

    // Clearing expiry input directly sets clearExpiresAt: true
    fireEvent.change(screen.getByLabelText("Max Redemptions"), {
      target: { value: "50" },
    });
    fireEvent.change(screen.getByLabelText("Expires At (optional)"), {
      target: { value: "" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));
    expect(onUpdate).toHaveBeenCalledWith(
      "promo-1",
      expect.objectContaining({
        expiresAt: null,
        clearExpiresAt: true,
      })
    );
  });

  it("creates a STRIPE_DISCOUNT promo with its Stripe fields", () => {
    const onCreate = vi.fn();
    render(
      <I18nProvider>
        <PromoFormModal
          isOpen={true}
          promo={null}
          onClose={vi.fn()}
          onCreate={onCreate}
          onUpdate={vi.fn()}
        />
      </I18nProvider>
    );

    fireEvent.change(screen.getByLabelText("Promo Code Type"), {
      target: { value: "STRIPE_DISCOUNT" },
    });
    expect(screen.queryByLabelText("Credits per Redemption")).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Promo Code (3-32 chars A-Z, 0-9, -, _)"), {
      target: { value: "save20" },
    });
    fireEvent.change(screen.getByLabelText("Discount Value"), { target: { value: "20" } });
    fireEvent.change(screen.getByLabelText("Applies To"), { target: { value: "SUBSCRIPTION" } });
    fireEvent.change(screen.getByLabelText("Subscription Discount Duration"), {
      target: { value: "repeating" },
    });
    fireEvent.change(screen.getByLabelText("Duration Months (1-12)"), { target: { value: "3" } });
    fireEvent.change(screen.getByLabelText("Audit reason (required)"), {
      target: { value: "Stripe launch campaign" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create Promo" }));

    expect(onCreate).toHaveBeenCalledWith(
      expect.objectContaining({
        code: "SAVE20",
        promoType: "STRIPE_DISCOUNT",
        discountType: "PERCENT",
        discountValue: 20,
        appliesTo: "SUBSCRIPTION",
        duration: "repeating",
        durationInMonths: 3,
        reason: "Stripe launch campaign",
      })
    );
  });

  it("only sends the active flag when editing a STRIPE_DISCOUNT promo", () => {
    const onUpdate = vi.fn();
    render(
      <I18nProvider>
        <PromoFormModal
          isOpen={true}
          promo={{
            ...mockPromo,
            promoType: "STRIPE_DISCOUNT",
            creditAmount: 0,
            discountType: "PERCENT",
            discountValue: 20,
            appliesTo: "BOTH",
            duration: "once",
            stripeCouponId: "cpn_1",
            stripePromotionCodeId: "promo_1",
          }}
          onClose={vi.fn()}
          onCreate={vi.fn()}
          onUpdate={onUpdate}
        />
      </I18nProvider>
    );

    expect(screen.queryByLabelText("Discount Value")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.change(screen.getByLabelText("Audit reason (required)"), {
      target: { value: "Pause Stripe promo" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));

    expect(onUpdate).toHaveBeenCalledWith("promo-1", {
      isActive: false,
      reason: "Pause Stripe promo",
    });
  });

  it("re-translates a validation error when the admin switches language", () => {
    render(
      <I18nProvider>
        <PromoFormModal
          isOpen={true}
          promo={null}
          onClose={vi.fn()}
          onCreate={vi.fn()}
          onUpdate={vi.fn()}
        />
      </I18nProvider>
    );

    fireEvent.change(screen.getByLabelText("Promo Code (3-32 chars A-Z, 0-9, -, _)"), {
      target: { value: "bad code!" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create Promo" }));
    expect(
      screen.getByText("Promo code must be 3-32 characters (letters, digits, - or _).")
    ).toBeInTheDocument();

    act(() => setCurrentLocale("vi"));

    expect(
      screen.getByText(
        "Mã Promo phải dài 3-32 ký tự, chỉ gồm chữ, số, dấu gạch ngang hoặc gạch dưới."
      )
    ).toBeInTheDocument();
  });
});
