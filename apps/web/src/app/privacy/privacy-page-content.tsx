"use client";

import React from "react";
import Link from "next/link";
import { ArrowLeft, AudioWaveform, Lock, ShieldCheck } from "lucide-react";
import { LanguageSwitcher } from "@/components/layout/language-switcher";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { marketingMessages } from "@/lib/i18n/messages/marketing";
import { getSupportEmail } from "@/lib/support-email";

export function PrivacyPageContent() {
  const t = useDomainTranslator(marketingMessages);
  const supportEmail = getSupportEmail();

  const sections = [
    {
      title: t("privacy.s1.title"),
      points: [t("privacy.s1.p1"), t("privacy.s1.p2"), t("privacy.s1.p3")],
    },
    {
      title: t("privacy.s2.title"),
      points: [t("privacy.s2.p1"), t("privacy.s2.p2")],
    },
    {
      title: t("privacy.s3.title"),
      points: [t("privacy.s3.p1"), t("privacy.s3.p2"), t("privacy.s3.p3")],
    },
    {
      title: t("privacy.s4.title"),
      points: [t("privacy.s4.p1"), t("privacy.s4.p2")],
    },
    {
      title: t("privacy.s5.title"),
      points: [
        t("privacy.s5.p1"),
        t("privacy.s5.p2", { supportEmail }),
      ],
    },
  ];

  return (
    <div className="flex-1 bg-slate-50/70">
      <div className="border-b border-border bg-card/90">
        <div className="mx-auto flex h-16 max-w-4xl items-center justify-between px-4 sm:px-6 lg:px-8">
          <Link href="/" className="inline-flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-indigo-700 text-white shadow-sm">
              <AudioWaveform className="h-4 w-4" />
            </span>
            <span className="text-sm font-bold tracking-tight text-foreground">
              VoiceBridge AI
            </span>
          </Link>
          <div className="flex items-center gap-3 text-xs font-semibold sm:gap-4">
            <LanguageSwitcher />
            <Link
              href="/terms"
              className="text-muted-foreground transition-colors hover:text-foreground"
            >
              {t("help.nav.terms")}
            </Link>
            <Link
              href="/dashboard"
              className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-background px-3 py-1.5 text-foreground transition-colors hover:bg-muted"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              <span>{t("help.nav.back")}</span>
            </Link>
          </div>
        </div>
      </div>

      <main className="mx-auto max-w-4xl px-4 py-10 sm:px-6 lg:px-8">
        <div className="rounded-2xl border border-border bg-card p-6 shadow-sm sm:p-10">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/25 bg-emerald-500/10 px-3 py-1 text-xs font-semibold text-emerald-700">
              <Lock className="h-3.5 w-3.5" />
              <span>{t("privacy.badge")}</span>
            </span>
            <span className="text-xs text-muted-foreground">
              {t("privacy.updatedAt")}
            </span>
          </div>

          <h1 className="mt-4 text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
            {t("privacy.title")}
          </h1>
          <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
            {t("privacy.subtitle")}
          </p>

          <div className="mt-8 space-y-8">
            {sections.map((section) => (
              <section key={section.title} className="space-y-3">
                <h2 className="text-base font-semibold text-foreground">
                  {section.title}
                </h2>
                <ul className="list-disc space-y-2 pl-5 text-sm leading-relaxed text-muted-foreground">
                  {section.points.map((point) => (
                    <li key={point}>{point}</li>
                  ))}
                </ul>
              </section>
            ))}
          </div>

          <div className="mt-10 flex flex-col gap-3 rounded-xl border border-border bg-muted/40 p-4 text-xs text-muted-foreground sm:flex-row sm:items-center sm:justify-between">
            <div className="inline-flex items-center gap-2 font-medium text-foreground">
              <ShieldCheck className="h-4 w-4 text-emerald-600" />
              <span>{t("privacy.contactTitle")}</span>
            </div>
            <a
              href={`mailto:${supportEmail}`}
              className="font-semibold text-indigo-600 hover:underline"
            >
              {supportEmail}
            </a>
          </div>
        </div>
      </main>
    </div>
  );
}
