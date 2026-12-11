import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AdminCreditPackItem } from "@/lib/admin-api";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { CreditPackEditModal } from "./credit-pack-edit-modal";

const mockPack: AdminCreditPackItem = {
  id: "pk1",
  code: "PACK_S",
  name: "Pack S",
  priceUsd: 10,
  baseCredits: 1000,
  stripePriceId: null,
  isActive: true,
  sortOrder: 1,
  updatedAt: "2026-12-10T00:00:00Z",
};

describe("CreditPackEditModal", () => {
  beforeEach(() => {
    setCurrentLocale("en");
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("validates positive price/credits and submits updated pack", () => {
    const onConfirm = vi.fn();
    render(
      <I18nProvider>
        <CreditPackEditModal pack={mockPack} onClose={vi.fn()} onConfirm={onConfirm} />
      </I18nProvider>
    );

    fireEvent.change(screen.getByLabelText("Price (USD)"), { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "Save Pack" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/greater than 0/i);

    fireEvent.change(screen.getByLabelText("Price (USD)"), { target: { value: "12" } });
    fireEvent.change(screen.getByLabelText("Base Credits"), { target: { value: "1200" } });
    fireEvent.change(screen.getByLabelText("Audit reason (required)"), {
      target: { value: "Update Pack S" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save Pack" }));

    expect(onConfirm).toHaveBeenCalledWith("PACK_S", {
      name: "Pack S",
      priceUsd: 12,
      baseCredits: 1200,
      stripePriceId: null,
      isActive: true,
      reason: "Update Pack S",
    });
  });
});
