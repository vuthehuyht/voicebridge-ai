"use client";

import React, { useState } from "react";
import { Loader2, Tag, X } from "lucide-react";
import { apiErrorMessage } from "@/lib/api-base";
import { billingMessages } from "@/lib/i18n/messages/billing";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { previewStripePromo, type StripePromoPreviewResponse } from "@/lib/wallet-api";

interface StripeDiscountInputProps {
  itemType: "SUBSCRIPTION" | "TOPUP";
  appliedPromo: StripePromoPreviewResponse | null;
  onApply: (preview: StripePromoPreviewResponse) => void;
  onClear: () => void;
  disabled?: boolean;
}

/**
 * Optional Stripe checkout discount code box. The server prices the code against every card,
 * so each card shows its own discounted price instead of a single summary here.
 */
export function StripeDiscountInput({
  itemType,
  appliedPromo,
  onApply,
  onClear,
  disabled = false,
}: StripeDiscountInputProps) {
  const t = useDomainTranslator(billingMessages);
  const [codeInput, setCodeInput] = useState("");
  const [isChecking, setIsChecking] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleApply = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const cleaned = codeInput.trim().toUpperCase();
    if (!cleaned || isChecking || disabled) return;

    setIsChecking(true);
    setErrorMsg(null);
    try {
      onApply(await previewStripePromo({ code: cleaned, itemType }));
    } catch (error) {
      setErrorMsg(apiErrorMessage(error, t("stripeDiscount.applyError")));
    } finally {
      setIsChecking(false);
    }
  };

  if (appliedPromo) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-200 bg-emerald-50/70 px-3.5 py-2.5 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-0.5 font-mono font-bold text-emerald-800">
            <Tag className="h-3 w-3" />
            {t("stripeDiscount.appliedBadge", { code: appliedPromo.code })}
          </span>
          <span className="font-medium text-emerald-900">{t("stripeDiscount.appliedHint")}</span>
        </div>
        <button
          type="button"
          onClick={() => {
            setCodeInput("");
            setErrorMsg(null);
            onClear();
          }}
          disabled={disabled}
          className="inline-flex items-center gap-1 rounded-lg border border-emerald-300 bg-white px-2.5 py-1 font-semibold text-emerald-800 hover:bg-emerald-100 disabled:opacity-50"
        >
          <X className="h-3 w-3" />
          <span>{t("stripeDiscount.clearBtn")}</span>
        </button>
      </div>
    );
  }

  return (
    <form
      onSubmit={(e) => void handleApply(e)}
      className="flex flex-col gap-1.5 rounded-xl border border-border bg-muted/20 p-3 sm:flex-row sm:items-center sm:justify-between"
    >
      <div className="flex flex-1 flex-col gap-1">
        <label htmlFor={`stripe-discount-${itemType}`} className="text-xs font-semibold text-foreground">
          {t("stripeDiscount.label")}
        </label>
        <div className="flex flex-wrap items-center gap-2">
          <input
            id={`stripe-discount-${itemType}`}
            type="text"
            value={codeInput}
            onChange={(e) => {
              setCodeInput(e.target.value);
              if (errorMsg) setErrorMsg(null);
            }}
            placeholder={t("stripeDiscount.placeholder")}
            disabled={disabled || isChecking}
            className="h-8 min-w-[160px] flex-1 rounded-lg border border-border bg-background px-2.5 font-mono text-xs uppercase focus:border-indigo-500 focus:outline-none"
          />
          <button
            type="submit"
            disabled={disabled || isChecking || !codeInput.trim()}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-slate-900 px-3 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {isChecking && <Loader2 className="h-3 w-3 animate-spin" />}
            <span>{t("stripeDiscount.applyBtn")}</span>
          </button>
        </div>
        {errorMsg && (
          <p role="alert" className="text-[11px] font-medium text-destructive">
            {errorMsg}
          </p>
        )}
      </div>
    </form>
  );
}
