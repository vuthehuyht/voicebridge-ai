"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { pathSegmentAt } from "@/lib/route-segment";
import {
  ArrowLeft,
  Coins,
  FileText,
  Loader2,
  Lock,
  Pause,
  Play,
  QrCode,
  Square,
  Users,
  type LucideIcon,
} from "lucide-react";
import { HostMicPanel, type HostMicPanelHandle } from "@/components/rooms/host-mic-panel";
import { QuickTopupModal } from "@/components/rooms/quick-topup-modal";
import {
  LiveTranscriptFeed,
  type LiveTranscriptSegment,
} from "@/components/rooms/live-transcript-feed";
import { RoomConfigDrawer } from "@/components/rooms/room-config-drawer";
import { RoomShareQrModal } from "@/components/rooms/room-share-qr-modal";
import { apiErrorMessage } from "@/lib/api-base";
import { getCurrentLocale } from "@/lib/i18n/locale-store";
import { roomsMessages, type RoomsMessageKey } from "@/lib/i18n/messages/rooms";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { translateFromDictionary } from "@/lib/i18n/translate";
import {
  type SegmentReplacePolicy,
  mergeTranscriptSegments,
  toLiveTranscriptSegment,
  trimSegmentsPerLang,
} from "@/lib/live-transcript-segments";
import { formatSessionElapsed } from "@/lib/transcript-time";
import type {
  BillingTickPayload,
  SourceTranscriptPayload,
  SubtitleSegmentPayload,
} from "@/lib/audio-ingest-client";
import { getMyWallet, type WalletDetail } from "@/lib/wallet-api";
import {
  type RoomItem,
  type RoomStateAction,
  getRoom,
  getRoomTranscripts,
  transitionRoomState,
  updateRoomLanguages,
  updateRoomPermissions,
} from "@/lib/room-api";
import { cn, formatCredits, parseDecimalNumber } from "@/lib/utils";

const STATUS_BADGE_CLASS: Record<string, string> = {
  ACTIVE: "bg-emerald-100 text-emerald-700",
  PAUSED: "bg-amber-100 text-amber-800",
  IDLE: "bg-indigo-100 text-indigo-700",
};

const RESUME_BUTTON_CLASS = "bg-emerald-600 hover:bg-emerald-700";

/** The single forward action offered for each live status (END_ROOM is always available). */
const PRIMARY_STATE_ACTION: Record<
  string,
  {
    action: RoomStateAction;
    labelKey: RoomsMessageKey;
    icon: LucideIcon;
    className: string;
  }
> = {
  IDLE: {
    action: "START",
    labelKey: "studio.actionStart",
    icon: Play,
    className: RESUME_BUTTON_CLASS,
  },
  ACTIVE: {
    action: "PAUSE",
    labelKey: "studio.actionPause",
    icon: Pause,
    className: "bg-amber-600 hover:bg-amber-700",
  },
  PAUSED: {
    action: "RESUME",
    labelKey: "studio.actionResume",
    icon: Play,
    className: RESUME_BUTTON_CLASS,
  },
};

/** History sync only upgrades Partial rows to Final; it never overwrites newer live rows. */
const upgradePartialToFinal: SegmentReplacePolicy = (existing, incoming) =>
  !existing.isFinal && incoming.isFinal;

function formatElapsedClock(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const hours = Math.floor(safe / 3600);
  const minutes = Math.floor((safe % 3600) / 60);
  const seconds = safe % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  if (hours > 0) {
    return `${pad(hours)}:${pad(minutes)}:${pad(seconds)}`;
  }
  return `${pad(minutes)}:${pad(seconds)}`;
}

