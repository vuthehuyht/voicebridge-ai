"use client";

import React from "react";
import Link from "next/link";
import { ArrowRight, Check, Sparkles } from "lucide-react";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { homeMessages, type HomeMessageKey } from "@/lib/i18n/messages/home";
import { HeroDemo } from "./hero-demo";

const TRUST_KEYS: HomeMessageKey[] = ["hero.trustNoCard", "hero.trustNoAccount", "hero.trustFreeLimit"];

const STATS: ReadonlyArray<{ value: HomeMessageKey; label: HomeMessageKey }> = [
  { value: "stats.instantValue", label: "stats.instantLabel" },
  { value: "stats.listenersValue", label: "stats.listenersLabel" },
  { value: "stats.langsValue", label: "stats.langsLabel" },
  { value: "stats.appsValue", label: "stats.appsLabel" },
];

export function HomeHero() {
  const t = useDomainTranslator(homeMessages);

  return (
    <>
      <section className="relative overflow-hidden">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -right-48 -top-48 h-[760px] w-[760px] rounded-full bg-[radial-gradient(circle,rgba(99,102,241,0.16),transparent_62%)]"
        />
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -bottom-72 -left-64 h-[640px] w-[640px] rounded-full bg-[radial-gradient(circle,rgba(8,145,178,0.10),transparent_62%)]"
        />
        <div className="relative mx-auto grid max-w-7xl grid-cols-1 items-center gap-12 px-4 pb-20 pt-14 sm:px-6 xl:grid-cols-2 xl:gap-14 lg:px-8 lg:pb-28 lg:pt-20">
          <div>
            <span className="inline-flex items-center gap-2 rounded-full border border-indigo-100 bg-indigo-50 px-3 py-1.5 text-[13px] font-semibold text-indigo-600">
              <Sparkles className="h-3.5 w-3.5" />
              {t("hero.eyebrow")}
            </span>
            <h1 className="mt-6 text-4xl font-extrabold leading-[1.15] tracking-tight text-foreground sm:text-5xl lg:text-[56px]">
              {t("hero.titleLine1")}{" "}
              <span className="block bg-gradient-to-r from-indigo-600 to-cyan-600 bg-clip-text pb-1 text-transparent">
                {t("hero.titleLine2")}
              </span>
            </h1>
            <p className="mt-5 max-w-xl text-base leading-relaxed text-slate-600 sm:text-lg">
              {t("hero.lead")}
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link
                href="/register"
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-br from-indigo-600 to-indigo-700 px-5 py-3 text-[15px] font-semibold text-white shadow-lg shadow-indigo-600/40 transition-transform hover:-translate-y-px"
              >
                <span>{t("hero.ctaPrimary")}</span>
                <ArrowRight className="h-4 w-4" />
              </Link>
              <Link
                href="#use"
                className="inline-flex items-center rounded-xl border border-border bg-card px-5 py-3 text-[15px] font-semibold text-foreground shadow-sm transition-colors hover:bg-muted"
              >
                {t("hero.ctaSecondary")}
              </Link>
            </div>
            <ul className="mt-7 flex flex-wrap gap-x-5 gap-y-2 text-sm text-muted-foreground">
              {TRUST_KEYS.map((key) => (
                <li key={key} className="inline-flex items-center gap-1.5">
                  <Check className="h-4 w-4 text-emerald-500" />
                  {t(key)}
                </li>
              ))}
            </ul>
          </div>
          <HeroDemo />
        </div>
      </section>

      <div className="border-y border-border bg-slate-50">
        <ul className="mx-auto grid max-w-7xl grid-cols-2 gap-6 px-4 py-8 sm:px-6 lg:grid-cols-4 lg:px-8">
          {STATS.map((stat) => (
            <li key={stat.value}>
              <p className="text-2xl font-extrabold tracking-tight text-foreground sm:text-3xl">
                {t(stat.value)}
              </p>
              <p className="mt-1 text-sm text-muted-foreground">{t(stat.label)}</p>
            </li>
          ))}
        </ul>
      </div>
    </>
  );
}
