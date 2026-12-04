"use client";

import React, { useState } from "react";
import { Gift, Loader2 } from "lucide-react";
import { apiErrorMessage } from "@/lib/api-base";
import { billingMessages } from "@/lib/i18n/messages/billing";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { formatCredits, parseDecimalNumber } from "@/lib/utils";
import { type WalletDetail, redeemPromoCode } from "@/lib/wallet-api";
import type { BillingFeedback } from "./billing-feedback";

interface PromoCodeFormProps {
  onWalletChange: (wallet: WalletDetail) => void;
  feedback: BillingFeedback;
}

export function PromoCodeForm({ onWalletChange, feedback }: PromoCodeFormProps) {
  const t = useDomainTranslator(billingMessages);
  const [promoCodeInput, setPromoCodeInput] = useState("");
  const [isRedeeming, setIsRedeeming] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = promoCodeInput.trim();
    if (!trimmed) {
      return;
    }
    setIsRedeeming(true);
    feedback.clear();
    try {
      const result = await redeemPromoCode(trimmed);
      onWalletChange(result.wallet);
      setPromoCodeInput("");
      feedback.showStatus(
        t("promo.redeemSuccess", {
          code: result.code,
          credits: formatCredits(parseDecimalNumber(result.creditsGranted)),
        })
      );
    } catch (error) {
      feedback.showError(apiErrorMessage(error, t("promo.redeemError")));
    } finally {
      setIsRedeeming(false);
    }
  };

  return (
    <section className="rounded-2xl border border-border bg-card p-5 shadow-sm">
      <div className="flex items-center gap-2">
        <Gift className="h-4 w-4 text-amber-600" />
        <h2 className="text-sm font-bold text-foreground">{t("promo.title")}</h2>
      </div>
      <p className="mt-1 text-xs text-muted-foreground">{t("promo.desc")}</p>
      <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 flex gap-2">
        <input
          type="text"
          value={promoCodeInput}
          onChange={(e) => setPromoCodeInput(e.target.value.toUpperCase())}
          placeholder={t("promo.placeholder")}
          aria-label={t("promo.inputAria")}
          className="h-10 flex-1 rounded-lg border border-border bg-background px-3 text-xs font-semibold uppercase tracking-wider text-foreground focus:border-indigo-500 focus:outline-none"
        />
        <button
          type="submit"
          disabled={isRedeeming || !promoCodeInput.trim()}
          className="inline-flex h-10 items-center gap-1.5 rounded-lg bg-indigo-600 px-4 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
        >
          {isRedeeming && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          <span>{t("promo.applyBtn")}</span>
        </button>
      </form>
    </section>
  );
}
