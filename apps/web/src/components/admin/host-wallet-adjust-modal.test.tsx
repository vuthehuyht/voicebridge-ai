import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { HostWalletAdjustModal } from "./host-wallet-adjust-modal";

describe("HostWalletAdjustModal", () => {
  beforeEach(() => {
    setCurrentLocale("en");
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("validates non-zero delta, expiresDays, Escape key, and serverError", () => {
    const onConfirm = vi.fn();
    const onClose = vi.fn();
    render(
      <I18nProvider>
        <HostWalletAdjustModal
          isOpen
          serverError="Insufficient bucket balance"
          onClose={onClose}
          onConfirm={onConfirm}
        />
      </I18nProvider>
    );

    expect(screen.getByRole("alert")).toHaveTextContent("Insufficient bucket balance");

    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);

    fireEvent.change(screen.getByLabelText("Credits delta (+ credit / - debit)"), {
      target: { value: "0.001" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Apply Adjustment" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Please enter a non-zero credit delta.");

    fireEvent.change(screen.getByLabelText("Bucket"), { target: { value: "PROMO" } });
    fireEvent.change(screen.getByLabelText("Credits delta (+ credit / - debit)"), {
      target: { value: "150" },
    });
    fireEvent.change(screen.getByLabelText("Expiry (days, optional for PROMO/PLAN)"), {
      target: { value: "14" },
    });
    fireEvent.change(screen.getByLabelText("Audit reason (3–1000 characters)"), {
      target: { value: "SLA goodwill credit" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Apply Adjustment" }));

    expect(onConfirm).toHaveBeenCalledWith({
      bucket: "PROMO",
      creditsDelta: 150,
      expiresDays: 14,
      reason: "SLA goodwill credit",
    });
  });
});
