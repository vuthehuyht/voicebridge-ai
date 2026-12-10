"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { roomsMessages, type RoomsMessageKey } from "@/lib/i18n/messages/rooms";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { cn } from "@/lib/utils";

/**
 * One subtitle segment. Mirrors the `SUBTITLE_SEGMENT` payload of the realtime pipeline
 * (spec 04 §3.2); `translatedText === null` means the MT result has not arrived yet.
 */
export interface LiveTranscriptSegment {
  segmentId: string;
  seqStart: number;
  isFinal: boolean;
  speakerName?: string;
  sourceLang: string;
  sourceText: string;
  targetLang: string;
  translatedText: string | null;
  timestampLabel?: string;
  /** Recovered after the speaker reconnected; shown with an "added later" tag. */
  backfill?: boolean;
}

function BackfillTag({ label }: { label: string }) {
  return (
    <span
      data-testid="segment-backfill-tag"
      className="rounded-full bg-sky-100 px-2 py-0.5 text-[10px] font-bold text-sky-800"
    >
      {label}
    </span>
  );
}

export type TranscriptViewMode = "BILINGUAL" | "TARGET_ONLY";

interface LiveTranscriptFeedProps {
  segments: LiveTranscriptSegment[];
  sourceLang: string;
  targetLangs: string[];
  selectedLang: string;
  onSelectLang?: (lang: string) => void;
  roomStatus: string;
  className?: string;
}

const AUTO_SCROLL_THRESHOLD_PX = 48;

function emptyStateKey(roomStatus: string): RoomsMessageKey {
  switch (roomStatus) {
    case "IDLE":
      return "feed.emptyIdle";
    case "ACTIVE":
      return "feed.emptyActive";
    case "PAUSED":
      return "feed.emptyPaused";
    default:
      return "feed.emptyEnded";
  }
}

