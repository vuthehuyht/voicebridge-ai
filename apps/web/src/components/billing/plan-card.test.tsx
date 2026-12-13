import React from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { DEFAULT_FREE_ENTITLEMENTS, type PlanItem } from "@/lib/plan-api";
import { PlanCard, getPlanCardRelation } from "./plan-card";

function makePlan(code: string, sortOrder: number, priceUsd = "19.00"): PlanItem {
  return {
    code,
    name: code.charAt(0) + code.slice(1).toLowerCase(),
    priceUsd,
    monthlyCredits: "1800.00",
    topupBonusPct: 5,
    entitlements: DEFAULT_FREE_ENTITLEMENTS,
    sortOrder,
  };
}

describe("getPlanCardRelation", () => {
  it.each([
    ["current plan", makePlan("PRO", 2), "PRO", 2, "current"],
    ["FREE plan while on a paid plan", makePlan("FREE", 1), "PRO", 2, "free"],
    ["current FREE plan wins over the free rule", makePlan("FREE", 1), "FREE", 1, "current"],
    ["lower paid plan", makePlan("PRO", 2), "BUSINESS", 3, "downgrade"],
    ["higher paid plan", makePlan("BUSINESS", 3), "PRO", 2, "upgrade"],
    ["any paid plan without a subscription", makePlan("PRO", 2), null, 0, "upgrade"],
  ] as const)("classifies %s", (_label, plan, currentCode, currentOrder, expected) => {
    expect(getPlanCardRelation(plan, currentCode, currentOrder)).toBe(expected);
  });
});

describe("PlanCard", () => {
  it("shows the downgrade CTA and starts checkout for that plan", () => {
    const onCheckout = vi.fn();
    const plan = makePlan("PRO", 2);
    render(
      <PlanCard
        plan={plan}
        relation="downgrade"
        isBusy={false}
        isCheckoutLocked={false}
        onCheckout={onCheckout}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "Hạ xuống Pro" }));

    expect(onCheckout).toHaveBeenCalledWith(plan);
  });

  it("disables the CTA for the current plan, the FREE plan and while another checkout runs", () => {
    const { rerender } = render(
      <PlanCard
        plan={makePlan("PRO", 2)}
        relation="current"
        isBusy={false}
        isCheckoutLocked={false}
        onCheckout={vi.fn()}
      />
    );
    expect(screen.getByRole("button", { name: "Gói hiện tại" })).toBeDisabled();
    expect(screen.getByText("Đang dùng")).toBeInTheDocument();

    rerender(
      <PlanCard
        plan={makePlan("FREE", 1, "0.00")}
        relation="free"
        isBusy={false}
        isCheckoutLocked={false}
        onCheckout={vi.fn()}
      />
    );
    expect(screen.getByRole("button", { name: "Mặc định" })).toBeDisabled();

    rerender(
      <PlanCard
        plan={makePlan("BUSINESS", 3)}
        relation="upgrade"
        isBusy={false}
        isCheckoutLocked
        onCheckout={vi.fn()}
      />
    );
    expect(screen.getByRole("button", { name: "Nâng lên Business" })).toBeDisabled();
  });

  it("shows a locked label instead of the CTA and disables the button", () => {
    const onCheckout = vi.fn();
    render(
      <PlanCard
        plan={makePlan("PRO", 2)}
        relation="downgrade"
        isBusy={false}
        isCheckoutLocked={false}
        onCheckout={onCheckout}
        lockedLabel="Đã lên lịch"
      />
    );

    const button = screen.getByRole("button", { name: "Đã lên lịch" });
    expect(button).toBeDisabled();
    fireEvent.click(button);
    expect(onCheckout).not.toHaveBeenCalled();
  });

  it("renders the applied promo price for this plan when one is passed", () => {
    render(
      <PlanCard
        plan={makePlan("PRO", 2)}
        relation="upgrade"
        isBusy={false}
        isCheckoutLocked={false}
        onCheckout={vi.fn()}
        promoItem={{
          itemCode: "PRO",
          originalAmountUsd: "19.00",
          discountAmountUsd: "3.80",
          finalAmountUsd: "15.20",
          eligible: true,
          reasonCode: null,
        }}
      />
    );

    expect(screen.getByText("$15.20")).toBeInTheDocument();
    expect(screen.getByText("Tiết kiệm $3.80")).toBeInTheDocument();
  });
});
