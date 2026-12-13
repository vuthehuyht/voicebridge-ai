"use client";

import React from "react";
import { translateErrorCode } from "@/lib/errors/error-messages";
import { billingMessages } from "@/lib/i18n/messages/billing";
import { useDomainTranslator, useI18n } from "@/lib/i18n/provider";
import { formatCurrency, parseDecimalNumber } from "@/lib/utils";
import type { StripePromoPreviewItem } from "@/lib/wallet-api";

interface PromoPriceTagProps {
  /** This card's row from the promo preview; nothing renders without one. */
  item: StripePromoPreviewItem | undefined;
}

/** Shows a card's server-priced discount, or why the applied code does not cover this card. */
export function PromoPriceTag({ item }: PromoPriceTagProps) {
  const { locale } = useI18n();
  const t = useDomainTranslator(billingMessages);
  if (!item) return null;

  if (!item.eligible) {
    const reason = translateErrorCode(
      item.reasonCode ?? undefined,
      undefined,
      t("stripeDiscount.applyError"),
      locale
    );
    return (
      <p className="mt-2 rounded-lg bg-amber-50 px-2.5 py-1.5 text-[11px] font-medium text-amber-800">
        {t("stripeDiscount.notEligible", { reason })}
      </p>
    );
  }

  return (
    <div className="mt-2 flex flex-wrap items-baseline gap-x-2 gap-y-0.5 rounded-lg bg-emerald-50 px-2.5 py-1.5">
      <s
        aria-label={t("stripeDiscount.originalPrice")}
        className="text-xs text-muted-foreground"
      >
        {formatCurrency(parseDecimalNumber(item.originalAmountUsd))}
      </s>
      <span className="text-base font-bold text-emerald-700 tabular-nums">
        {formatCurrency(parseDecimalNumber(item.finalAmountUsd))}
      </span>
      <span className="text-[11px] font-semibold text-emerald-700">
        {t("stripeDiscount.savings", {
          amount: formatCurrency(parseDecimalNumber(item.discountAmountUsd)),
        })}
      </span>
    </div>
  );
}