export function LiveTranscriptFeed({
  segments,
  sourceLang,
  targetLangs,
  selectedLang,
  onSelectLang,
  roomStatus,
  className,
}: LiveTranscriptFeedProps) {
  const t = useDomainTranslator(roomsMessages);
  const [viewMode, setViewMode] = useState<TranscriptViewMode>("BILINGUAL");
  const sourceScrollRef = useRef<HTMLDivElement | null>(null);
  const targetScrollRef = useRef<HTMLDivElement | null>(null);
  const stickSourceRef = useRef(true);
  const stickTargetRef = useRef(true);

  const visibleSegments = useMemo(() => {
    const translatedIds = new Set(
      segments.filter((segment) => segment.targetLang === selectedLang).map((s) => s.segmentId)
    );
    return segments
      .filter(
        (segment) =>
          segment.targetLang === selectedLang ||
          (!segment.targetLang && !translatedIds.has(segment.segmentId))
      )
      .sort((a, b) => a.seqStart - b.seqStart);
  }, [segments, selectedLang]);

  useEffect(() => {
    stickSourceRef.current = true;
    stickTargetRef.current = true;
  }, [selectedLang]);

  // Smart auto-scroll for both panes: follow new segments unless the user scrolled up.
  useEffect(() => {
    const srcEl = sourceScrollRef.current;
    if (srcEl && stickSourceRef.current) {
      srcEl.scrollTop = srcEl.scrollHeight;
    }
    const tgtEl = targetScrollRef.current;
    if (tgtEl && stickTargetRef.current) {
      tgtEl.scrollTop = tgtEl.scrollHeight;
    }
  }, [visibleSegments]);

  const handleSourceScroll = () => {
    const el = sourceScrollRef.current;
    if (!el) {
      return;
    }
    stickSourceRef.current =
      el.scrollHeight - el.scrollTop - el.clientHeight <= AUTO_SCROLL_THRESHOLD_PX;
  };

  const handleTargetScroll = () => {
    const el = targetScrollRef.current;
    if (!el) {
      return;
    }
    stickTargetRef.current =
      el.scrollHeight - el.scrollTop - el.clientHeight <= AUTO_SCROLL_THRESHOLD_PX;
  };

  const showSource = viewMode === "BILINGUAL";
  const emptyText = t(emptyStateKey(roomStatus));

  return (
    <section
      data-testid="live-transcript-feed"
      className={cn(
        "grid min-h-0 flex-1 gap-3 sm:gap-4",
        showSource ? "grid-cols-1 lg:grid-cols-2" : "grid-cols-1",
        className
      )}
    >
      {/* Left 50%: Source Language Pane */}
      {showSource && (
        <div
          data-testid="source-pane"
          className="flex min-h-[260px] flex-col overflow-hidden rounded-2xl border border-border bg-card shadow-sm lg:min-h-0"
        >
          <div className="flex shrink-0 items-center justify-between gap-2 border-b border-border bg-muted/30 px-4 py-2.5">
            <div className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-indigo-600" />
              <h2 className="text-sm font-bold text-foreground">{t("feed.sourceTitle")}</h2>
              <span className="rounded-md bg-indigo-100 px-2 py-0.5 font-mono text-[11px] font-bold uppercase text-indigo-700">
                {sourceLang}
              </span>
            </div>
            <span className="text-[11px] font-semibold text-muted-foreground">
              {roomStatus === "ACTIVE" ? t("feed.receiving") : roomStatus}
            </span>
          </div>

          <div
            ref={sourceScrollRef}
            role="log"
            aria-label={t("feed.sourceAria")}
            aria-live="polite"
            onScroll={handleSourceScroll}
            className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4"
          >
            {visibleSegments.length === 0 ? (
              <p
                data-testid="transcript-empty"
                className="flex h-full min-h-36 items-center justify-center text-center text-sm text-muted-foreground"
              >
                {emptyText}
              </p>
            ) : (
              visibleSegments.map((segment) => (
                <article
                  key={`src-${segment.segmentId}`}
                  data-testid="segment-source"
                  className={cn(
                    "rounded-xl border p-3.5 transition-colors",
                    segment.isFinal
                      ? "border-border bg-background"
                      : "border-amber-200 bg-amber-50/40"
                  )}
                >
                  <div className="mb-1 flex items-center justify-between gap-2 text-[11px]">
                    <span className="font-mono text-muted-foreground">
                      {[segment.speakerName, segment.timestampLabel].filter(Boolean).join(" · ") ||
                        segment.sourceLang ||
                        sourceLang}
                    </span>
                    <span className="flex items-center gap-1.5">
                      {segment.backfill && <BackfillTag label={t("feed.segmentBackfill")} />}
                      <span
                        className={cn(
                          "rounded-full px-2 py-0.5 text-[10px] font-bold",
                          segment.isFinal
                            ? "bg-emerald-100 text-emerald-700"
                            : "bg-amber-100 text-amber-800"
                        )}
                      >
                        {segment.isFinal ? t("feed.segmentFinal") : t("feed.segmentPartial")}
                      </span>
                    </span>
                  </div>
                  <p className="text-base leading-relaxed text-foreground">{segment.sourceText}</p>
                </article>
              ))
            )}
          </div>
        </div>
      )}

      {/* Right 50%: Target Language Pane */}
      <div
        data-testid="target-pane"
        className="flex min-h-[260px] flex-col overflow-hidden rounded-2xl border border-border bg-card shadow-sm lg:min-h-0"
      >
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-border bg-muted/30 px-4 py-2">
          <div className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 rounded-full bg-emerald-600" />
            <h2 className="text-sm font-bold text-foreground">{t("feed.targetTitle")}</h2>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div role="group" aria-label={t("feed.targetLangsAria")} className="flex flex-wrap gap-1.5">
              {targetLangs.map((lang) => (
                <button
                  key={lang}
                  type="button"
                  aria-pressed={lang === selectedLang}
                  disabled={!onSelectLang}
                  onClick={() => onSelectLang?.(lang)}
                  className={cn(
                    "rounded-full border px-2.5 py-1 text-[11px] font-semibold transition-colors disabled:cursor-default",
                    lang === selectedLang
                      ? "border-indigo-600 bg-indigo-600 text-white"
                      : "border-border bg-background text-foreground hover:bg-muted"
                  )}
                >
                  {lang}
                </button>
              ))}
            </div>
            <button
              type="button"
              onClick={() => setViewMode(showSource ? "TARGET_ONLY" : "BILINGUAL")}
              className="rounded-lg border border-border bg-background px-2.5 py-1 text-[11px] font-semibold text-foreground hover:bg-muted"
            >
              {showSource ? t("feed.viewTargetOnly") : t("feed.viewBilingual")}
            </button>
          </div>
        </div>

        <div
          ref={targetScrollRef}
          role="log"
          aria-label={t("feed.targetAria")}
          aria-live="polite"
          onScroll={handleTargetScroll}
          className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4"
        >
          {visibleSegments.length === 0 ? (
            <p
              data-testid={showSource ? undefined : "transcript-empty"}
              className="flex h-full min-h-36 items-center justify-center text-center text-sm text-muted-foreground"
            >
              {emptyText}
            </p>
          ) : (
            visibleSegments.map((segment) => (
              <article
                key={`tgt-${segment.segmentId}`}
                data-testid="segment-target"
                className={cn(
                  "rounded-xl border p-3.5 transition-colors",
                  segment.isFinal
                    ? "border-border bg-background"
                    : "border-indigo-200 bg-indigo-50/30"
                )}
              >
                <div className="mb-1 flex items-center justify-between gap-2 text-[11px]">
                  <span className="font-mono text-muted-foreground">
                    {segment.timestampLabel || "—"}
                  </span>
                  <span className="flex items-center gap-1.5">
                    {segment.backfill && <BackfillTag label={t("feed.segmentBackfill")} />}
                    <span className="font-mono font-bold text-emerald-700">
                      {segment.targetLang}
                    </span>
                  </span>
                </div>
                {segment.translatedText === null ? (
                  <p className="text-base italic leading-relaxed text-muted-foreground">
                    {t("feed.translating")}
                  </p>
                ) : (
                  <p className="text-base font-medium leading-relaxed text-foreground">
                    {segment.translatedText}
                  </p>
                )}
              </article>
            ))
          )}
        </div>
      </div>
    </section>
  );
}
