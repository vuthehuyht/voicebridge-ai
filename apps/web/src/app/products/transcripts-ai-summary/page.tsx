"use client";

import React, { useState } from "react";
import { CheckCircle2, Clock, Download, FileText, Sparkles } from "lucide-react";
import { ProductPageShell } from "@/components/products/product-page-shell";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { marketingMessages } from "@/lib/i18n/messages/marketing";
import { cn } from "@/lib/utils";

export default function TranscriptsAiSummaryProductPage() {
  const t = useDomainTranslator(marketingMessages);
  const [activeTab, setActiveTab] = useState<"transcript" | "summary">("summary");
  const [highlightedId, setHighlightedId] = useState<string | null>(null);

  const transcriptLines = [
    {
      id: "seg-1",
      time: "02:15",
      speaker: "Dr. Alex",
      source:
        "We adopted PostgreSQL 16 ACID transactions for our 3-bucket credit wallet.",
      vi: t("transcripts.line1.vi"),
    },
    {
      id: "seg-2",
      time: "08:40",
      speaker: "Dr. Alex",
      source:
        "Azure AI Speech in Singapore handles Vietnamese Neural TTS with under 5ms network overhead.",
      vi: t("transcripts.line2.vi"),
    },
    {
      id: "seg-3",
      time: "18:10",
      speaker: "Minh Tran",
      source:
        "Let us finalize the Enterprise rollout checklist and load-test 1,000 listeners next week.",
      vi: t("transcripts.line3.vi"),
    },
  ];

  const takeaways = [
    {
      segId: "seg-1",
      time: "02:15",
      topic: t("transcripts.takeaway1.topic"),
      detail: t("transcripts.takeaway1.detail"),
    },
    {
      segId: "seg-2",
      time: "08:40",
      topic: t("transcripts.takeaway2.topic"),
      detail: t("transcripts.takeaway2.detail"),
    },
    {
      segId: "seg-3",
      time: "18:10",
      topic: t("transcripts.takeaway3.topic"),
      detail: t("transcripts.takeaway3.detail"),
    },
  ];

  const exportFormats = [
    { ext: ".TXT / .MD", plan: "PRO+", desc: t("transcripts.fmt.txt.desc") },
    { ext: ".SRT / .VTT", plan: "BUSINESS+", desc: t("transcripts.fmt.srt.desc") },
    { ext: ".CSV", plan: "BUSINESS+", desc: t("transcripts.fmt.csv.desc") },
  ];

  const handleJumpToSegment = (segId: string) => {
    setHighlightedId(segId);
    setActiveTab("transcript");
  };

  return (
    <ProductPageShell
      badge={t("transcripts.badge")}
      title={t("transcripts.title")}
      subtitle={t("transcripts.subtitle")}
    >
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        {exportFormats.map((fmt) => (
          <div
            key={fmt.ext}
            className="flex items-start justify-between rounded-2xl border border-border bg-card p-5 shadow-sm"
          >
            <div>
              <p className="text-sm font-bold text-foreground">{fmt.ext}</p>
              <p className="mt-1 text-xs text-muted-foreground">{fmt.desc}</p>
            </div>
            <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-[10px] font-bold text-indigo-700">
              {fmt.plan}
            </span>
          </div>
        ))}
      </div>

      <div className="rounded-2xl border border-border bg-card p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
          <div className="inline-flex rounded-xl border border-border bg-muted/50 p-1">
            <button
              type="button"
              onClick={() => setActiveTab("summary")}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition-colors",
                activeTab === "summary"
                  ? "bg-card text-foreground shadow-sm"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              <Sparkles className="h-3.5 w-3.5 text-indigo-600" />
              <span>{t("transcripts.tab.summary")}</span>
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("transcript")}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition-colors",
                activeTab === "transcript"
                  ? "bg-card text-foreground shadow-sm"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              <FileText className="h-3.5 w-3.5 text-indigo-600" />
              <span>{t("transcripts.tab.transcript")}</span>
            </button>
          </div>

          <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/25 bg-emerald-500/10 px-3 py-1 text-[11px] font-semibold text-emerald-700">
            <Download className="h-3.5 w-3.5" />
            <span>{t("transcripts.cacheBadge")}</span>
          </span>
        </div>

        {activeTab === "summary" ? (
          <div className="mt-5 space-y-5">
            <div className="rounded-xl bg-indigo-50/60 p-4">
              <p className="text-xs font-bold uppercase tracking-wider text-indigo-700">
                {t("transcripts.summary.overviewLabel")}
              </p>
              <p className="mt-1.5 text-sm leading-relaxed text-foreground">
                {t("transcripts.summary.overviewBody")}
              </p>
            </div>

            <div className="space-y-2.5">
              <p className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                {t("transcripts.summary.takeawaysLabel")}
              </p>
              {takeaways.map((item) => (
                <div
                  key={item.segId}
                  className="flex flex-col gap-2 rounded-xl border border-border bg-background p-4 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div>
                    <p className="text-sm font-semibold text-foreground">{item.topic}</p>
                    <p className="mt-0.5 text-xs text-muted-foreground">{item.detail}</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleJumpToSegment(item.segId)}
                    className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-bold text-indigo-700 transition-colors hover:bg-indigo-100"
                  >
                    <Clock className="h-3.5 w-3.5" />
                    <span>{t("transcripts.summary.jumpButton", { time: item.time })}</span>
                  </button>
                </div>
              ))}
            </div>

            <div className="space-y-2">
              <p className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                {t("transcripts.summary.actionItemsLabel")}
              </p>
              <ul className="space-y-1.5 text-xs text-foreground">
                <li className="inline-flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                  <span>{t("transcripts.summary.actionItem1")}</span>
                </li>
              </ul>
            </div>
          </div>
        ) : (
          <div className="mt-5 space-y-3">
            {transcriptLines.map((line) => (
              <div
                key={line.id}
                className={cn(
                  "rounded-xl border p-4 transition-colors",
                  highlightedId === line.id
                    ? "border-indigo-500 bg-indigo-50/60"
                    : "border-border bg-background"
                )}
              >
                <div className="flex items-center justify-between text-[11px] text-muted-foreground">
                  <span className="font-semibold text-foreground">{line.speaker}</span>
                  <span>[{line.time}]</span>
                </div>
                <p className="mt-1 text-xs text-muted-foreground">{line.source}</p>
                <p className="mt-1 text-sm font-semibold text-foreground">{line.vi}</p>
              </div>
            ))}
          </div>
        )}
      </div>
    </ProductPageShell>
  );
}
