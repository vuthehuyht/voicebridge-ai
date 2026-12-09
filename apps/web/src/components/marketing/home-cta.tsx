"use client";

import React from "react";
import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { homeMessages } from "@/lib/i18n/messages/home";

export function HomeCta() {
  const t = useDomainTranslator(homeMessages);

  return (
    <section className="px-4 pb-20 sm:px-6 lg:px-8">
      <div className="relative mx-auto max-w-7xl overflow-hidden rounded-[32px] bg-gradient-to-br from-indigo-900 via-indigo-600 to-cyan-600 px-6 py-16 text-center text-white sm:px-10 sm:py-20">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -right-28 -top-28 h-[420px] w-[420px] rounded-full bg-white/[0.07]"
        />
        <h2 className="relative text-3xl font-extrabold tracking-tight sm:text-4xl">{t("cta.title")}</h2>
        <p className="relative mx-auto mt-3 max-w-2xl text-base text-indigo-100 sm:text-lg">{t("cta.subtitle")}</p>
        <Link
          href="/register"
          className="relative mt-8 inline-flex items-center gap-2 rounded-xl bg-white px-5 py-3 text-[15px] font-semibold text-indigo-700 shadow-xl shadow-black/20 transition-transform hover:-translate-y-px"
        >
          <span>{t("cta.button")}</span>
          <ArrowRight className="h-4 w-4" />
        </Link>
      </div>
    </section>
  );
}
