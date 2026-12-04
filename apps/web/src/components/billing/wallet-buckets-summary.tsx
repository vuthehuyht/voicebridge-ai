"use client";

import React from "react";
import { billingMessages } from "@/lib/i18n/messages/billing";
import { useDomainTranslator, useI18n } from "@/lib/i18n/provider";
import type { WalletSummary } from "@/lib/user-api";
import type { WalletDetail } from "@/lib/wallet-api";
import { formatCredits, formatDate, parseDecimalNumber } from "@/lib/utils";

interface WalletBucketsSummaryProps {
  /** Full wallet detail when loaded, else the lighter /users/me wallet summary. */
  wallet: WalletDetail | WalletSummary | null;
}

export function WalletBucketsSummary({ wallet }: WalletBucketsSummaryProps) {
  const { locale } = useI18n();
  const t = useDomainTranslator(billingMessages);
  if (!wallet) {
    return (
      <section className="rounded-2xl border border-border bg-card p-6 text-xs text-muted-foreground shadow-sm">
        {t("bucketsSummary.unavailable")}
      </section>
    );
  }

  const totalCredits = parseDecimalNumber(
    "totalCredits" in wallet ? wallet.totalCredits : wallet.balance,
    0
  );
  const promoExpiry = formatDate(wallet.promoExpiresAt, locale);
  const planExpiry = formatDate(wallet.planCreditsExpiresAt, locale);

  return (
    <section className="rounded-2xl border border-border bg-card p-6 shadow-sm">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-base font-bold text-foreground">{t("bucketsSummary.title")}</h2>
          <p className="text-xs text-muted-foreground">{t("bucketsSummary.subtitle")}</p>
        </div>
        <p className="text-2xl font-bold text-indigo-700 tabular-nums">
          {formatCredits(totalCredits)}
        </p>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="rounded-xl border border-amber-200 bg-amber-50/50 p-4">
          <p className="text-xs font-semibold text-amber-800">{t("bucketsSummary.promoLabel")}</p>
          <p className="mt-1 text-lg font-bold text-foreground tabular-nums">
            {formatCredits(parseDecimalNumber(wallet.promoCredits, 0))}
          </p>
          <p className="mt-0.5 text-[11px] text-muted-foreground">
            {promoExpiry
              ? t("bucketsSummary.promoExpiry", { date: promoExpiry })
              : t("bucketsSummary.noExpirySet")}
          </p>
        </div>

        <div className="rounded-xl border border-sky-200 bg-sky-50/50 p-4">
          <p className="text-xs font-semibold text-sky-800">{t("bucketsSummary.planLabel")}</p>
          <p className="mt-1 text-lg font-bold text-foreground tabular-nums">
            {formatCredits(parseDecimalNumber(wallet.planCredits, 0))}
          </p>
          <p className="mt-0.5 text-[11px] text-muted-foreground">
            {planExpiry
              ? t("bucketsSummary.planReset", { date: planExpiry })
              : t("bucketsSummary.paidCycle")}
          </p>
        </div>

        <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-4">
          <p className="text-xs font-semibold text-emerald-800">{t("bucketsSummary.topupLabel")}</p>
          <p className="mt-1 text-lg font-bold text-foreground tabular-nums">
            {formatCredits(parseDecimalNumber(wallet.topupCredits, 0))}
          </p>
          <p className="mt-0.5 text-[11px] text-muted-foreground">
            {t("bucketsSummary.topupNote")}
          </p>
        </div>
      </div>
    </section>
  );
}
