"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { Loader2 } from "lucide-react";
import { apiErrorMessage } from "@/lib/api-base";
import { roomsMessages } from "@/lib/i18n/messages/rooms";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { type RoomTranscriptSegment, getAllRoomTranscriptsAfter } from "@/lib/room-api";
import { formatSessionElapsed } from "@/lib/transcript-time";

interface TranscriptHistoryFeedProps {
  roomId?: string;
  /** Target languages of the room; each one is a separate translated view. */
  languages: string[];
  /** Optional session time (ms) to highlight and scroll into view (e.g. from AI summary). */
  focusTimeMs?: number | null;
  /** Optional custom loader (used by SCR-07 public share page); must be memoized by caller. */
  loadSegments?: (lang: string) => Promise<RoomTranscriptSegment[]>;
}

function findFocusSegmentId(
  segments: RoomTranscriptSegment[],
  focusTimeMs: number | null | undefined
): string | null {
  if (focusTimeMs === null || focusTimeMs === undefined) {
    return null;
  }
  let match: string | null = null;
  for (const segment of segments) {
    if (typeof segment.startTimeMs === "number" && segment.startTimeMs <= focusTimeMs) {
      match = segment.segmentId;
    }
  }
  return match ?? segments[0]?.segmentId ?? null;
}

function matchesQuery(segment: RoomTranscriptSegment, query: string): boolean {
  return (
    segment.sourceText.toLowerCase().includes(query) ||
    (segment.translatedText ?? "").toLowerCase().includes(query)
  );
}

/** Read-only full transcript of an ended room (SCR-05 tab 1), with language switch and search. */
export function TranscriptHistoryFeed({
  roomId = "",
  languages,
  focusTimeMs = null,
  loadSegments,
}: TranscriptHistoryFeedProps) {
  const t = useDomainTranslator(roomsMessages);
  const [lang, setLang] = useState(languages[0] ?? "");
  const [segments, setSegments] = useState<RoomTranscriptSegment[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const itemRefs = useRef<Record<string, HTMLLIElement | null>>({});
  const lastClearedJumpRef = useRef<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    setIsLoading(true);
    setErrorMessage(null);
    const fetcher = loadSegments
      ? loadSegments(lang)
      : getAllRoomTranscriptsAfter(roomId, { lang, afterSeq: 0 });
    fetcher
      .then((items) => {
        if (!cancelled) {
          setSegments(items.filter((item) => item.isFinal));
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setSegments([]);
          setErrorMessage(apiErrorMessage(error, t("transcript.loadError")));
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
  }, [roomId, lang, loadSegments, t]);

  const normalizedQuery = query.trim().toLowerCase();
  const focusedSegmentId = useMemo(
    () => findFocusSegmentId(segments, focusTimeMs),
    [segments, focusTimeMs]
  );

  // Clear active search filter once per jump if it would hide the jumped-to segment.
  useEffect(() => {
    if (focusTimeMs === null || focusTimeMs === undefined || !focusedSegmentId) {
      return;
    }
    if (lastClearedJumpRef.current === focusTimeMs) {
      return;
    }
    lastClearedJumpRef.current = focusTimeMs;
    const currentQuery = query.trim().toLowerCase();
    if (!currentQuery) {
      return;
    }
    const target = segments.find((s) => s.segmentId === focusedSegmentId);
    if (target && !matchesQuery(target, currentQuery)) {
      setQuery("");
    }
    // Intentionally omit `query` so subsequent user typing is never wiped.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusTimeMs, focusedSegmentId, segments]);

  useEffect(() => {
    if (isLoading || !focusedSegmentId) {
      return;
    }
    const el = itemRefs.current[focusedSegmentId];
    if (el && typeof el.scrollIntoView === "function") {
      el.scrollIntoView({ block: "center" });
    }
  }, [isLoading, focusedSegmentId, segments]);

  const visibleSegments = useMemo(
    () =>
      normalizedQuery
        ? segments.filter((segment) => matchesQuery(segment, normalizedQuery))
        : segments,
    [segments, normalizedQuery]
  );

  return (
    <section className="rounded-xl border border-border bg-background p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <h2 className="text-sm font-bold text-foreground">{t("transcript.fullTitle")}</h2>
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t("transcript.searchPlaceholder")}
            aria-label={t("transcript.searchAria")}
            className="h-9 rounded-lg border border-border bg-background px-3 text-xs text-foreground placeholder:text-muted-foreground/60 focus-visible:border-primary focus-visible:outline-none"
          />
          {languages.length > 1 && (
            <select
              value={lang}
              onChange={(e) => setLang(e.target.value)}
              aria-label={t("transcript.langLabel")}
              className="h-9 rounded-lg border border-border bg-background px-2.5 text-xs font-medium text-foreground focus-visible:border-primary focus-visible:outline-none"
            >
              {languages.map((code) => (
                <option key={code} value={code}>
                  {code}
                </option>
              ))}
            </select>
          )}
        </div>
      </div>

      <div className="mt-3">
        {isLoading ? (
          <p className="flex items-center gap-2 py-6 text-xs text-muted-foreground">
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
            {t("transcript.loading")}
          </p>
        ) : errorMessage ? (
          <p role="alert" className="py-6 text-xs font-medium text-destructive">
            {errorMessage}
          </p>
        ) : visibleSegments.length === 0 ? (
          <p className="py-6 text-xs text-muted-foreground">
            {segments.length === 0 ? t("transcript.empty") : t("transcript.noMatch")}
          </p>
        ) : (
          <ol className="divide-y divide-border/60">
            {visibleSegments.map((segment) => {
              const isFocused = focusedSegmentId === segment.segmentId;
              return (
                <li
                  key={segment.segmentId}
                  ref={(node) => {
                    itemRefs.current[segment.segmentId] = node;
                  }}
                  data-focused={isFocused ? "true" : undefined}
                  className={`grid gap-1 py-2.5 sm:grid-cols-[64px_1fr] ${
                    isFocused ? "rounded-md bg-indigo-50/70 px-2" : ""
                  }`}
                >
                  <span className="font-mono text-[11px] tabular-nums text-muted-foreground">
                    {formatSessionElapsed(segment.startTimeMs) ?? ""}
                  </span>
                  <div className="space-y-0.5">
                    <p className="text-xs text-muted-foreground">{segment.sourceText}</p>
                    {segment.translatedText && (
                      <p className="text-sm text-foreground">{segment.translatedText}</p>
                    )}
                  </div>
                </li>
              );
            })}
          </ol>
        )}
      </div>
    </section>
  );
}
