"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Download, Loader2, Sparkles } from "lucide-react";
import { ApiError, apiErrorMessage } from "@/lib/api-base";
import { saveBlobAs } from "@/lib/download";
import { ERROR_CODES } from "@/lib/errors/error-codes";
import { roomsMessages } from "@/lib/i18n/messages/rooms";
import { useDomainTranslator } from "@/lib/i18n/provider";
import type { AiSummaryLevel } from "@/lib/plan-api";
import { aiSummaryPriceFor } from "@/lib/plan-display";
import {
  type LanguageSummary,
  type RoomSummary,
  type SummaryStatus,
  generateRoomSummary,
  getRoomSummary,
} from "@/lib/room-api";
import { renderSummaryMarkdown } from "@/lib/summary-markdown";
import { parseSessionClock } from "@/lib/transcript-time";

interface AiSummaryPanelProps {
  roomId: string;
  roomTitle: string;
  summaryStatus: SummaryStatus;
  transcriptReady: boolean;
  aiSummaryLevel: AiSummaryLevel | undefined;
  onStatusChange: (status: SummaryStatus) => void;
  onJumpTo: (timeMs: number) => void;
}

export interface SummaryReadyViewProps {
  roomId?: string;
  roomTitle: string;
  langs: string[];
  activeLang: string;
  activeSummary: LanguageSummary;
  onSelectLang: (lang: string) => void;
  onJumpTo: (timeMs: number) => void;
  allowDownload?: boolean;
  downloadFilename?: string;
}

