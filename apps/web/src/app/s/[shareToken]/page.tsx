"use client";

import React, { useCallback, useEffect, useState } from "react";
import { usePathname } from "next/navigation";
import { Clock, Loader2, ShieldCheck } from "lucide-react";
import { SummaryReadyView } from "@/components/rooms/ai-summary-panel";
import { TranscriptDownloadPanel } from "@/components/rooms/transcript-download-panel";
import { TranscriptHistoryFeed } from "@/components/rooms/transcript-history-feed";
import { ApiError, apiErrorMessage } from "@/lib/api-base";
import { ERROR_CODES } from "@/lib/errors/error-codes";
import { roomsMessages } from "@/lib/i18n/messages/rooms";
import { useDomainTranslator, useI18n } from "@/lib/i18n/provider";
import { type RoomSummary, type TranscriptExportFormat } from "@/lib/room-api";
import { pathSegmentAt } from "@/lib/route-segment";
import {
  type SharedTranscriptMeta,
  getAllSharedTranscripts,
  getSharedDownloadUrl,
  getSharedSummary,
  getSharedTranscriptMeta,
} from "@/lib/share-link-api";
import { formatSessionElapsed } from "@/lib/transcript-time";

function feedLanguages(meta: SharedTranscriptMeta): string[] {
  return meta.targetLangs.length > 0 ? meta.targetLangs : [meta.sourceLang];
}

function downloadLanguages(meta: SharedTranscriptMeta): string[] {
  return Array.from(new Set([...meta.targetLangs, meta.sourceLang]));
}

