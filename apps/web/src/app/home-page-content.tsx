"use client";

import React from "react";
import Link from "next/link";
import {
  ArrowRight,
  AudioWaveform,
  BookOpen,
  CheckCircle2,
  Coins,
  FileText,
  Globe2,
  Mic,
  QrCode,
  Radio,
  ShieldCheck,
  Sparkles,
  Volume2,
} from "lucide-react";
import { LanguageSwitcher } from "@/components/layout/language-switcher";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { marketingMessages } from "@/lib/i18n/messages/marketing";

export function HomePageContent() {
  const t = useDomainTranslator(marketingMessages);

  const capabilities = [
    {
      href: "/products/realtime-translation",
      icon: Radio,
      badge: t("home.cap.realtime.badge"),
      title: t("home.cap.realtime.title"),
      desc: t("home.cap.realtime.desc"),
    },
    {
      href: "/pricing",
      icon: Coins,
      badge: t("home.cap.pricing.badge"),
      title: t("home.cap.pricing.title"),
      desc: t("home.cap.pricing.desc"),
    },
    {
      href: "/products/transcripts-ai-summary",
      icon: FileText,
      badge: t("home.cap.transcripts.badge"),
      title: t("home.cap.transcripts.title"),
      desc: t("home.cap.transcripts.desc"),
    },
    {
      href: "/products/custom-vocabularies",
      icon: BookOpen,
      badge: t("home.cap.vocabularies.badge"),
      title: t("home.cap.vocabularies.title"),
      desc: t("home.cap.vocabularies.desc"),
    },
  ];

  const howItWorks = [
    {
      step: "01",
      icon: Mic,
      title: t("home.step1.title"),
      desc: t("home.step1.desc"),
    },
    {
      step: "02",
      icon: QrCode,
      title: t("home.step2.title"),
      desc: t("home.step2.desc"),
    },
    {
      step: "03",
      icon: Sparkles,
      title: t("home.step3.title"),
      desc: t("home.step3.desc"),
    },
  ];

  const planHighlights = [
    {
      name: "Free",
      price: t("home.plan.free.price"),
      credits: t("home.plan.free.credits"),
      note: t("home.plan.free.note"),
    },
    {
      name: "Pro",
      price: t("home.plan.pro.price"),
      credits: t("home.plan.pro.credits"),
      note: t("home.plan.pro.note"),
      popular: true,
    },
    {
      name: "Business",
      price: t("home.plan.business.price"),
      credits: t("home.plan.business.credits"),
      note: t("home.plan.business.note"),
    },
    {
      name: "Enterprise",
      price: t("home.plan.enterprise.price"),
      credits: t("home.plan.enterprise.credits"),
      note: t("home.plan.enterprise.note"),
    },
  ];

  return (
    <div className="flex-1 bg-slate-50/70">
      {/* Top Navigation */}
      <header className="sticky top-0 z-30 border-b border-border bg-card/95 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
          <Link href="/" className="inline-flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-indigo-700 text-white shadow-sm shadow-indigo-600/25">
              <AudioWaveform className="h-5 w-5" />
            </span>
            <span className="text-sm font-bold tracking-tight text-foreground">
              VoiceBridge AI
            </span>
          </Link>

          <div className="flex items-center gap-2">
            <LanguageSwitcher />
            <Link
              href="/login"
              className="rounded-lg px-3.5 py-2 text-xs font-semibold text-foreground transition-colors hover:bg-muted"
            >
              {t("home.nav.login")}
            </Link>
            <Link
              href="/register"
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white shadow-sm shadow-indigo-600/25 transition-colors hover:bg-indigo-700"
            >
              <span>{t("home.nav.tryFree")}</span>
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        </div>
      </header>

      <main>
        {/* Hero Section */}
        <section className="mx-auto max-w-7xl px-4 pb-16 pt-12 sm:px-6 sm:pt-16 lg:px-8">
          <div className="grid grid-cols-1 items-center gap-10 lg:grid-cols-12">
            <div className="space-y-6 lg:col-span-6">
              <div className="inline-flex items-center gap-2 rounded-full border border-emerald-500/25 bg-emerald-500/10 px-3.5 py-1.5 text-xs font-semibold text-emerald-700">
                <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-500" />
                <span>{t("home.hero.badge")}</span>
              </div>

              <h1 className="text-3xl font-extrabold tracking-tight text-foreground sm:text-5xl sm:leading-[1.12]">
                {t("home.hero.titlePrefix")}{" "}
                <span className="bg-gradient-to-r from-indigo-600 to-cyan-600 bg-clip-text text-transparent">
                  {t("home.hero.titleHighlight")}
                </span>
              </h1>

              <p className="max-w-xl text-sm leading-relaxed text-muted-foreground sm:text-base">
                {t("home.hero.subtitle")}
              </p>

              <div className="flex flex-wrap items-center gap-3 pt-1">
                <Link
                  href="/register"
                  className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-indigo-700 px-5 py-3 text-sm font-semibold text-white shadow-md shadow-indigo-600/25 transition-opacity hover:opacity-95"
                >
                  <span>{t("home.hero.ctaPrimary")}</span>
                  <ArrowRight className="h-4 w-4" />
                </Link>
                <Link
                  href="/pricing"
                  className="inline-flex items-center gap-2 rounded-xl border border-border bg-card px-5 py-3 text-sm font-semibold text-foreground shadow-sm transition-colors hover:bg-muted"
                >
                  <span>{t("home.hero.ctaPricing")}</span>
                </Link>
              </div>

              <div className="grid grid-cols-3 gap-4 border-t border-border/80 pt-6">
                <div>
                  <p className="text-xl font-bold text-foreground">
                    {t("home.hero.statLatencyValue")}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {t("home.hero.statLatencyLabel")}
                  </p>
                </div>
                <div>
                  <p className="text-xl font-bold text-foreground">
                    {t("home.hero.statListenersValue")}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {t("home.hero.statListenersLabel")}
                  </p>
                </div>
                <div>
                  <p className="text-xl font-bold text-foreground">
                    {t("home.hero.statLangsValue")}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {t("home.hero.statLangsLabel")}
                  </p>
                </div>
              </div>
            </div>

            {/* Interactive-looking Live Session Preview Card */}
            <div className="lg:col-span-6">
              <div className="rounded-2xl border border-border bg-card p-5 shadow-xl shadow-slate-900/5 sm:p-6">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-4">
                  <div className="flex items-center gap-2.5">
                    <span className="inline-flex h-2.5 w-2.5 animate-pulse rounded-full bg-rose-500" />
                    <span className="text-xs font-bold text-foreground">
                      {t("home.preview.liveTitle")}
                    </span>
                  </div>
                  <div className="flex items-center gap-2 text-[11px] font-semibold">
                    <span className="rounded-full bg-indigo-50 px-2.5 py-1 text-indigo-700">
                      {t("home.preview.listeners")}
                    </span>
                    <span className="rounded-full bg-emerald-50 px-2.5 py-1 text-emerald-700">
                      {t("home.preview.burnRate")}
                    </span>
                  </div>
                </div>

                <div className="mt-4 space-y-3">
                  <div className="rounded-xl border border-border/70 bg-slate-50/90 p-3.5">
                    <div className="flex items-center justify-between text-[11px] text-muted-foreground">
                      <span className="inline-flex items-center gap-1.5 font-semibold text-foreground">
                        <Mic className="h-3.5 w-3.5 text-emerald-600" />
                        {t("home.preview.speakerLabel")}
                      </span>
                      <span>{t("home.preview.vadStatus")}</span>
                    </div>
                    <p className="mt-1.5 text-xs leading-relaxed text-slate-700">
                      &ldquo;Our single-AZ Redis ring buffer guarantees zero dropped words
                      even during container rolling updates.&rdquo;
                    </p>
                  </div>

                  <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                    <div className="rounded-xl border border-indigo-200 bg-indigo-50/50 p-3.5">
                      <div className="flex items-center justify-between text-[11px]">
                        <span className="font-bold text-indigo-700">
                          {t("home.preview.viLang")}
                        </span>
                        <span className="inline-flex items-center gap-1 text-emerald-700">
                          <Volume2 className="h-3 w-3" /> Azure Neural
                        </span>
                      </div>
                      <p className="mt-1.5 text-xs font-medium leading-relaxed text-foreground">
                        {t("home.preview.viSample")}
                      </p>
                    </div>

                    <div className="rounded-xl border border-border bg-background p-3.5">
                      <div className="flex items-center justify-between text-[11px]">
                        <span className="font-bold text-foreground">
                          {t("home.preview.jaLang")}
                        </span>
                        <span className="inline-flex items-center gap-1 text-indigo-600">
                          <Volume2 className="h-3 w-3" /> Polly Neural
                        </span>
                      </div>
                      <p className="mt-1.5 text-xs font-medium leading-relaxed text-foreground">
                        シングルAZのRedisリングバッファにより、更新時も単語の欠落を防ぎます。
                      </p>
                    </div>
                  </div>
                </div>

                <div className="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-xl bg-muted/50 px-3.5 py-2.5 text-[11px] text-muted-foreground">
                  <span className="inline-flex items-center gap-1.5 font-medium text-foreground">
                    <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
                    {t("home.preview.footerNote")}
                  </span>
                  <Link
                    href="/products/realtime-translation"
                    className="font-semibold text-indigo-600 hover:underline"
                  >
                    {t("home.preview.demoLink")}
                  </Link>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Core Capabilities */}
        <section className="border-t border-border/80 bg-card/60 py-16">
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
            <div className="max-w-2xl space-y-2">
              <span className="text-xs font-bold uppercase tracking-wider text-indigo-600">
                {t("home.capabilities.eyebrow")}
              </span>
              <h2 className="text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
                {t("home.capabilities.title")}
              </h2>
            </div>

            <div className="mt-8 grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
              {capabilities.map((cap) => {
                const Icon = cap.icon;
                return (
                  <Link
                    key={cap.href}
                    href={cap.href}
                    className="group flex flex-col justify-between rounded-2xl border border-border bg-card p-5 shadow-sm transition-all hover:border-indigo-400 hover:shadow-md"
                  >
                    <div>
                      <div className="flex items-center justify-between">
                        <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600 transition-colors group-hover:bg-indigo-600 group-hover:text-white">
                          <Icon className="h-5 w-5" />
                        </span>
                        <span className="rounded-full bg-muted px-2.5 py-0.5 text-[10px] font-semibold text-muted-foreground">
                          {cap.badge}
                        </span>
                      </div>
                      <h3 className="mt-4 text-sm font-bold text-foreground">
                        {cap.title}
                      </h3>
                      <p className="mt-1.5 text-xs leading-relaxed text-muted-foreground">
                        {cap.desc}
                      </p>
                    </div>
                    <span className="mt-4 inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 group-hover:underline">
                      <span>{t("home.capabilities.learnMore")}</span>
                      <ArrowRight className="h-3.5 w-3.5" />
                    </span>
                  </Link>
                );
              })}
            </div>
          </div>
        </section>

        {/* How It Works */}
        <section className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:px-8">
          <div className="text-center">
            <span className="text-xs font-bold uppercase tracking-wider text-indigo-600">
              {t("home.howItWorks.eyebrow")}
            </span>
            <h2 className="mt-2 text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
              {t("home.howItWorks.title")}
            </h2>
          </div>

          <div className="mt-10 grid grid-cols-1 gap-6 md:grid-cols-3">
            {howItWorks.map((item) => {
              const Icon = item.icon;
              return (
                <div
                  key={item.step}
                  className="rounded-2xl border border-border bg-card p-6 shadow-sm"
                >
                  <div className="flex items-center justify-between">
                    <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
                      <Icon className="h-5 w-5" />
                    </span>
                    <span className="text-2xl font-extrabold text-slate-200">
                      {item.step}
                    </span>
                  </div>
                  <h3 className="mt-4 text-base font-bold text-foreground">
                    {item.title}
                  </h3>
                  <p className="mt-1.5 text-xs leading-relaxed text-muted-foreground">
                    {item.desc}
                  </p>
                </div>
              );
            })}
          </div>
        </section>

        {/* Quick Pricing Overview */}
        <section className="border-t border-border/80 bg-card/60 py-16">
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
              <div>
                <span className="text-xs font-bold uppercase tracking-wider text-indigo-600">
                  {t("home.pricing.eyebrow")}
                </span>
                <h2 className="mt-1 text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
                  {t("home.pricing.title")}
                </h2>
              </div>
              <Link
                href="/pricing"
                className="inline-flex items-center gap-1.5 text-xs font-bold text-indigo-600 hover:underline"
              >
                <span>{t("home.pricing.fullLink")}</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>

            <div className="mt-8 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {planHighlights.map((plan) => (
                <div
                  key={plan.name}
                  className={
                    plan.popular
                      ? "rounded-2xl border border-indigo-600 bg-card p-5 shadow-sm ring-1 ring-indigo-600/20"
                      : "rounded-2xl border border-border bg-card p-5 shadow-sm"
                  }
                >
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-bold text-foreground">
                      {plan.name}
                    </span>
                    {plan.popular && (
                      <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-bold text-indigo-700">
                        {t("home.pricing.popular")}
                      </span>
                    )}
                  </div>
                  <p className="mt-2 text-2xl font-bold text-foreground">
                    {plan.price}
                  </p>
                  <p className="mt-1 text-xs font-semibold text-indigo-600">
                    {plan.credits}
                  </p>
                  <p className="mt-2 inline-flex items-center gap-1.5 text-xs text-muted-foreground">
                    <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
                    <span>{plan.note}</span>
                  </p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Bottom CTA */}
        <section className="mx-auto max-w-7xl px-4 py-14 sm:px-6 lg:px-8">
          <div className="flex flex-col items-start justify-between gap-6 rounded-2xl bg-gradient-to-r from-indigo-600 to-indigo-700 p-8 text-white shadow-lg shadow-indigo-600/20 sm:flex-row sm:items-center">
            <div className="space-y-2">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/15 px-3 py-1 text-xs font-semibold">
                <Globe2 className="h-3.5 w-3.5" />
                <span>{t("home.cta.badge")}</span>
              </span>
              <h2 className="text-xl font-bold sm:text-2xl">
                {t("home.cta.title")}
              </h2>
              <p className="text-xs text-indigo-100">{t("home.cta.subtitle")}</p>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <Link
                href="/register"
                className="inline-flex items-center gap-2 rounded-xl bg-white px-5 py-3 text-xs font-bold text-indigo-700 shadow-sm transition-opacity hover:opacity-95"
              >
                <span>{t("home.cta.register")}</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
              <Link
                href="/dashboard"
                className="rounded-xl border border-white/30 bg-white/10 px-5 py-3 text-xs font-bold text-white transition-colors hover:bg-white/20"
              >
                {t("home.cta.dashboard")}
              </Link>
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}
