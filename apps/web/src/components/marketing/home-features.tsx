"use client";

import React from "react";
import { ArrowLeftRight, FileText, Headphones, MessageSquareText, QrCode, Sparkles, type LucideIcon } from "lucide-react";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { homeMessages, type HomeMessageKey } from "@/lib/i18n/messages/home";
import { SectionHeading } from "./section-heading";

const CARDS: ReadonlyArray<{
  key: "subtitles" | "voice" | "qr" | "twoWay";
  icon: LucideIcon;
  tone: string;
  comingSoon?: boolean;
}> = [
  { key: "subtitles", icon: MessageSquareText, tone: "bg-indigo-50 text-indigo-600" },
  { key: "voice", icon: Headphones, tone: "bg-cyan-50 text-cyan-600" },
  { key: "qr", icon: QrCode, tone: "bg-violet-50 text-violet-600" },
  // Guests cannot send audio yet (ingest accepts only the Host), so two-way is not live.
  { key: "twoWay", icon: ArrowLeftRight, tone: "bg-orange-50 text-orange-600", comingSoon: true },
];

const SAMPLE_KEYS: HomeMessageKey[] = [
  "features.transcript.sample1",
  "features.transcript.sample2",
  "features.transcript.sample3",
];

const EXPORT_FORMATS = ["TXT", "SRT", "VTT", "CSV", "MD"];

const CARD_CLASS =
  "rounded-[22px] border border-border bg-card p-7 transition hover:-translate-y-0.5 hover:shadow-xl hover:shadow-slate-900/10";

export function HomeFeatures() {
  const t = useDomainTranslator(homeMessages);

  return (
    <section id="feat" className="scroll-mt-20 bg-slate-50 py-20 sm:py-28">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <SectionHeading
          eyebrow={t("features.eyebrow")}
          title={t("features.title")}
          lead={t("features.lead")}
        />
        <div className="mt-14 grid grid-cols-1 gap-5 md:grid-cols-2 lg:grid-cols-3">
          {CARDS.map(({ key, icon: Icon, tone, comingSoon }) => (
            <div key={key} className={CARD_CLASS}>
              <div className="mb-5 flex items-start justify-between gap-3">
                <span className={`flex h-12 w-12 items-center justify-center rounded-2xl ${tone}`}>
                  <Icon className="h-6 w-6" />
                </span>
                {comingSoon ? (
                  <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-600">
                    {t("features.comingSoon")}
                  </span>
                ) : null}
              </div>
              <h3 className="text-lg font-bold tracking-tight text-foreground">{t(`features.${key}.title`)}</h3>
              <p className="mt-2 text-[15px] leading-relaxed text-muted-foreground">{t(`features.${key}.desc`)}</p>
            </div>
          ))}
          <div className={`${CARD_CLASS} grid grid-cols-1 items-center gap-7 md:col-span-2 lg:grid-cols-2`}>
            <div>
              <span className="mb-5 flex h-12 w-12 items-center justify-center rounded-2xl bg-emerald-50 text-emerald-600">
                <FileText className="h-6 w-6" />
              </span>
              <h3 className="text-lg font-bold tracking-tight text-foreground">{t("features.transcript.title")}</h3>
              <p className="mt-2 text-[15px] leading-relaxed text-muted-foreground">{t("features.transcript.desc")}</p>
            </div>
            <div className="rounded-2xl bg-slate-50 p-5 text-[13px] leading-relaxed">
              <p className="mb-2 inline-flex items-center gap-1.5 font-semibold text-indigo-600">
                <Sparkles className="h-3.5 w-3.5" />
                {t("features.transcript.sampleTitle")}
              </p>
              <ul className="list-disc space-y-1 pl-5 text-slate-700">
                {SAMPLE_KEYS.map((key) => (
                  <li key={key}>{t(key)}</li>
                ))}
              </ul>
              <div className="mt-3 flex flex-wrap items-center gap-1.5">
                {EXPORT_FORMATS.map((format) => (
                  <span key={format} className="rounded-md border border-border bg-white px-2 py-0.5 text-[11px] font-bold text-slate-600">
                    {format}
                  </span>
                ))}
                <span className="text-[11px] text-muted-foreground">{t("features.transcript.formatsNote")}</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
