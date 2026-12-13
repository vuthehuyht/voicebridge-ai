"use client";

import React from "react";
import { Check, Loader2 } from "lucide-react";
import { billingMessages, type BillingMessageKey } from "@/lib/i18n/messages/billing";
import { useDomainTranslator, useI18n } from "@/lib/i18n/provider";
import { PLAN_CODE, type PlanItem } from "@/lib/plan-api";
import { summarizePlanFeatures } from "@/lib/plan-display";
import { cn, formatCredits, parseDecimalNumber } from "@/lib/utils";
import type { StripePromoPreviewItem } from "@/lib/wallet-api";
import { PromoPriceTag } from "./promo-price-tag";

/** How a plan card relates to the Host's current plan; drives the CTA label and style. */
export type PlanCardRelation = "current" | "free" | "downgrade" | "upgrade";

interface PlanCardProps {
  plan: PlanItem;
  relation: PlanCardRelation;
  isBusy: boolean;
  isCheckoutLocked: boolean;
  onCheckout: (plan: PlanItem) => void;
  /** Replaces the relation's CTA label and disables the button (e.g. an already scheduled plan). */
  lockedLabel?: string;
  /** Applied Stripe promo priced for this plan; only passed when the CTA opens a checkout. */
  promoItem?: StripePromoPreviewItem;
}

const CTA_CLASS: Record<PlanCardRelation, string> = {
  current: "cursor-default bg-indigo-50 text-indigo-700",
  free: "cursor-not-allowed border border-border bg-muted text-muted-foreground",
  downgrade: "border border-indigo-200 bg-background text-indigo-700 hover:bg-indigo-50",
  upgrade: "bg-indigo-600 text-white hover:bg-indigo-700",
};

function ctaLabel(
  relation: PlanCardRelation,
  planName: string,
  t: (key: BillingMessageKey, params?: Record<string, string | number>) => string
): string {
  switch (relation) {
    case "current":
      return t("planCard.ctaCurrent");
    case "free":
      return t("planCard.ctaFree");
    case "downgrade":
      return t("planCard.ctaDowngrade", { planName });
    case "upgrade":
      return t("planCard.ctaUpgrade", { planName });
  }
}

/**
 * Classifies a plan card. Only paid plans ranked below a paid current plan count as a
 * downgrade; the FREE plan is never purchasable from this page.
 */
export function getPlanCardRelation(
  plan: PlanItem,
  currentPlanCode: string | null,
  currentPlanSortOrder: number
): PlanCardRelation {
  if (plan.code === currentPlanCode) {
    return "current";
  }
  if (plan.code === PLAN_CODE.FREE) {
    return "free";
  }
  if (currentPlanCode !== null && currentPlanSortOrder > 0 && plan.sortOrder < currentPlanSortOrder) {
    return "downgrade";
  }
  return "upgrade";
}

export function PlanCard({
  plan,
  relation,
  isBusy,
  isCheckoutLocked,
  onCheckout,
  lockedLabel,
  promoItem,
}: PlanCardProps) {
  const { locale } = useI18n();
  const t = useDomainTranslator(billingMessages);
  const isCurrent = relation === "current";
  const priceNum = parseDecimalNumber(plan.priceUsd);
  const monthlyCreditsNum = parseDecimalNumber(plan.monthlyCredits);

  return (
    <section
      className={cn(
        "flex flex-col justify-between rounded-2xl border bg-card p-5 shadow-sm",
        isCurrent ? "border-indigo-600 ring-1 ring-indigo-600/20" : "border-border"
      )}
    >
      <div>
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-sm font-bold text-foreground">{plan.name}</h2>
          {isCurrent && (
            <span className="rounded-full bg-indigo-600 px-2 py-0.5 text-[10px] font-bold text-white">
              {t("planCard.currentBadge")}
            </span>
          )}
        </div>

        <p className="mt-2 text-2xl font-bold text-foreground">
          ${priceNum}
          {priceNum > 0 && (
            <span className="text-xs font-medium text-muted-foreground">
              {t("planCard.perMonth")}
            </span>
          )}
        </p>
        <PromoPriceTag item={promoItem} />
        <p className="mt-1 text-xs font-semibold text-indigo-600">
          {monthlyCreditsNum > 0
            ? `${formatCredits(monthlyCreditsNum)} ${t("planCard.monthlyCreditsSuffix")}`
            : t("planCard.freeTrialCredits")}
        </p>
        <p className="text-[11px] text-muted-foreground">
          {t("planCard.topupBonus", { bonusPct: plan.topupBonusPct })}
        </p>

        <ul className="mt-4 space-y-2 text-xs text-muted-foreground">
          {summarizePlanFeatures(plan, locale).map((feat) => (
            <li key={feat} className="flex items-start gap-2">
              <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
              <span>{feat}</span>
            </li>
          ))}
        </ul>
      </div>

      <button
        type="button"
        disabled={isCurrent || relation === "free" || isCheckoutLocked || lockedLabel !== undefined}
        onClick={() => onCheckout(plan)}
        className={cn(
          "mt-5 inline-flex h-10 w-full items-center justify-center gap-1.5 rounded-lg text-xs font-semibold transition-all disabled:opacity-70",
          CTA_CLASS[relation]
        )}
      >
        {isBusy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
        <span>{lockedLabel ?? ctaLabel(relation, plan.name, t)}</span>
      </button>
    </section>
  );
}