/** SCR-07 public read-only shared transcript & cached AI summary page (/s/[shareToken]). */
export default function SharedTranscriptPage() {
  const t = useDomainTranslator(roomsMessages);
  const { locale } = useI18n();
  const dateLocale = locale === "en" ? "en-US" : "vi-VN";
  const shareToken = pathSegmentAt(usePathname(), 1);

  const [meta, setMeta] = useState<SharedTranscriptMeta | null>(null);
  const [summary, setSummary] = useState<RoomSummary | null>(null);
  const [summaryLang, setSummaryLang] = useState("");
  const [activeTab, setActiveTab] = useState<"transcript" | "summary">("transcript");
  const [focusTimeMs, setFocusTimeMs] = useState<number | null>(null);

  const [isLoading, setIsLoading] = useState(true);
  const [isNotFound, setIsNotFound] = useState(false);
  const [isRateLimited, setIsRateLimited] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isSummaryLoading, setIsSummaryLoading] = useState(false);
  const [summaryError, setSummaryError] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);

  useEffect(() => {
    setMeta(null);
    setSummary(null);
    setSummaryLang("");
    setSummaryError(null);
    if (!shareToken) {
      setIsNotFound(true);
      setIsLoading(false);
      return;
    }
    let cancelled = false;
    setIsLoading(true);
    setIsNotFound(false);
    setIsRateLimited(false);
    setErrorMessage(null);

    getSharedTranscriptMeta(shareToken)
      .then((data) => {
        if (!cancelled) {
          setMeta(data);
        }
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        if (
          error instanceof ApiError &&
          (error.status === 404 || error.code === ERROR_CODES.SHARE_LINK_NOT_FOUND)
        ) {
          setIsNotFound(true);
          return;
        }
        if (
          error instanceof ApiError &&
          (error.status === 429 ||
            error.code === ERROR_CODES.SHARE_LINK_RATE_LIMITED ||
            error.code === ERROR_CODES.RATE_LIMIT_EXCEEDED)
        ) {
          setIsRateLimited(true);
        }
        setErrorMessage(apiErrorMessage(error, t("share.pageLoadError")));
      })
      .finally(() => {
        if (!cancelled) {
          setIsLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [shareToken, reloadNonce, t]);

  useEffect(() => {
    if (!shareToken || !meta?.includeSummary || !meta.summaryAvailable) {
      setIsSummaryLoading(false);
      setSummaryError(null);
      return;
    }
    let cancelled = false;
    setIsSummaryLoading(true);
    setSummaryError(null);
    getSharedSummary(shareToken)
      .then((doc) => {
        if (cancelled) return;
        setSummary(doc);
        const langs = Object.keys(doc.summariesByLang);
        setSummaryLang((prev) => (prev && langs.includes(prev) ? prev : langs[0] ?? ""));
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setSummaryError(apiErrorMessage(error, t("summary.loadError")));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setIsSummaryLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [shareToken, meta?.includeSummary, meta?.summaryAvailable, t]);

  const loadSegments = useCallback(
    (lang: string) => getAllSharedTranscripts(shareToken, lang),
    [shareToken]
  );

  const requestDownloadUrl = useCallback(
    (format: TranscriptExportFormat, lang: string | null) =>
      getSharedDownloadUrl(shareToken, { format, lang }),
    [shareToken]
  );

  const handleJumpTo = useCallback((timeMs: number) => {
    setFocusTimeMs(timeMs);
    setActiveTab("transcript");
  }, []);

  if (isLoading) {
    return (
      <main className="mx-auto flex min-h-[60vh] max-w-4xl items-center justify-center p-6">
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin" />
          <span>{t("share.pageLoading")}</span>
        </div>
      </main>
    );
  }

  if (isNotFound) {
    return (
      <main className="mx-auto flex min-h-[60vh] max-w-lg flex-col items-center justify-center p-6 text-center">
        <h1 className="text-lg font-bold text-foreground">{t("share.pageNotFoundTitle")}</h1>
        <p className="mt-2 text-sm text-muted-foreground">{t("share.pageNotFoundDesc")}</p>
      </main>
    );
  }

  if (isRateLimited || !meta) {
    return (
      <main className="mx-auto flex min-h-[60vh] max-w-lg flex-col items-center justify-center p-6 text-center">
        <h1 className="text-lg font-bold text-foreground">
          {isRateLimited ? t("share.pageRateLimitedTitle") : t("share.pageLoadError")}
        </h1>
        {errorMessage && (
          <p role="alert" className="mt-2 text-sm text-destructive">
            {errorMessage}
          </p>
        )}
        <button
          type="button"
          onClick={() => setReloadNonce((n) => n + 1)}
          className="mt-4 h-9 rounded-lg bg-indigo-600 px-4 text-xs font-semibold text-white hover:bg-indigo-700"
        >
          {t("share.pageRetryButton")}
        </button>
      </main>
    );
  }

  const showSummaryTab = meta.includeSummary && meta.summaryAvailable;
  const summaryLangs = summary ? Object.keys(summary.summariesByLang) : [];
  const activeSummary = summary && summaryLang ? summary.summariesByLang[summaryLang] : undefined;

  return (
    <main className="mx-auto max-w-4xl space-y-4 p-4 sm:p-6">
      <div className="flex items-center gap-2 rounded-xl border border-indigo-200 bg-indigo-50/70 px-4 py-2.5 text-xs text-indigo-900 dark:border-indigo-900 dark:bg-indigo-950/30 dark:text-indigo-200">
        <ShieldCheck className="h-4 w-4 shrink-0" />
        <span>{t("share.pagePrivacyBanner")}</span>
      </div>

      <header className="rounded-xl border border-border bg-card p-4">
        <p className="text-[11px] font-bold uppercase tracking-wider text-indigo-600">
          {t("share.pageBadge")}
        </p>
        <h1 className="mt-1 text-xl font-bold text-foreground">{meta.roomTitle}</h1>
        <dl className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
          {meta.endedAt && (
            <div className="flex gap-1">
              <dt>{t("transcript.metaEnded")}:</dt>
              <dd className="font-semibold text-foreground">
                {new Date(meta.endedAt).toLocaleString(dateLocale)}
              </dd>
            </div>
          )}
          <div className="flex gap-1">
            <dt>{t("transcript.metaDuration")}:</dt>
            <dd className="font-semibold tabular-nums text-foreground">
              {formatSessionElapsed(meta.totalDurationSec * 1000)}
            </dd>
          </div>
          <div className="flex items-center gap-1">
            <Clock className="h-3.5 w-3.5" />
            <dt>{t("share.pageExpires")}:</dt>
            <dd className="font-semibold text-foreground">
              {new Date(meta.linkExpiresAt).toLocaleString(dateLocale)}
            </dd>
          </div>
        </dl>
      </header>

      {showSummaryTab && (
        <div role="tablist" className="flex gap-1 border-b border-border">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "transcript"}
            onClick={() => setActiveTab("transcript")}
            className={`border-b-2 px-3 py-2 text-xs font-semibold transition-colors ${
              activeTab === "transcript"
                ? "border-indigo-600 text-indigo-600"
                : "border-transparent text-muted-foreground hover:text-foreground"
            }`}
          >
            {t("history.tab.transcript")}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "summary"}
            onClick={() => setActiveTab("summary")}
            className={`border-b-2 px-3 py-2 text-xs font-semibold transition-colors ${
              activeTab === "summary"
                ? "border-indigo-600 text-indigo-600"
                : "border-transparent text-muted-foreground hover:text-foreground"
            }`}
          >
            {t("history.tab.summary")}
          </button>
        </div>
      )}

      {activeTab === "transcript" || !showSummaryTab ? (
        <div className="space-y-4">
          {meta.exportStatus === "PENDING" && (
            <p
              role="status"
              className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs font-medium text-amber-900 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-200"
            >
              {t("share.pagePendingNotice")}
            </p>
          )}

          {meta.allowDownload &&
            meta.exportStatus === "READY" &&
            meta.exportFormats.length > 0 && (
              <TranscriptDownloadPanel
                languages={downloadLanguages(meta)}
                allowedFormats={meta.exportFormats}
                requestDownloadUrl={requestDownloadUrl}
              />
            )}

          <TranscriptHistoryFeed
            languages={feedLanguages(meta)}
            focusTimeMs={focusTimeMs}
            loadSegments={loadSegments}
          />
        </div>
      ) : isSummaryLoading ? (
        <div className="flex items-center gap-2 rounded-xl border border-border bg-background p-4 text-xs text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin" />
          <span>{t("share.pageLoading")}</span>
        </div>
      ) : summaryError ? (
        <p role="alert" className="rounded-xl border border-border bg-background p-4 text-xs font-medium text-destructive">
          {summaryError}
        </p>
      ) : activeSummary ? (
        <SummaryReadyView
          roomTitle={meta.roomTitle}
          langs={summaryLangs}
          activeLang={summaryLang}
          activeSummary={activeSummary}
          onSelectLang={setSummaryLang}
          onJumpTo={handleJumpTo}
          allowDownload={meta.allowDownload}
          downloadFilename={`summary-shared-${summaryLang}.md`}
        />
      ) : null}
    </main>
  );
}