export function SummaryReadyView({
  roomId = "shared",
  roomTitle,
  langs,
  activeLang,
  activeSummary,
  onSelectLang,
  onJumpTo,
  allowDownload = true,
  downloadFilename,
}: SummaryReadyViewProps) {
  const t = useDomainTranslator(roomsMessages);
  return (
    <section className="space-y-4 rounded-xl border border-border bg-background p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-bold text-foreground">{t("summary.title")}</h2>
        <div className="flex items-center gap-2">
          {langs.length > 1 && (
            <select
              value={activeLang}
              onChange={(e) => onSelectLang(e.target.value)}
              aria-label={t("summary.langLabel")}
              className="h-9 rounded-lg border border-border bg-background px-2.5 text-xs font-medium text-foreground focus-visible:border-primary focus-visible:outline-none"
            >
              {langs.map((code) => (
                <option key={code} value={code}>
                  {code}
                </option>
              ))}
            </select>
          )}
          {allowDownload && (
            <button
              type="button"
              onClick={() => {
                const md = renderSummaryMarkdown(activeSummary, roomTitle);
                saveBlobAs(
                  new Blob([md], { type: "text/markdown" }),
                  downloadFilename ?? `summary-${roomId}-${activeLang}.md`
                );
              }}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-border bg-background px-3 text-xs font-semibold text-foreground hover:bg-muted"
            >
              <Download className="h-3.5 w-3.5" />
              <span>{t("summary.downloadMd")}</span>
            </button>
          )}
        </div>
      </div>

      <div className="space-y-1.5">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
          {t("summary.overviewTitle")}
        </h3>
        <p className="text-sm leading-relaxed text-foreground">{activeSummary.overview}</p>
      </div>

      {activeSummary.keyTakeaways.length > 0 && (
        <div className="space-y-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            {t("summary.takeawaysTitle")}
          </h3>
          <ul className="space-y-2">
            {activeSummary.keyTakeaways.map((item, idx) => {
              const timeMs = parseSessionClock(item.timestamp);
              return (
                <li
                  key={`${item.timestamp}-${idx}`}
                  className="rounded-lg border border-border/70 p-3"
                >
                  {timeMs !== null ? (
                    <button
                      type="button"
                      title={t("summary.jumpAria", { time: item.timestamp })}
                      onClick={() => onJumpTo(timeMs)}
                      className="text-left text-xs font-semibold text-indigo-600 hover:underline"
                    >
                      [{item.timestamp}] {item.topic}
                    </button>
                  ) : (
                    <p className="text-xs font-semibold text-foreground">
                      [{item.timestamp}] {item.topic}
                    </p>
                  )}
                  <p className="mt-1 text-xs text-muted-foreground">{item.summary}</p>
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {activeSummary.actionItems.length > 0 && (
        <div className="space-y-1.5">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            {t("summary.actionItemsTitle")}
          </h3>
          <ul className="list-disc space-y-1 pl-5 text-sm text-foreground">
            {activeSummary.actionItems.map((action, idx) => (
              <li key={idx}>{action}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

interface SummaryActionStateProps {
  summaryStatus: SummaryStatus;
  transcriptReady: boolean;
  aiSummaryLevel: AiSummaryLevel | undefined;
  isGenerating: boolean;
  errorMessage: string | null;
  onGenerate: () => void;
}

function SummaryActionState({
  summaryStatus,
  transcriptReady,
  aiSummaryLevel,
  isGenerating,
  errorMessage,
  onGenerate,
}: SummaryActionStateProps) {
  const t = useDomainTranslator(roomsMessages);
  const price = aiSummaryLevel ? aiSummaryPriceFor(aiSummaryLevel) : null;

  return (
    <section className="space-y-3 rounded-xl border border-border bg-background p-4">
      <h2 className="text-sm font-bold text-foreground">{t("summary.title")}</h2>

      {summaryStatus === "FAILED" && (
        <p className="text-xs font-medium text-amber-700">{t("summary.failedHint")}</p>
      )}

      {errorMessage && (
        <p role="alert" className="text-xs font-medium text-destructive">
          {errorMessage}
        </p>
      )}

      {aiSummaryLevel === undefined && (
        <p className="flex items-center gap-2 text-xs text-muted-foreground">
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
          <span>{t("transcript.loading")}</span>
        </p>
      )}

      {aiSummaryLevel !== undefined && price === null && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border/70 bg-muted/30 p-3 text-xs">
          <span className="text-muted-foreground">{t("summary.upgradeHint")}</span>
          <Link href="/dashboard/billing" className="font-semibold text-indigo-600 hover:underline">
            {t("summary.upgradeLink")}
          </Link>
        </div>
      )}

      {aiSummaryLevel !== undefined && price !== null && !transcriptReady && (
        <p className="text-xs text-muted-foreground">{t("summary.waitingTranscript")}</p>
      )}

      {aiSummaryLevel !== undefined && price !== null && transcriptReady && (
        <button
          type="button"
          disabled={isGenerating}
          onClick={onGenerate}
          className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-indigo-600 px-4 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
        >
          {isGenerating ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <Sparkles className="h-3.5 w-3.5" />
          )}
          <span>{t("summary.generateButton", { price })}</span>
        </button>
      )}
    </section>
  );
}

/** On-demand AI Meeting Summary panel for SCR-05 Tab 2 (FR-407). */
export function AiSummaryPanel({
  roomId,
  roomTitle,
  summaryStatus,
  transcriptReady,
  aiSummaryLevel,
  onStatusChange,
  onJumpTo,
}: AiSummaryPanelProps) {
  const t = useDomainTranslator(roomsMessages);
  const [summary, setSummary] = useState<RoomSummary | null>(null);
  const [selectedLang, setSelectedLang] = useState<string>("");
  const [isLoading, setIsLoading] = useState(false);
  const [isGenerating, setIsGenerating] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const generatedRoomRef = useRef<string | null>(null);

  useEffect(() => {
    if (summaryStatus !== "READY") {
      setSummary(null);
      generatedRoomRef.current = null;
      return;
    }
    if (generatedRoomRef.current === roomId) {
      generatedRoomRef.current = null;
      return;
    }
    let cancelled = false;
    setIsLoading(true);
    setErrorMessage(null);
    getRoomSummary(roomId)
      .then((doc) => {
        if (cancelled) {
          return;
        }
        setSummary(doc);
        const langs = Object.keys(doc.summariesByLang);
        setSelectedLang((prev) => (prev && langs.includes(prev) ? prev : (langs[0] ?? "")));
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setErrorMessage(apiErrorMessage(error, t("summary.loadError")));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setIsLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [roomId, summaryStatus, t]);

  async function handleGenerate() {
    setIsGenerating(true);
    setErrorMessage(null);
    try {
      const doc = await generateRoomSummary(roomId);
      generatedRoomRef.current = roomId;
      setSummary(doc);
      const langs = Object.keys(doc.summariesByLang);
      setSelectedLang(langs[0] ?? "");
      onStatusChange("READY");
    } catch (error: unknown) {
      if (error instanceof ApiError && error.code === ERROR_CODES.SUMMARY_IN_PROGRESS) {
        onStatusChange("PROCESSING");
        return;
      }
      setErrorMessage(apiErrorMessage(error, t("summary.generateError")));
    } finally {
      setIsGenerating(false);
    }
  }

  if (summaryStatus === "DELETED") {
    return (
      <section className="rounded-xl border border-border bg-background p-4">
        <p className="text-xs text-muted-foreground">{t("summary.deletedHint")}</p>
      </section>
    );
  }

  if (summaryStatus === "PROCESSING") {
    return (
      <section className="rounded-xl border border-border bg-background p-4">
        <p className="flex items-center gap-2 text-xs text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin" />
          <span>{t("summary.generating")}</span>
        </p>
      </section>
    );
  }

  const activeSummaryDoc = summary && summary.roomId === roomId ? summary : null;
  if (summaryStatus === "READY" || activeSummaryDoc !== null) {
    if (isLoading && !activeSummaryDoc) {
      return (
        <section className="rounded-xl border border-border bg-background p-4">
          <p className="flex items-center gap-2 text-xs text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" />
            <span>{t("transcript.loading")}</span>
          </p>
        </section>
      );
    }
    if (errorMessage && !activeSummaryDoc) {
      return (
        <section className="rounded-xl border border-border bg-background p-4">
          <p role="alert" className="text-xs font-medium text-destructive">
            {errorMessage}
          </p>
        </section>
      );
    }
    if (!activeSummaryDoc) {
      return null;
    }

    const langs = Object.keys(activeSummaryDoc.summariesByLang);
    const activeLang = langs.includes(selectedLang) ? selectedLang : (langs[0] ?? "");
    const activeSummary = activeLang ? activeSummaryDoc.summariesByLang[activeLang] : undefined;
    if (!activeSummary) {
      return null;
    }

    return (
      <SummaryReadyView
        roomId={roomId}
        roomTitle={roomTitle}
        langs={langs}
        activeLang={activeLang}
        activeSummary={activeSummary}
        onSelectLang={setSelectedLang}
        onJumpTo={onJumpTo}
      />
    );
  }

  return (
    <SummaryActionState
      summaryStatus={summaryStatus}
      transcriptReady={transcriptReady}
      aiSummaryLevel={aiSummaryLevel}
      isGenerating={isGenerating}
      errorMessage={errorMessage}
      onGenerate={handleGenerate}
    />
  );
}
