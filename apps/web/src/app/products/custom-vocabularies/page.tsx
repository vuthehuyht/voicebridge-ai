"use client";

import React, { useState } from "react";
import { BookOpen, CheckCircle2, Sparkles, Upload } from "lucide-react";
import { ProductPageShell } from "@/components/products/product-page-shell";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { marketingMessages } from "@/lib/i18n/messages/marketing";
import { cn } from "@/lib/utils";

type DomainKey = "cloud" | "medical" | "finance";

const DOMAIN_TERMS: Record<DomainKey, string[]> = {
  cloud: ["ElastiCache", "AppSync Events", "Fargate", "uvloop", "VoiceBridge AI"],
  medical: ["Metformin", "Atorvastatin", "Echocardiography", "HbA1c", "MRI 3 Tesla"],
  finance: ["NAPAS EMVCo", "VietQR", "EBITDA", "PCI-DSS", "Off-session Charge"],
};

export default function CustomVocabulariesProductPage() {
  const t = useDomainTranslator(marketingMessages);
  const [domain, setDomain] = useState<DomainKey>("cloud");

  const domainExamples: Record<
    DomainKey,
    { name: string; terms: string[]; before: string; after: string }
  > = {
    cloud: {
      name: t("vocab.domain.cloud.name"),
      terms: DOMAIN_TERMS.cloud,
      before: t("vocab.domain.cloud.before"),
      after: t("vocab.domain.cloud.after"),
    },
    medical: {
      name: t("vocab.domain.medical.name"),
      terms: DOMAIN_TERMS.medical,
      before: t("vocab.domain.medical.before"),
      after: t("vocab.domain.medical.after"),
    },
    finance: {
      name: t("vocab.domain.finance.name"),
      terms: DOMAIN_TERMS.finance,
      before: t("vocab.domain.finance.before"),
      after: t("vocab.domain.finance.after"),
    },
  };

  const active = domainExamples[domain];

  return (
    <ProductPageShell
      badge={t("vocab.badge")}
      title={t("vocab.title")}
      subtitle={t("vocab.subtitle")}
    >
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        {[
          {
            plan: "PRO",
            quota: t("vocab.tier.pro.quota"),
            note: t("vocab.tier.pro.note"),
          },
          {
            plan: "BUSINESS",
            quota: t("vocab.tier.business.quota"),
            note: t("vocab.tier.business.note"),
          },
          {
            plan: "ENTERPRISE",
            quota: t("vocab.tier.enterprise.quota"),
            note: t("vocab.tier.enterprise.note"),
          },
        ].map((tier) => (
          <div
            key={tier.plan}
            className="rounded-2xl border border-border bg-card p-5 shadow-sm"
          >
            <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-[10px] font-bold text-indigo-700">
              {tier.plan}
            </span>
            <p className="mt-2 text-sm font-bold text-foreground">{tier.quota}</p>
            <p className="mt-1 text-xs text-muted-foreground">{tier.note}</p>
          </div>
        ))}
      </div>

      <div className="rounded-2xl border border-border bg-card p-6 shadow-sm space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
          <div className="flex flex-wrap items-center gap-2">
            {(Object.keys(domainExamples) as DomainKey[]).map((key) => (
              <button
                key={key}
                type="button"
                onClick={() => setDomain(key)}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors",
                  domain === key
                    ? "border-indigo-600 bg-indigo-50 text-indigo-700"
                    : "border-border bg-background text-muted-foreground hover:text-foreground"
                )}
              >
                <BookOpen className="h-3.5 w-3.5" />
                <span>{domainExamples[key].name}</span>
              </button>
            ))}
          </div>

          <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/25 bg-emerald-500/10 px-3 py-1 text-[11px] font-semibold text-emerald-700">
            <CheckCircle2 className="h-3.5 w-3.5" />
            <span>{t("vocab.syncStatus")}</span>
          </span>
        </div>

        <div className="space-y-2">
          <p className="text-xs font-semibold text-muted-foreground">
            {t("vocab.termsLabel", { name: active.name })}
          </p>
          <div className="flex flex-wrap gap-2">
            {active.terms.map((term) => (
              <span
                key={term}
                className="rounded-lg border border-indigo-200 bg-indigo-50/70 px-2.5 py-1 text-xs font-semibold text-indigo-700"
              >
                {term}
              </span>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div className="rounded-xl border border-rose-200 bg-rose-50/50 p-4">
            <p className="text-[11px] font-bold uppercase tracking-wider text-rose-700">
              {t("vocab.beforeLabel")}
            </p>
            <p className="mt-2 text-sm leading-relaxed text-slate-700">
              {active.before}
            </p>
          </div>

          <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-4">
            <p className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-emerald-700">
              <Sparkles className="h-3.5 w-3.5" />
              <span>{t("vocab.afterLabel")}</span>
            </p>
            <p className="mt-2 text-sm font-medium leading-relaxed text-foreground">
              {active.after}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 rounded-xl bg-slate-50 px-4 py-3 text-xs text-muted-foreground">
          <Upload className="h-4 w-4 shrink-0 text-indigo-600" />
          <span>
            {t("vocab.uploadPrefix")} <strong>.CSV / .TXT</strong>{" "}
            {t("vocab.uploadSuffix")}
          </span>
        </div>
      </div>
    </ProductPageShell>
  );
}
