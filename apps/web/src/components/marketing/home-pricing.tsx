"use client";

import React from "react";
import Link from "next/link";
import { Check } from "lucide-react";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { homeMessages, type HomeMessageKey } from "@/lib/i18n/messages/home";
import { SectionHeading } from "./section-heading";

// Mirrors the plan seeds in apps/backend/app/schemas/entitlements.py (static export: no API call).
const PLANS: ReadonlyArray<{
  id: "free" | "pro" | "business" | "enterprise";
  name: string;
  price: string;
  monthly: boolean;
  popular?: boolean;
}> = [
  { id: "free", name: "Free", price: "$0", monthly: false },
  { id: "pro", name: "Pro", price: "$19", monthly: true, popular: true },
  { id: "business", name: "Business", price: "$59", monthly: true },
  { id: "enterprise", name: "Enterprise", price: "$199", monthly: true },
];

const FEATURE_NUMBERS = [1, 2, 3, 4] as const;

export function HomePricing() {
  const t = useDomainTranslator(homeMessages);

  return (
    <section id="price" className="scroll-mt-20 bg-slate-50 py-20 sm:py-28">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <SectionHeading eyebrow={t("pricing.eyebrow")} title={t("pricing.title")} lead={t("pricing.lead")} />
        <div className="mt-14 grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
          {PLANS.map((plan) => {
            const features: HomeMessageKey[] = FEATURE_NUMBERS.map((n) => `pricing.${plan.id}.f${n}` as const);
            return (
              <article
                key={plan.id}
                className={
                  plan.popular
                    ? "relative flex flex-col rounded-[22px] border-2 border-indigo-600 bg-card p-7 shadow-2xl shadow-indigo-600/25"
                    : "flex flex-col rounded-[22px] border border-border bg-card p-7"
                }
              >
                {plan.popular ? (
                  <span className="absolute -top-3 left-6 rounded-full bg-indigo-600 px-2.5 py-1 text-xs font-bold text-white">
                    {t("pricing.popular")}
                  </span>
                ) : null}
                <h3 className="text-base font-bold text-foreground">{plan.name}</h3>
                <p className="mt-1 min-h-10 text-sm text-muted-foreground">{t(`pricing.${plan.id}.for`)}</p>
                <p data-testid="plan-price" className="mt-4 text-4xl font-extrabold tracking-tight text-foreground">
                  {plan.price}
                  {plan.monthly ? (
                    <span className="text-[15px] font-medium text-muted-foreground">{t("pricing.perMonth")}</span>
                  ) : null}
                </p>
                <ul className="my-6 flex flex-1 flex-col gap-2.5 text-sm text-slate-700">
                  {features.map((key) => (
                    <li key={key} className="flex gap-2">
                      <Check className="mt-0.5 h-4 w-4 shrink-0 text-indigo-600" />
                      {t(key)}
                    </li>
                  ))}
                </ul>
                <Link
                  href="/register"
                  className={
                    plan.popular
                      ? "rounded-xl bg-gradient-to-br from-indigo-600 to-indigo-700 py-2.5 text-center text-sm font-semibold text-white shadow-md shadow-indigo-600/30"
                      : "rounded-xl border border-border bg-card py-2.5 text-center text-sm font-semibold text-foreground hover:bg-muted"
                  }
                >
                  {t(`pricing.${plan.id}.cta`)}
                </Link>
              </article>
            );
          })}
        </div>
        <p className="mt-7 text-center text-[15px] text-muted-foreground">
          {t("pricing.note")}{" "}
          <Link href="/pricing" className="font-semibold text-indigo-600 hover:underline">
            {t("pricing.fullLink")}
          </Link>
        </p>
      </div>
    </section>
  );
}
