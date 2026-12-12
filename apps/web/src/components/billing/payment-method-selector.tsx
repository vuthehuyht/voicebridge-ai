"use client";

import React from "react";
import { CreditCard, QrCode } from "lucide-react";
import { billingMessages } from "@/lib/i18n/messages/billing";
import { useDomainTranslator } from "@/lib/i18n/provider";
import type { PaymentProvider } from "@/lib/plan-api";
import { cn } from "@/lib/utils";

interface PaymentMethodSelectorProps {
  value: PaymentProvider;
  onChange: (provider: PaymentProvider) => void;
  disabled?: boolean;
}

export function PaymentMethodSelector({
  value,
  onChange,
  disabled = false,
}: PaymentMethodSelectorProps) {
  const t = useDomainTranslator(billingMessages);

  return (
    <div
      role="group"
      aria-label={t("paymentMethod.label")}
      className="inline-flex rounded-xl border border-border bg-muted/40 p-1"
    >
      <button
        type="button"
        disabled={disabled}
        aria-pressed={value === "STRIPE"}
        onClick={() => onChange("STRIPE")}
        className={cn(
          "inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors",
          value === "STRIPE"
            ? "bg-white text-indigo-700 shadow-sm"
            : "text-muted-foreground hover:text-foreground"
        )}
      >
        <CreditCard className="h-3.5 w-3.5" />
        <span>{t("paymentMethod.stripe")}</span>
      </button>
      <button
        type="button"
        disabled={disabled}
        aria-pressed={value === "VIETQR"}
        onClick={() => onChange("VIETQR")}
        className={cn(
          "inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors",
          value === "VIETQR"
            ? "bg-white text-indigo-700 shadow-sm"
            : "text-muted-foreground hover:text-foreground"
        )}
      >
        <QrCode className="h-3.5 w-3.5" />
        <span>{t("paymentMethod.vietqr")}</span>
      </button>
    </div>
  );
}
