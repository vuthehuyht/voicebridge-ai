"use client";

import React, { useState } from "react";
import { Gift, Loader2 } from "lucide-react";
import { apiErrorMessage } from "@/lib/api-base";
import { formatCredits, parseDecimalNumber } from "@/lib/utils";
import { type WalletDetail, redeemPromoCode } from "@/lib/wallet-api";
import type { BillingFeedback } from "./billing-feedback";

interface PromoCodeFormProps {
  onWalletChange: (wallet: WalletDetail) => void;
  feedback: BillingFeedback;
}

export function PromoCodeForm({ onWalletChange, feedback }: PromoCodeFormProps) {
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
        `Áp dụng mã ${result.code} thành công! Đã cộng ${formatCredits(parseDecimalNumber(result.creditsGranted))} vào ngăn Khuyến mãi.`
      );
    } catch (error) {
      feedback.showError(apiErrorMessage(error, "Mã khuyến mãi không hợp lệ hoặc đã được sử dụng."));
    } finally {
      setIsRedeeming(false);
    }
  };

  return (
    <section className="rounded-2xl border border-border bg-card p-5 shadow-sm">
      <div className="flex items-center gap-2">
        <Gift className="h-4 w-4 text-amber-600" />
        <h2 className="text-sm font-bold text-foreground">Nhập mã khuyến mãi (Promo Code)</h2>
      </div>
      <p className="mt-1 text-xs text-muted-foreground">
        Credit từ mã khuyến mãi được cộng vào ngăn Khuyến mãi và ưu tiên trừ trước.
      </p>
      <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 flex gap-2">
        <input
          type="text"
          value={promoCodeInput}
          onChange={(e) => setPromoCodeInput(e.target.value.toUpperCase())}
          placeholder="VD: LAUNCH500"
          aria-label="Mã khuyến mãi"
          className="h-10 flex-1 rounded-lg border border-border bg-background px-3 text-xs font-semibold uppercase tracking-wider text-foreground focus:border-indigo-500 focus:outline-none"
        />
        <button
          type="submit"
          disabled={isRedeeming || !promoCodeInput.trim()}
          className="inline-flex h-10 items-center gap-1.5 rounded-lg bg-indigo-600 px-4 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
        >
          {isRedeeming && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          <span>Áp dụng</span>
        </button>
      </form>
    </section>
  );
}
