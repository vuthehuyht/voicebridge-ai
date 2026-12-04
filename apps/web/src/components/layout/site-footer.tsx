"use client";

import React from "react";
import Link from "next/link";
import { AudioWaveform, Globe2, Mail, ShieldCheck } from "lucide-react";
import { LanguageSwitcher } from "@/components/layout/language-switcher";
import { commonMessages, type CommonMessageKey } from "@/lib/i18n/messages/common";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { getSupportEmail } from "@/lib/support-email";

const PRODUCT_FEATURES: ReadonlyArray<{ href: string; labelKey: CommonMessageKey }> = [
  { href: "/products/realtime-translation", labelKey: "footer.productRealtime" },
  { href: "/pricing", labelKey: "footer.productPricing" },
  { href: "/products/transcripts-ai-summary", labelKey: "footer.productTranscripts" },
  { href: "/products/custom-vocabularies", labelKey: "footer.productVocabularies" },
];

export function SiteFooter() {
  const supportEmail = getSupportEmail();
  const t = useDomainTranslator(commonMessages);

  return (
    <footer className="border-t border-border bg-card/90">
      <div className="mx-auto max-w-7xl px-4 py-10 sm:px-6 lg:px-8">
        <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
          <div className="space-y-3 lg:col-span-5">
            <Link href="/" className="inline-flex items-center gap-2.5">
              <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-indigo-700 text-white shadow-sm shadow-indigo-600/20">
                <AudioWaveform className="h-4 w-4" />
              </span>
              <span className="text-sm font-bold tracking-tight text-foreground">
                VoiceBridge AI
              </span>
            </Link>
            <p className="max-w-sm text-xs leading-relaxed text-muted-foreground">
              {t("footer.tagline")}
            </p>
            <div className="flex flex-wrap items-center gap-2 pt-0.5">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/25 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-semibold text-emerald-700">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                <span>{t("footer.badgeRealtime")}</span>
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-muted/60 px-2.5 py-1 text-[11px] font-medium text-muted-foreground">
                <Globe2 className="h-3 w-3 text-indigo-600" />
                <span>{t("footer.badgeCapacity")}</span>
              </span>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-8 sm:grid-cols-3 lg:col-span-7">
            <div className="space-y-3">
              <p className="text-xs font-semibold uppercase tracking-wider text-foreground">
                {t("footer.sectionProduct")}
              </p>
              <ul className="space-y-2 text-xs text-muted-foreground">
                {PRODUCT_FEATURES.map((feature) => (
                  <li key={feature.href} className="leading-relaxed">
                    <Link
                      href={feature.href}
                      className="transition-colors hover:text-foreground"
                    >
                      {t(feature.labelKey)}
                    </Link>
                  </li>
                ))}
              </ul>
            </div>

            <div className="space-y-3">
              <p className="text-xs font-semibold uppercase tracking-wider text-foreground">
                {t("footer.sectionSupport")}
              </p>
              <ul className="space-y-2 text-xs text-muted-foreground">
                <li>
                  <a
                    href={`mailto:${supportEmail}`}
                    className="inline-flex items-center gap-1.5 transition-colors hover:text-foreground"
                  >
                    <Mail className="h-3.5 w-3.5" />
                    <span>{supportEmail}</span>
                  </a>
                </li>
                <li>
                  <Link
                    href="/help"
                    className="transition-colors hover:text-foreground"
                  >
                    {t("footer.helpCenter")}
                  </Link>
                </li>
              </ul>
            </div>

            <div className="col-span-2 space-y-3 sm:col-span-1">
              <p className="text-xs font-semibold uppercase tracking-wider text-foreground">
                {t("footer.sectionLegal")}
              </p>
              <ul className="space-y-2 text-xs text-muted-foreground">
                <li>
                  <Link
                    href="/terms"
                    className="transition-colors hover:text-foreground"
                  >
                    {t("footer.terms")}
                  </Link>
                </li>
                <li>
                  <Link
                    href="/privacy"
                    className="transition-colors hover:text-foreground"
                  >
                    {t("footer.privacy")}
                  </Link>
                </li>
                <li className="inline-flex items-center gap-1.5 text-[11px] font-medium text-emerald-700">
                  <ShieldCheck className="h-3.5 w-3.5 shrink-0" />
                  <span>{t("footer.gdpr")}</span>
                </li>
              </ul>
            </div>
          </div>
        </div>

        <div className="mt-8 flex flex-col gap-3 border-t border-border/70 pt-5 text-xs text-muted-foreground sm:flex-row sm:items-center sm:justify-between">
          <p>© 2026 VoiceBridge AI. All rights reserved.</p>
          <div className="flex flex-wrap items-center gap-3">
            <p>{t("footer.bottomNote")}</p>
            <LanguageSwitcher />
          </div>
        </div>
      </div>
    </footer>
  );
}
