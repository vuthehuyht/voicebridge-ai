"use client";

import React from "react";
import Link from "next/link";
import { ArrowRight, AudioWaveform } from "lucide-react";
import { LanguageSwitcher } from "@/components/layout/language-switcher";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { homeMessages, type HomeMessageKey } from "@/lib/i18n/messages/home";

const SECTION_LINKS: ReadonlyArray<{ href: string; label: HomeMessageKey }> = [
  { href: "#use", label: "nav.useCases" },
  { href: "#feat", label: "nav.features" },
  { href: "#price", label: "nav.pricing" },
  { href: "#faq", label: "nav.faq" },
];

export function HomeNav() {
  const t = useDomainTranslator(homeMessages);

  return (
    <header className="sticky top-0 z-30 border-b border-border/70 bg-white/85 backdrop-blur-md">
      {/* Below lg the section links wrap onto their own scrollable row instead of disappearing. */}
      <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-4 px-4 sm:px-6 lg:h-16 lg:flex-nowrap lg:gap-8 lg:px-8">
        <Link href="/" className="inline-flex h-16 items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-indigo-700 text-white shadow-sm shadow-indigo-600/25">
            <AudioWaveform className="h-5 w-5" />
          </span>
          <span className="whitespace-nowrap text-[15px] font-extrabold tracking-tight text-foreground">VoiceBridge AI</span>
        </Link>
        <nav
          aria-label={t("nav.sectionsAria")}
          className="order-last -mx-4 flex w-[calc(100%+2rem)] items-center gap-5 overflow-x-auto whitespace-nowrap px-4 pb-3 text-sm font-medium text-slate-600 sm:-mx-6 sm:w-[calc(100%+3rem)] sm:px-6 lg:order-none lg:mx-0 lg:w-auto lg:gap-7 lg:overflow-visible lg:px-0 lg:pb-0"
        >
          {SECTION_LINKS.map((link) => (
            <a key={link.href} href={link.href} className="transition-colors hover:text-foreground">
              {t(link.label)}
            </a>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <LanguageSwitcher />
          <Link
            href="/login"
            className="whitespace-nowrap rounded-lg px-3 py-2 text-sm font-semibold text-foreground transition-colors hover:bg-muted"
          >
            {t("nav.login")}
          </Link>
          <Link
            href="/register"
            className="hidden items-center gap-1.5 whitespace-nowrap rounded-lg bg-gradient-to-br from-indigo-600 to-indigo-700 px-4 py-2 text-sm font-semibold text-white shadow-sm shadow-indigo-600/30 sm:inline-flex"
          >
            <span>{t("nav.tryFree")}</span>
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      </div>
    </header>
  );
}
