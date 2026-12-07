"use client";

import React from "react";
import { AlertCircle, Check, CheckCircle2, XCircle } from "lucide-react";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { homeMessages } from "@/lib/i18n/messages/home";
import { SectionHeading } from "./section-heading";

const ITEMS = [1, 2, 3, 4] as const;

export function HomeFit() {
  const t = useDomainTranslator(homeMessages);

  return (
    <section className="py-20 sm:py-28">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <SectionHeading eyebrow={t("fit.eyebrow")} title={t("fit.title")} lead={t("fit.lead")} />
        <div className="mt-14 grid grid-cols-1 gap-6 md:grid-cols-2">
          <div className="rounded-3xl border border-emerald-200 bg-gradient-to-br from-emerald-50 to-white p-8 sm:p-9">
            <h3 className="mb-5 flex items-center gap-2.5 text-xl font-bold text-foreground">
              <CheckCircle2 className="h-5 w-5 text-emerald-600" />
              {t("fit.yesTitle")}
            </h3>
            <ul className="flex flex-col gap-3.5">
              {ITEMS.map((n) => (
                <li key={n} className="flex gap-3 text-base leading-relaxed text-slate-700">
                  <Check className="mt-1 h-4 w-4 shrink-0 text-emerald-600" />
                  {t(`fit.yes${n}`)}
                </li>
              ))}
            </ul>
          </div>
          <div className="rounded-3xl border border-orange-200 bg-gradient-to-br from-orange-50 to-white p-8 sm:p-9">
            <h3 className="mb-5 flex items-center gap-2.5 text-xl font-bold text-foreground">
              <XCircle className="h-5 w-5 text-orange-600" />
              {t("fit.noTitle")}
            </h3>
            <ul className="flex flex-col gap-3.5">
              {ITEMS.map((n) => (
                <li key={n} className="flex gap-3 text-base leading-relaxed text-slate-700">
                  <AlertCircle className="mt-1 h-4 w-4 shrink-0 text-orange-600" />
                  {t(`fit.no${n}`)}
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>
    </section>
  );
}
