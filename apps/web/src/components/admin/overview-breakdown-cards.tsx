"use client";

import React from "react";
import type { AdminOverviewResponse } from "@/lib/admin-api";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { useDomainTranslator } from "@/lib/i18n/provider";

export function formatUsd(value: number, fractionDigits = 2): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: fractionDigits,
    maximumFractionDigits: fractionDigits,
  }).format(value);
}

function formatCredits(value: number): string {
  return `${value.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })} Cr`;
}

function sharePct(part: number, total: number): number {
  if (total <= 0 || part <= 0) {
    return 0;
  }
  return Math.min(100, Math.round((part / total) * 100));
}

function BarRow({
  label,
  valueText,
  pct,
  barClassName,
}: {
  label: string;
  valueText: string;
  pct: number;
  barClassName: string;
}) {
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between gap-2 text-xs">
        <span className="font-medium text-slate-700">{label}</span>
        <span className="font-semibold text-slate-900">{valueText}</span>
      </div>
      <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
        <div
          className={`h-full rounded-full transition-all ${barClassName}`}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

export function OverviewBreakdownCards({
  overview,
}: {
  overview: AdminOverviewResponse;
}) {
  const t = useDomainTranslator(adminMessages);
  const { revenue, cogs, credits } = overview;
  const providerTotal = Math.max(
    0,
    revenue.byProvider.stripeUsd + revenue.byProvider.vietqrUsd
  );

  return (
    <div className="grid gap-4 lg:grid-cols-3">
      {/* 1. Revenue by Provider & Type */}
      <section className="rounded-2xl border border-border bg-white p-5 shadow-xs">
        <h2 className="text-sm font-bold text-slate-900">
          {t("revenue.cardTitle")}
        </h2>
        <div className="mt-4 space-y-3">
          <BarRow
            label={t("revenue.stripe")}
            valueText={formatUsd(revenue.byProvider.stripeUsd)}
            pct={sharePct(revenue.byProvider.stripeUsd, providerTotal)}
            barClassName="bg-indigo-600"
          />
          <BarRow
            label={t("revenue.vietqr")}
            valueText={formatUsd(revenue.byProvider.vietqrUsd)}
            pct={sharePct(revenue.byProvider.vietqrUsd, providerTotal)}
            barClassName="bg-emerald-600"
          />
        </div>

        <dl className="mt-4 space-y-2 border-t border-border/80 pt-3 text-xs">
          <div className="flex items-center justify-between">
            <dt className="text-muted-foreground">{t("revenue.subscription")}</dt>
            <dd className="font-semibold text-slate-900">
              {formatUsd(revenue.subscriptionUsd)}
            </dd>
          </div>
          <div className="flex items-center justify-between">
            <dt className="text-muted-foreground">{t("revenue.topup")}</dt>
            <dd className="font-semibold text-slate-900">
              {formatUsd(revenue.topupUsd)}
            </dd>
          </div>
          <div className="flex items-center justify-between">
            <dt className="text-muted-foreground">{t("revenue.refund")}</dt>
            <dd className="font-semibold text-rose-600">
              {revenue.refundUsd > 0 ? `-${formatUsd(revenue.refundUsd)}` : formatUsd(0)}
            </dd>
          </div>
        </dl>
      </section>

      {/* 2. AI COGS Breakdown */}
      <section className="rounded-2xl border border-border bg-white p-5 shadow-xs">
        <h2 className="text-sm font-bold text-slate-900">
          {t("cogs.cardTitle")}
        </h2>
        <div className="mt-4 space-y-3">
          <BarRow
            label={t("cogs.stt")}
            valueText={formatUsd(cogs.sttUsd, 4)}
            pct={sharePct(cogs.sttUsd, cogs.totalUsd)}
            barClassName="bg-sky-600"
          />
          <BarRow
            label={t("cogs.mt")}
            valueText={formatUsd(cogs.mtUsd, 4)}
            pct={sharePct(cogs.mtUsd, cogs.totalUsd)}
            barClassName="bg-violet-600"
          />
          <BarRow
            label={t("cogs.tts")}
            valueText={formatUsd(cogs.ttsUsd, 4)}
            pct={sharePct(cogs.ttsUsd, cogs.totalUsd)}
            barClassName="bg-amber-500"
          />
          <BarRow
            label={t("cogs.fanout")}
            valueText={formatUsd(cogs.fanoutUsd, 4)}
            pct={sharePct(cogs.fanoutUsd, cogs.totalUsd)}
            barClassName="bg-slate-500"
          />
          <BarRow
            label={t("cogs.summary")}
            valueText={formatUsd(cogs.summaryUsd, 4)}
            pct={sharePct(cogs.summaryUsd, cogs.totalUsd)}
            barClassName="bg-rose-500"
          />
        </div>
      </section>

      {/* 3. Credit Economy */}
      <section className="rounded-2xl border border-border bg-white p-5 shadow-xs">
        <h2 className="text-sm font-bold text-slate-900">
          {t("credits.cardTitle")}
        </h2>
        <dl className="mt-4 space-y-3 text-xs">
          <div className="flex items-center justify-between rounded-xl bg-emerald-50/70 px-3 py-2.5">
            <dt className="font-medium text-emerald-900">{t("credits.granted")}</dt>
            <dd className="font-bold text-emerald-700">
              {credits.granted >= 0 ? "+" : ""}
              {formatCredits(credits.granted)}
            </dd>
          </div>
          <div className="flex items-center justify-between rounded-xl bg-indigo-50/70 px-3 py-2.5">
            <dt className="font-medium text-indigo-900">{t("credits.consumed")}</dt>
            <dd className="font-bold text-indigo-700">
              -{formatCredits(credits.consumed)}
            </dd>
          </div>
          <div className="flex items-center justify-between rounded-xl bg-amber-50/70 px-3 py-2.5">
            <dt className="font-medium text-amber-900">{t("credits.expired")}</dt>
            <dd className="font-bold text-amber-700">
              -{formatCredits(credits.expired)}
            </dd>
          </div>
          <div className="flex items-center justify-between border-t border-border/80 pt-3">
            <dt className="font-semibold text-slate-800">{t("credits.netDelta")}</dt>
            <dd className="text-sm font-bold text-slate-900">
              {credits.netDelta >= 0 ? "+" : ""}
              {formatCredits(credits.netDelta)}
            </dd>
          </div>
        </dl>
      </section>
    </div>
  );
}
