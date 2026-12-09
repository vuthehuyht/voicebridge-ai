"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { ArrowLeft, Loader2, Share2, Trash2 } from "lucide-react";
import { AiSummaryPanel } from "@/components/rooms/ai-summary-panel";
import { DeleteTranscriptDialog } from "@/components/rooms/delete-transcript-dialog";
import { SessionAnalyticsPanel } from "@/components/rooms/session-analytics-panel";
import { ShareTranscriptDialog } from "@/components/rooms/share-transcript-dialog";
import { TranscriptDownloadPanel } from "@/components/rooms/transcript-download-panel";
import { TranscriptHistoryFeed } from "@/components/rooms/transcript-history-feed";
import {
  TranscriptStatusBadge,
  TranscriptStatusNotice,
} from "@/components/rooms/transcript-status-notice";
import { usePendingTranscriptPoll } from "@/components/rooms/use-pending-transcript-poll";
import { apiErrorMessage } from "@/lib/api-base";
import { roomsMessages } from "@/lib/i18n/messages/rooms";
import { useDomainTranslator, useI18n } from "@/lib/i18n/provider";
import type { AiSummaryLevel } from "@/lib/plan-api";
import {
  type RoomItem,
  type SummaryStatus,
  type TranscriptStatus,
  getRoom,
  transcriptExportLanguages,
} from "@/lib/room-api";
import { pathSegmentAt } from "@/lib/route-segment";
import { formatSessionElapsed } from "@/lib/transcript-time";
import { getMe } from "@/lib/user-api";
import { formatCredits, parseDecimalNumber } from "@/lib/utils";

/** Statuses whose sentences can still be read (Redis log while PENDING, S3 once READY). */
const READABLE_STATUSES: readonly TranscriptStatus[] = ["PENDING", "READY"];
/** DELETE answers 404 when nothing was ever exported and is a no-op once deleted. */
const DELETABLE_STATUSES: readonly TranscriptStatus[] = ["PENDING", "READY", "FAILED"];

/** The feed shows `sourceText` on every line, so it only switches between target languages. */
function feedLanguages(room: RoomItem): string[] {
  return room.targetLangs.length > 0 ? room.targetLangs : [room.sourceLang];
}