export default function HostRoomControlPage() {
  const t = useDomainTranslator(roomsMessages);
  // Read from the URL, not useParams: the static export serves one placeholder page for every room.
  const roomId = pathSegmentAt(usePathname(), 2);

  const [room, setRoom] = useState<RoomItem | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [isActionBusy, setIsActionBusy] = useState(false);
  const [isQrOpen, setIsQrOpen] = useState(false);
  const [selectedLangs, setSelectedLangs] = useState<string[]>([]);
  const [previewLang, setPreviewLang] = useState("");
  const [liveSegments, setLiveSegments] = useState<LiveTranscriptSegment[]>([]);
  const [wallet, setWallet] = useState<WalletDetail | null>(null);
  const [billingTick, setBillingTick] = useState<BillingTickPayload | null>(null);
  const [isQuickTopupOpen, setIsQuickTopupOpen] = useState(false);
  const [degradationNotice, setDegradationNotice] = useState<string | null>(null);
  const [quotaExhaustedNotice, setQuotaExhaustedNotice] = useState<string | null>(null);
  const [elapsedSec, setElapsedSec] = useState(0);
  const hasAutoOpenedTopupRef = useRef(false);
  const micPanelRef = useRef<HostMicPanelHandle>(null);

  useEffect(() => {
    if (!room) {
      return;
    }
    let initialSec = Math.max(0, Math.floor(room.totalDurationSec || 0));
    if (room.status === "ACTIVE" && initialSec === 0 && room.startedAt) {
      const startedMs = Date.parse(room.startedAt);
      if (Number.isFinite(startedMs) && Date.now() - startedMs >= 2000) {
        initialSec = Math.floor((Date.now() - startedMs) / 1000);
      }
    }
    setElapsedSec(initialSec);
    if (room.status !== "ACTIVE") {
      return;
    }
    const anchorMs = Date.now();
    const intervalId = window.setInterval(() => {
      setElapsedSec(initialSec + Math.floor((Date.now() - anchorMs) / 1000));
    }, 1000);
    return () => {
      window.clearInterval(intervalId);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [room?.roomId, room?.status, room?.totalDurationSec, room?.startedAt]);

  const handleBillingTick = useCallback((tick: BillingTickPayload) => {
    setBillingTick(tick);
    if (tick.warningLevel === "LOW_BALANCE_WARNING" && !hasAutoOpenedTopupRef.current) {
      hasAutoOpenedTopupRef.current = true;
      setIsQuickTopupOpen(true);
    }
    if (tick.warningLevel === "NONE" || tick.warningLevel === "LOW_BALANCE_WARNING") {
      setDegradationNotice(null);
    }
  }, []);

  const handleSourceTranscript = useCallback((payload: SourceTranscriptPayload) => {
    const timestampLabel = formatSessionElapsed(payload.startTimeMs);
    setLiveSegments((prev) => {
      const nextSegment: LiveTranscriptSegment = {
        segmentId: payload.segmentId,
        seqStart: payload.seqStart,
        isFinal: payload.isFinal,
        sourceLang: payload.sourceLang,
        sourceText: payload.text,
        targetLang: "",
        translatedText: null,
        timestampLabel,
      };
      const idx = prev.findIndex((item) => item.segmentId === payload.segmentId);
      if (idx === -1) {
        return trimSegmentsPerLang([...prev, nextSegment]);
      }
      // Never downgrade any row for a segment once at least one target language has reached Final.
      if (
        !payload.isFinal &&
        prev.some((item) => item.segmentId === payload.segmentId && item.isFinal)
      ) {
        return prev;
      }
      // Update sourceText across all language rows for this segmentId; never downgrade Final to Partial.
      return trimSegmentsPerLang(
        prev.map((item) => {
          if (item.segmentId !== payload.segmentId) {
            return item;
          }
          if (item.isFinal && !payload.isFinal) {
            return item;
          }
          return {
            ...item,
            seqStart: payload.seqStart,
            isFinal: payload.isFinal,
            sourceLang: payload.sourceLang || item.sourceLang,
            sourceText: payload.text,
            timestampLabel,
          };
        })
      );
    });
  }, []);

  const handleSubtitleSegment = useCallback((payload: SubtitleSegmentPayload) => {
    setLiveSegments((prev) => mergeTranscriptSegments(prev, [toLiveTranscriptSegment(payload)]));
  }, []);

  useEffect(() => {
    if (!roomId) {
      return;
    }
    let cancelled = false;
    setBillingTick(null);
    setDegradationNotice(null);
    setQuotaExhaustedNotice(null);
    hasAutoOpenedTopupRef.current = false;
    const fetchInitial = async () => {
      setIsLoading(true);
      setErrorMessage(null);
      try {
        const data = await getRoom(roomId);
        if (!cancelled) {
          setRoom(data);
          setSelectedLangs(data.targetLangs);
          void getMyWallet()
            .then((w) => {
              if (!cancelled) {
                setWallet(w);
              }
            })
            .catch(() => undefined);
        }
      } catch (error) {
        if (!cancelled) {
          setErrorMessage(
            apiErrorMessage(
              error,
              translateFromDictionary(roomsMessages, getCurrentLocale(), "studio.loadError")
            )
          );
        }
      } finally {
        if (!cancelled) {
          setIsLoading(false);
        }
      }
    };
    void fetchInitial();
    return () => {
      cancelled = true;
    };
  }, [roomId]);

  // Hydrate Final history for the active preview language on F5 or language switch.
  const activePreviewLangForSync = previewLang || room?.targetLangs[0] || "";
  const roomStatusForSync = room?.status;
  useEffect(() => {
    if (
      !roomId ||
      !activePreviewLangForSync ||
      !roomStatusForSync ||
      roomStatusForSync === "IDLE"
    ) {
      return;
    }
    let cancelled = false;
    void getRoomTranscripts(roomId, { lang: activePreviewLangForSync })
      .then((history) => {
        if (cancelled || history.segments.length === 0) {
          return;
        }
        setLiveSegments((prev) =>
          mergeTranscriptSegments(
            prev,
            history.segments.map(toLiveTranscriptSegment),
            upgradePartialToFinal
          )
        );
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [activePreviewLangForSync, roomId, roomStatusForSync]);

  const handleStateAction = async (action: RoomStateAction) => {
    if (!room || isActionBusy) {
      return;
    }
    if (action === "START" || action === "RESUME") {
      // Must run before the first await: browsers only open the tab/mic picker inside the click gesture.
      micPanelRef.current?.startCapture();
    }
    setIsActionBusy(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const updated = await transitionRoomState(room.roomId, action);
      setRoom(updated);
      setStatusMessage(t("studio.stateTransitionSuccess", { status: updated.status }));
      if (action === "PAUSE" || action === "END_ROOM") {
        void getMyWallet()
          .then((w) => setWallet(w))
          .catch(() => undefined);
      }
    } catch (error) {
      setErrorMessage(apiErrorMessage(error, t("studio.stateTransitionError")));
    } finally {
      setIsActionBusy(false);
    }
  };

  const handleToggleLang = (code: string) => {
    setSelectedLangs((prev) => {
      if (prev.includes(code)) {
        return prev.filter((item) => item !== code);
      }
      if (room?.mode === "1_ON_1") {
        return [code];
      }
      return [...prev, code];
    });
  };

  /** Runs one IDLE-only config change with the shared busy flag and banners. */
  const runConfigAction = async (
    action: (current: RoomItem) => Promise<RoomItem>,
    successMessage: (updated: RoomItem) => string,
    fallbackError: string
  ) => {
    if (!room || room.status !== "IDLE" || isActionBusy) {
      return;
    }
    setIsActionBusy(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const updated = await action(room);
      setRoom(updated);
      setStatusMessage(successMessage(updated));
    } catch (error) {
      setErrorMessage(apiErrorMessage(error, fallbackError));
    } finally {
      setIsActionBusy(false);
    }
  };

  const handleSaveLanguages = () => {
    if (selectedLangs.length === 0) {
      return;
    }
    void runConfigAction(
      async (current) => {
        const updated = await updateRoomLanguages(current.roomId, selectedLangs);
        setSelectedLangs(updated.targetLangs);
        return updated;
      },
      () => t("studio.saveLangsSuccess"),
      t("studio.saveLangsError")
    );
  };

  const handleToggleDownloadPermission = () => {
    void runConfigAction(
      (current) => updateRoomPermissions(current.roomId, !current.allowListenerDownload),
      (updated) =>
        updated.allowListenerDownload
          ? t("studio.downloadEnabledSuccess")
          : t("studio.downloadDisabledSuccess"),
      t("studio.downloadPermissionError")
    );
  };

  if (isLoading) {
    return (
      <div className="flex items-center justify-center gap-2 rounded-2xl border border-border bg-card py-16 text-sm text-muted-foreground">
        <Loader2 className="h-5 w-5 animate-spin text-indigo-600" />
        <span>{t("studio.loadingRoom")}</span>
      </div>
    );
  }

  if (!room) {
    return (
      <div className="space-y-4 rounded-2xl border border-destructive/30 bg-destructive/5 p-6">
        <p role="alert" className="text-sm font-medium text-destructive">
          {errorMessage ?? t("studio.roomNotFound")}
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

  const isEnded = room.status === "ENDED" || room.status === "CLOSED";
  // Config is only editable in the IDLE lobby; it is frozen from START onwards.
  const isConfigLocked = room.status !== "IDLE";
  const burnRate = parseDecimalNumber(room.estimatedBurnRatePerMinCredits, 0);
  const primaryAction = PRIMARY_STATE_ACTION[room.status];
  const activePreviewLang = room.targetLangs.includes(previewLang)
    ? previewLang
    : (room.targetLangs[0] ?? "");

  return (
    <div className="flex min-h-[600px] flex-col gap-3 lg:h-[calc(100vh-5.5rem)] lg:flex-row">
      {/* Left control sidebar */}
      <aside className="flex shrink-0 flex-col gap-3 overflow-y-auto rounded-2xl border border-border bg-card p-4 shadow-sm lg:w-[300px]">
        {/* Session */}
        <section className="rounded-xl border border-border bg-background p-3.5">
          <h2 className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
            {t("studio.sidebarSession")}
          </h2>
          <div className="mt-2 flex items-center gap-1.5">
            <span
              data-testid="room-elapsed-timer"
              className="font-mono text-2xl font-bold tabular-nums tracking-tight text-foreground"
            >
              {formatElapsedClock(elapsedSec)}
            </span>
            {room.maxDurationMinutes ? (
              <span className="text-xs font-semibold text-muted-foreground">
                / {room.maxDurationMinutes}m
              </span>
            ) : null}
            {room.status === "ACTIVE" && (
              <span className="ml-auto h-2 w-2 animate-pulse rounded-full bg-emerald-500" />
            )}
          </div>
          {primaryAction && (
            <button
              type="button"
              disabled={isActionBusy}
              onClick={() => void handleStateAction(primaryAction.action)}
              className={cn(
                "mt-3 inline-flex h-10 w-full items-center justify-center gap-1.5 rounded-xl px-3 text-sm font-semibold text-white disabled:opacity-60",
                primaryAction.className
              )}
            >
              <primaryAction.icon className="h-4 w-4" />
              <span>{t(primaryAction.labelKey)}</span>
            </button>
          )}
          {!isEnded && (
            <button
              type="button"
              disabled={isActionBusy}
              onClick={() => void handleStateAction("END_ROOM")}
              className="mt-2 inline-flex h-9 w-full items-center justify-center gap-1.5 rounded-xl bg-destructive px-3 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-60"
            >
              <Square className="h-3.5 w-3.5" />
              <span>{t("studio.endRoomButton")}</span>
            </button>
          )}
          {isEnded && (
            <Link
              href={`/dashboard/rooms/${encodeURIComponent(room.roomId)}/history`}
              className="mt-2 inline-flex h-9 w-full items-center justify-center gap-1.5 rounded-xl border border-border bg-card px-3 text-xs font-semibold text-foreground hover:bg-muted"
            >
              <FileText className="h-3.5 w-3.5" />
              <span>{t("transcript.openHistory")}</span>
            </Link>
          )}
        </section>

        {/* Audio */}
        <section className="rounded-xl border border-border bg-background p-3.5">
          <h2 className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
            {t("studio.sidebarAudio")}
          </h2>
          <div className="mt-2.5">
            <HostMicPanel
              ref={micPanelRef}
              roomId={room.roomId}
              roomStatus={room.status}
              variant="sidebar"
              onSourceTranscript={handleSourceTranscript}
              onSubtitleSegment={handleSubtitleSegment}
              onBillingTick={handleBillingTick}
              onGracefulDegradation={(message) => {
                setDegradationNotice(message);
              }}
              onQuotaExhausted={(payload) => {
                setRoom((prev) => (prev ? { ...prev, status: "ENDED" } : prev));
                setQuotaExhaustedNotice(payload.message);
                void getMyWallet()
                  .then((w) => setWallet(w))
                  .catch(() => undefined);
              }}
              onAutoPaused={(message) => {
                setRoom((prev) => (prev ? { ...prev, status: "PAUSED" } : prev));
                setStatusMessage(message);
              }}
              onPauseRoom={async () => {
                const updated = await transitionRoomState(room.roomId, "PAUSE");
                setRoom(updated);
                setStatusMessage(t("studio.stateTransitionSuccess", { status: updated.status }));
              }}
              onRoomNotActive={() => {
                void getRoom(room.roomId)
                  .then((updated) => setRoom(updated))
                  .catch(() => undefined);
              }}
            />
          </div>
        </section>

        {/* Telemetry */}
        <section className="rounded-xl border border-border bg-background p-3.5">
          <h2 className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
            {t("studio.sidebarTelemetry")}
          </h2>
          <dl className="mt-2 space-y-2 text-xs">
            <div className="flex items-center justify-between gap-2">
              <dt className="text-muted-foreground">{t("studio.listenersLabel")}</dt>
              <dd className="flex items-center gap-1.5 font-semibold text-foreground">
                <Users className="h-3.5 w-3.5 text-indigo-600" />
                <span>
                  {room.activeListeners} / {room.maxListeners} {t("studio.listenersUnit")}
                </span>
              </dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-muted-foreground">{t("studio.burnRateLabel")}</dt>
              <dd className="font-semibold text-foreground">
                {formatCredits(billingTick ? billingTick.burnRatePerMinCredits : burnRate)}
                {t("studio.perMinuteSuffix")}
                {room.duplexRouting.enabled ? " (x2)" : ""}
              </dd>
            </div>
            {(billingTick || wallet) && (
              <div className="flex items-center justify-between gap-2">
                <dt className="text-muted-foreground">{t("studio.walletLabel")}</dt>
                <dd
                  data-testid="live-billing-meter"
                  title={
                    billingTick
                      ? `Promo: ${formatCredits(billingTick.buckets.promo)} | Plan: ${formatCredits(billingTick.buckets.plan)} | Top-up: ${formatCredits(billingTick.buckets.topup)}`
                      : undefined
                  }
                  className="flex flex-wrap items-center justify-end gap-1.5 text-right font-semibold text-foreground"
                >
                  <Coins className="h-3.5 w-3.5 text-indigo-600" />
                  <span>
                    {formatCredits(
                      billingTick
                        ? billingTick.totalCredits
                        : parseDecimalNumber(wallet?.totalCredits ?? "0")
                    )}
                  </span>
                  {billingTick && (
                    <span className="font-normal text-muted-foreground">
                      ({t("studio.usedCreditsPrefix")}{" "}
                      {formatCredits(billingTick.sessionCreditsUsed)}
                      {room.status === "ACTIVE" &&
                      billingTick.estimatedRemainingMinutes !== null &&
                      billingTick.estimatedRemainingMinutes > 0
                        ? ` · ~${billingTick.estimatedRemainingMinutes.toFixed(1)}m`
                        : ""}
                      )
                    </span>
                  )}
                </dd>
              </div>
            )}
          </dl>

          {room.status === "ACTIVE" &&
            billingTick?.warningLevel === "LOW_BALANCE_WARNING" &&
            !quotaExhaustedNotice && (
              <div
                role="status"
                data-testid="low-balance-banner"
                className="mt-2.5 flex flex-col gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs font-medium text-amber-900"
              >
                <span>
                  {t("studio.lowBalanceWarning", {
                    minutes: (billingTick.estimatedRemainingMinutes ?? 0).toFixed(1),
                  })}
                </span>
                <button
                  type="button"
                  onClick={() => setIsQuickTopupOpen(true)}
                  className="self-start rounded-lg bg-amber-600 px-3 py-1 text-[11px] font-bold text-white hover:bg-amber-700"
                >
                  {t("studio.quickTopupButton")}
                </button>
              </div>
            )}

          {room.status === "ACTIVE" &&
            (degradationNotice || billingTick?.warningLevel === "GRACEFUL_DEGRADATION") &&
            !quotaExhaustedNotice && (
              <div
                role="status"
                data-testid="graceful-degradation-banner"
                className="mt-2.5 flex flex-col gap-2 rounded-lg border border-orange-300 bg-orange-50 px-3 py-2 text-xs font-medium text-orange-900"
              >
                <span>{degradationNotice ?? t("studio.degradationFallback")}</span>
                <button
                  type="button"
                  onClick={() => setIsQuickTopupOpen(true)}
                  className="self-start rounded-lg bg-orange-600 px-3 py-1 text-[11px] font-bold text-white hover:bg-orange-700"
                >
                  {t("studio.quickTopupButton")}
                </button>
              </div>
            )}
        </section>

        {/* Config */}
        <section className="rounded-xl border border-border bg-background p-3.5">
          <h2 className="flex items-center justify-between gap-2 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
            <span>{t("studio.sidebarConfig")}</span>
            {isConfigLocked && (
              <span
                data-testid="config-locked-badge"
                className="inline-flex items-center gap-1 rounded-full bg-slate-200 px-2 py-0.5 text-[10px] font-bold normal-case tracking-normal text-slate-700"
              >
                <Lock className="h-3 w-3" />
                {t("studio.configLockedBadge")}
              </span>
            )}
          </h2>
          <div className="mt-2">
            <RoomConfigDrawer
              room={room}
              isLocked={isConfigLocked}
              isBusy={isActionBusy}
              selectedLangs={selectedLangs}
              onToggleLang={handleToggleLang}
              onSaveLanguages={handleSaveLanguages}
              onToggleDownloadPermission={handleToggleDownloadPermission}
            />
          </div>
        </section>

        {/* Share */}
        <section className="rounded-xl border border-border bg-background p-3.5">
          <h2 className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
            {t("studio.sidebarShare")}
          </h2>
          <button
            type="button"
            onClick={() => setIsQrOpen(true)}
            className="mt-2 inline-flex h-9 w-full items-center justify-center gap-1.5 rounded-xl border border-indigo-200 bg-indigo-50 px-3 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
          >
            <QrCode className="h-3.5 w-3.5" />
            <span>{t("studio.sidebarShareQr")}</span>
          </button>
        </section>
      </aside>

      {/* Main area: identity, notices and transcript */}
      <div className="flex min-w-0 flex-1 flex-col gap-3">
        <header className="flex shrink-0 flex-wrap items-center gap-3 rounded-2xl border border-border bg-card px-4 py-2.5 shadow-sm">
          <Link
            href="/dashboard"
            aria-label={t("studio.backToDashboard")}
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-border text-muted-foreground hover:bg-muted hover:text-foreground"
          >
            <ArrowLeft className="h-4 w-4" />
          </Link>
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <h1 className="truncate text-base font-bold tracking-tight text-foreground sm:text-lg">
              {room.title}
            </h1>
            <span
              data-testid="room-status-badge"
              className={cn(
                "rounded-full px-2.5 py-0.5 text-[11px] font-bold",
                STATUS_BADGE_CLASS[room.status] ?? "bg-slate-200 text-slate-700"
              )}
            >
              {room.status}
            </span>
            <span className="rounded bg-muted px-2 py-0.5 font-mono text-[11px] font-bold text-foreground">
              #{room.roomCode}
            </span>
          </div>
          <span className="ml-auto hidden text-xs font-semibold text-muted-foreground sm:inline">
            {room.mode === "1_ON_1" ? t("studio.modeDuplex") : t("studio.modeBroadcast")}
          </span>
        </header>

        {errorMessage && (
          <div
            role="alert"
            className="shrink-0 rounded-xl border border-destructive/30 bg-destructive/10 px-4 py-2 text-xs font-medium text-destructive"
          >
            {errorMessage}
          </div>
        )}

        {statusMessage && (
          <div
            role="status"
            className="shrink-0 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs font-medium text-emerald-700"
          >
            {statusMessage}
          </div>
        )}

        {quotaExhaustedNotice && (
          <div
            role="alert"
            data-testid="quota-exhausted-banner"
            className="flex shrink-0 flex-wrap items-center justify-between gap-2 rounded-xl border border-destructive/40 bg-destructive/10 px-4 py-2 text-xs font-medium text-destructive"
          >
            <span>{quotaExhaustedNotice}</span>
            <Link
              href="/dashboard/billing"
              className="rounded-lg bg-destructive px-3 py-1 text-[11px] font-bold text-white hover:opacity-90"
            >
              {t("studio.goToBillingButton")}
            </Link>
          </div>
        )}

        {/* 50/50 split-screen transcript workspace */}
        <LiveTranscriptFeed
          segments={liveSegments}
          sourceLang={room.sourceLang}
          targetLangs={room.targetLangs}
          selectedLang={activePreviewLang}
          onSelectLang={setPreviewLang}
          roomStatus={room.status}
        />
      </div>

      <RoomShareQrModal
        isOpen={isQrOpen}
        roomId={room.roomId}
        roomCode={room.roomCode}
        roomTitle={room.title}
        joinUrl={room.joinUrl}
        onClose={() => setIsQrOpen(false)}
      />

      <QuickTopupModal isOpen={isQuickTopupOpen} onClose={() => setIsQuickTopupOpen(false)} />
    </div>
  );
}
