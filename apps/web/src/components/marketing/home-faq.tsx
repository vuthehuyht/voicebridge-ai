"use client";

import React from "react";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { HOME_FAQ_KEYS, homeMessages } from "@/lib/i18n/messages/home";
import { SectionHeading } from "./section-heading";

export function HomeFaq() {
  const t = useDomainTranslator(homeMessages);

  return (
    <section id="faq" className="scroll-mt-20 py-20 sm:py-28">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <SectionHeading eyebrow={t("faq.eyebrow")} title={t("faq.title")} />
        <div className="mx-auto mt-12 max-w-3xl">
          {HOME_FAQ_KEYS.map(({ q, a }, index) => (
            <details key={q} open={index === 0} className="group border-b border-border px-1 py-5">
              <summary className="flex cursor-pointer list-none items-start justify-between gap-5 text-base font-semibold text-foreground sm:text-[17px] [&::-webkit-details-marker]:hidden">
                {t(q)}
                <span aria-hidden="true" className="text-2xl leading-none font-normal text-indigo-600">
                  <span className="group-open:hidden">+</span>
                  <span className="hidden group-open:inline">–</span>
                </span>
              </summary>
              <p className="mt-3 text-[15px] leading-relaxed text-muted-foreground sm:text-base">{t(a)}</p>
            </details>
          ))}
        </div>
      </div>
    </section>
  );
}
