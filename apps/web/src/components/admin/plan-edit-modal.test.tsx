import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AdminPlanItem } from "@/lib/admin-api";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { PlanEditModal } from "./plan-edit-modal";

const mockPlan: AdminPlanItem = {
  id: "p1",
  code: "PRO",
  name: "Pro",
  priceUsd: 19,
  monthlyCredits: 1800,
  topupBonusPct: 5,
  entitlements: { maxListeners: 100 },
  stripePriceId: null,
  isActive: true,
  sortOrder: 2,
  updatedAt: "2026-12-10T00:00:00Z",
};

describe("PlanEditModal", () => {
  beforeEach(() => {
    setCurrentLocale("en");
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("validates invalid JSON entitlements and submits updated plan payload", () => {
    const onConfirm = vi.fn();
    render(
      <I18nProvider>
        <PlanEditModal plan={mockPlan} onClose={vi.fn()} onConfirm={onConfirm} />
      </I18nProvider>
    );

    fireEvent.change(screen.getByLabelText("Fixed Price (USD)"), {
      target: { value: "" },
    });
    fireEvent.change(screen.getByLabelText("Audit reason (required)"), {
      target: { value: "Missing price check" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save Plan" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/valid price, credits, and bonus/i);
    expect(onConfirm).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("Fixed Price (USD)"), {
      target: { value: "19" },
    });
    fireEvent.change(screen.getByLabelText("Entitlements (JSON)"), {
      target: { value: "{bad json" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save Plan" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/valid JSON object/i);

    fireEvent.change(screen.getByLabelText("Entitlements (JSON)"), {
      target: { value: '{"maxListeners": 150}' },
    });
    fireEvent.change(screen.getByLabelText("Audit reason (required)"), {
      target: { value: "Increase listener cap" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save Plan" }));

    expect(onConfirm).toHaveBeenCalledWith("PRO", {
      name: "Pro",
      priceUsd: 19,
      monthlyCredits: 1800,
      topupBonusPct: 5,
      stripePriceId: null,
      isActive: true,
      entitlements: { maxListeners: 150 },
      reason: "Increase listener cap",
    });
  });
});
