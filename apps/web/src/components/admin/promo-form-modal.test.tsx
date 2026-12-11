import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AdminPromoItem } from "@/lib/admin-api";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { PromoFormModal } from "./promo-form-modal";

const mockPromo: AdminPromoItem = {
  id: "promo-1",
  code: "VIP_2026",
  creditAmount: 100,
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
});