/** SCR-05 history screen: full transcript, downloads and FR-107 deletion for one ended room. */
export default function RoomHistoryPage() {
  const t = useDomainTranslator(roomsMessages);
  const { locale } = useI18n();
  const roomId = pathSegmentAt(usePathname(), 2);
  const [room, setRoom] = useState<RoomItem | null>(null);
  const [planFormats, setPlanFormats] = useState<string[] | undefined>(undefined);
  const [aiSummaryLevel, setAiSummaryLevel] = useState<AiSummaryLevel | undefined>(undefined);
  const [canAllowShareDownload, setCanAllowShareDownload] = useState(false);
  const [activeTab, setActiveTab] = useState<"transcript" | "summary" | "analytics">("transcript");
  const [focusTimeMs, setFocusTimeMs] = useState<number | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isDeleteOpen, setIsDeleteOpen] = useState(false);
  const [isShareOpen, setIsShareOpen] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);

  useEffect(() => {
    if (!roomId) {
      return;
    }
    let cancelled = false;
    setIsLoading(true);
    setErrorMessage(null);
    getRoom(roomId)
      .then((data) => {
        if (!cancelled) {
          setRoom(data);
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setErrorMessage(apiErrorMessage(error, t("studio.loadError")));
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
  }, [roomId, reloadNonce, t]);

  useEffect(() => {
    // Only marks locked buttons; a failure leaves every format unlocked and the server decides.
    getMe()
      .then((me) => {
        setPlanFormats(me.entitlements?.exportFormats);
        setAiSummaryLevel(me.entitlements?.aiSummaryLevel ?? "NONE");
        setCanAllowShareDownload(Boolean(me.entitlements?.allowListenerDownload));
      })
      .catch(() => setAiSummaryLevel("NONE"));
  }, []);

  const reloadRoom = useCallback(() => setReloadNonce((n) => n + 1), []);
  usePendingTranscriptPoll(
    room?.transcriptStatus === "PENDING" || room?.summaryStatus === "PROCESSING",
    reloadRoom
  );

  const handleDeleted = useCallback(() => {
    setIsDeleteOpen(false);
    setRoom((prev) =>
      prev ? { ...prev, transcriptStatus: "DELETED", summaryStatus: "DELETED" } : prev
    );
    setNotice(t("transcript.deleteSuccess"));
    // Re-read the room: this also cancels a refresh started before the delete, whose stale
    // PENDING/READY answer would otherwise bring the deleted transcript back on screen.
    reloadRoom();
  }, [reloadRoom, t]);

  const handleSummaryStatusChange = useCallback((nextStatus: SummaryStatus) => {
    setRoom((prev) => (prev ? { ...prev, summaryStatus: nextStatus } : prev));
  }, []);

  const handleJumpTo = useCallback((timeMs: number) => {
    setFocusTimeMs(timeMs);
    setActiveTab("transcript");
  }, []);

  if (isLoading && !room) {
    return (
      <div className="flex items-center gap-2 p-6 text-sm text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" />
        {t("transcript.loading")}
      </div>
    );
  }

  if (!room) {
    return (
      <div className="space-y-3 p-6">
        <p role="alert" className="text-sm font-medium text-destructive">
          {errorMessage ?? t("studio.loadError")}
        </p>
        <Link
          href="/dashboard"
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-600 hover:underline"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          <span>{t("studio.backToDashboard")}</span>
        </Link>
      </div>
    );
  }

  const status = room.transcriptStatus;

  const dateLocale = locale === "en" ? "en-US" : "vi-VN";

  return (
    <div className="space-y-4">
      <Link
        href={`/dashboard/rooms/${encodeURIComponent(room.roomId)}`}
        className="inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-600 hover:underline"
      >
        <ArrowLeft className="h-3.5 w-3.5" />
        <span>{t("transcript.backToRoom")}</span>
      </Link>

      <header className="flex flex-col gap-3 rounded-xl border border-border bg-card p-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
            {t("transcript.historyTitle")}
          </p>
          <h1 className="mt-1 text-xl font-bold text-foreground">{room.title}</h1>
          <p className="font-mono text-[11px] text-muted-foreground">#{room.roomCode}</p>
          <dl className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
            {room.endedAt && (
              <div className="flex gap-1">
                <dt>{t("transcript.metaEnded")}:</dt>
                <dd className="font-semibold text-foreground">
                  {new Date(room.endedAt).toLocaleString(dateLocale)}
                </dd>
              </div>
            )}
            <div className="flex gap-1">
              <dt>{t("transcript.metaDuration")}:</dt>
              <dd className="font-semibold tabular-nums text-foreground">
                {formatSessionElapsed(room.totalDurationSec * 1000)}
              </dd>
            </div>
            <div className="flex gap-1">
              <dt>{t("transcript.metaCredits")}:</dt>
              <dd className="font-semibold tabular-nums text-foreground">
                {formatCredits(parseDecimalNumber(room.totalCreditsUsed, 0))}
              </dd>
            </div>
            <div className="flex items-center gap-1">
              <dt>{t("transcript.statusLabel")}:</dt>
              <dd>
                <TranscriptStatusBadge status={status} />
              </dd>
            </div>
          </dl>
        </div>
        {DELETABLE_STATUSES.includes(status) && (
          <div className="flex shrink-0 items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setNotice(null);
                setIsShareOpen(true);
              }}
              className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-lg border border-border bg-background px-3 text-xs font-semibold text-foreground hover:bg-muted"
            >
              <Share2 className="h-3.5 w-3.5" />
              <span>{t("share.openButton")}</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setNotice(null);
                setIsDeleteOpen(true);
              }}
              className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-lg border border-destructive/40 bg-background px-3 text-xs font-semibold text-destructive hover:bg-destructive/10"
            >
              <Trash2 className="h-3.5 w-3.5" />
              <span>{t("transcript.deleteButton")}</span>
            </button>
          </div>
        )}
      </header>

      {notice && (
        <p role="status" className="text-xs font-medium text-emerald-700">
          {notice}
        </p>
      )}

      {errorMessage && (
        <p role="alert" className="text-xs font-medium text-destructive">
          {errorMessage}
        </p>
      )}

      <TranscriptStatusNotice status={status} onRefresh={reloadRoom} isRefreshing={isLoading} />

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
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "analytics"}
          onClick={() => setActiveTab("analytics")}
          className={`border-b-2 px-3 py-2 text-xs font-semibold transition-colors ${
            activeTab === "analytics"
              ? "border-indigo-600 text-indigo-600"
              : "border-transparent text-muted-foreground hover:text-foreground"
          }`}
        >
          {t("history.tab.analytics")}
        </button>
      </div>

      {activeTab === "transcript" && (
        <div className="space-y-4">
          {status === "READY" && (
            <TranscriptDownloadPanel
              roomId={room.roomId}
              languages={transcriptExportLanguages(room)}
              planFormats={planFormats}
            />
          )}

          {READABLE_STATUSES.includes(status) && (
            <TranscriptHistoryFeed
              key={`${room.roomId}-${status}`}
              roomId={room.roomId}
              languages={feedLanguages(room)}
              focusTimeMs={focusTimeMs}
            />
          )}
        </div>
      )}

      {activeTab === "summary" && (
        <AiSummaryPanel
          roomId={room.roomId}
          roomTitle={room.title}
          summaryStatus={room.summaryStatus}
          transcriptReady={status === "READY"}
          aiSummaryLevel={aiSummaryLevel}
          onStatusChange={handleSummaryStatusChange}
          onJumpTo={handleJumpTo}
        />
      )}

      {activeTab === "analytics" && (
        <SessionAnalyticsPanel roomId={room.roomId} roomCode={room.roomCode} />
      )}

      {isDeleteOpen && (
        <DeleteTranscriptDialog
          roomId={room.roomId}
          roomTitle={room.title}
          onClose={() => setIsDeleteOpen(false)}
          onDeleted={handleDeleted}
        />
      )}

      {isShareOpen && (
        <ShareTranscriptDialog
          roomId={room.roomId}
          canAllowDownload={canAllowShareDownload}
          onClose={() => setIsShareOpen(false)}
        />
      )}
    </div>
  );
}
