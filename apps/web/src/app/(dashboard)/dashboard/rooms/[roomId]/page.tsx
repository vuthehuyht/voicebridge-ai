"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  ArrowLeft,
  Check,
  Clock,
  Coins,
  Globe2,
  Loader2,
  Lock,
  Pause,
  Play,
  QrCode,
  Settings2,
  Square,
  Users,
} from "lucide-react";
import { HostMicPanel } from "@/components/rooms/host-mic-panel";
import { QuickTopupModal } from "@/components/rooms/quick-topup-modal";
import {
  LiveTranscriptFeed,
  type LiveTranscriptSegment,
} from "@/components/rooms/live-transcript-feed";
import { RoomShareQrModal } from "@/components/rooms/room-share-qr-modal";
import { ApiError } from "@/lib/api-client";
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

const MAX_SEGMENTS_PER_LANG = 200;

function trimSegmentsPerLang(segments: LiveTranscriptSegment[]): LiveTranscriptSegment[] {
  const byLang = new Map<string, LiveTranscriptSegment[]>();
  for (const seg of segments) {
    const bucket = byLang.get(seg.targetLang) ?? [];
    bucket.push(seg);
    byLang.set(seg.targetLang, bucket);
  }
  const result: LiveTranscriptSegment[] = [];
  for (const bucket of byLang.values()) {
    bucket.sort((a, b) => a.seqStart - b.seqStart);
    result.push(...bucket.slice(-MAX_SEGMENTS_PER_LANG));
  }
  return result;
}

const AVAILABLE_TARGET_LANGS = [
  { code: "vi-VN", label: "Tiếng Việt" },
  { code: "en-US", label: "English (US)" },
  { code: "ja-JP", label: "Japanese" },
  { code: "ko-KR", label: "Korean" },
  { code: "zh-CN", label: "Chinese" },
  { code: "fr-FR", label: "French" },
  { code: "de-DE", label: "German" },
  { code: "es-ES", label: "Spanish" },
  { code: "th-TH", label: "Thai" },
  { code: "id-ID", label: "Indonesian" },
  { code: "pt-BR", label: "Portuguese" },
];

export default function HostRoomControlPage() {
  const params = useParams<{ roomId: string }>();
  const roomId = params?.roomId ?? "";

  const [room, setRoom] = useState<RoomItem | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [isActionBusy, setIsActionBusy] = useState(false);
  const [isQrOpen, setIsQrOpen] = useState(false);
  const [isConfigOpen, setIsConfigOpen] = useState(true);

  const [selectedLangs, setSelectedLangs] = useState<string[]>([]);
  const [previewLang, setPreviewLang] = useState("");
  const [liveSegments, setLiveSegments] = useState<LiveTranscriptSegment[]>([]);
  const [wallet, setWallet] = useState<WalletDetail | null>(null);
  const [billingTick, setBillingTick] = useState<BillingTickPayload | null>(null);
  const [isQuickTopupOpen, setIsQuickTopupOpen] = useState(false);
  const [degradationNotice, setDegradationNotice] = useState<string | null>(null);
  const [quotaExhaustedNotice, setQuotaExhaustedNotice] = useState<string | null>(null);
  const hasAutoOpenedTopupRef = useRef(false);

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
      // Update sourceText across all language rows for this segmentId.
      return trimSegmentsPerLang(
        prev.map((item) =>
          item.segmentId === payload.segmentId
            ? {
                ...item,
                seqStart: payload.seqStart,
                isFinal: payload.isFinal,
                sourceLang: payload.sourceLang || item.sourceLang,
                sourceText: payload.text,
                timestampLabel,
              }
            : item
        )
      );
    });
  }, []);

  const handleSubtitleSegment = useCallback((payload: SubtitleSegmentPayload) => {
    const timestampLabel = formatSessionElapsed(payload.startTimeMs);
    setLiveSegments((prev) => {
      const nextSegment: LiveTranscriptSegment = {
        segmentId: payload.segmentId,
        seqStart: payload.seqStart,
        isFinal: payload.isFinal,
        sourceLang: payload.sourceLang,
        sourceText: payload.sourceText,
        targetLang: payload.targetLang,
        translatedText: payload.translatedText,
        timestampLabel,
      };
      const idx = prev.findIndex(
        (item) =>
          item.segmentId === payload.segmentId && item.targetLang === payload.targetLang
      );
      if (idx === -1) {
        return trimSegmentsPerLang([...prev, nextSegment]);
      }
      const updated = [...prev];
      updated[idx] = nextSegment;
      return trimSegmentsPerLang(updated);
    });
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
          setIsConfigOpen(data.status === "IDLE");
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
            error instanceof ApiError ? error.message : "Không thể tải thông tin phòng dịch."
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
    if (!roomId || !activePreviewLangForSync || !roomStatusForSync || roomStatusForSync === "IDLE") {
      return;
    }
    let cancelled = false;
    void getRoomTranscripts(roomId, { lang: activePreviewLangForSync })
      .then((history) => {
        if (cancelled || history.segments.length === 0) {
          return;
        }
        setLiveSegments((prev) => {
          const merged = [...prev];
          for (const seg of history.segments) {
            const nextSeg: LiveTranscriptSegment = {
              segmentId: seg.segmentId,
              seqStart: seg.seqStart,
              isFinal: seg.isFinal,
              sourceLang: seg.sourceLang,
              sourceText: seg.sourceText,
              targetLang: seg.targetLang,
              translatedText: seg.translatedText,
              timestampLabel: formatSessionElapsed(seg.startTimeMs),
            };
            const idx = merged.findIndex(
              (item) => item.segmentId === seg.segmentId && item.targetLang === seg.targetLang
            );
            if (idx === -1) {
              merged.push(nextSeg);
            } else if (!merged[idx].isFinal && nextSeg.isFinal) {
              merged[idx] = nextSeg;
            }
          }
          return trimSegmentsPerLang(merged);
        });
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
    setIsActionBusy(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const updated = await transitionRoomState(room.roomId, action);
      setRoom(updated);
      setStatusMessage(`Trạng thái phòng đã chuyển sang ${updated.status}.`);
      if (action === "START") {
        setIsConfigOpen(false);
      }
      if (action === "PAUSE" || action === "END_ROOM") {
        void getMyWallet()
          .then((w) => setWallet(w))
          .catch(() => undefined);
      }
    } catch (error) {
      setErrorMessage(
        error instanceof ApiError ? error.message : "Không thể chuyển trạng thái phòng."
      );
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

  const handleSaveLanguages = async () => {
    if (!room || room.status !== "IDLE" || selectedLangs.length === 0 || isActionBusy) {
      return;
    }
    setIsActionBusy(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const updated = await updateRoomLanguages(room.roomId, selectedLangs);
      setRoom(updated);
      setSelectedLangs(updated.targetLangs);
      setStatusMessage("Đã lưu ngôn ngữ đích của phòng.");
    } catch (error) {
      setErrorMessage(
        error instanceof ApiError ? error.message : "Không thể cập nhật ngôn ngữ đích."
      );
    } finally {
      setIsActionBusy(false);
    }
  };

  const handleToggleDownloadPermission = async () => {
    if (!room || room.status !== "IDLE" || isActionBusy) {
      return;
    }
    setIsActionBusy(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const updated = await updateRoomPermissions(room.roomId, !room.allowListenerDownload);
      setRoom(updated);
      setStatusMessage(
        updated.allowListenerDownload
          ? "Đã bật quyền tải biên bản cho người nghe."
          : "Đã tắt quyền tải biên bản cho người nghe."
      );
    } catch (error) {
      setErrorMessage(
        error instanceof ApiError ? error.message : "Không thể cập nhật quyền tải biên bản."
      );
    } finally {
      setIsActionBusy(false);
    }
  };

  if (isLoading) {
    return (
      <div className="flex items-center justify-center gap-2 rounded-2xl border border-border bg-card py-16 text-sm text-muted-foreground">
        <Loader2 className="h-5 w-5 animate-spin text-indigo-600" />
        <span>Đang tải phòng dịch...</span>
      </div>
    );
  }

  if (!room) {
    return (
      <div className="space-y-4 rounded-2xl border border-destructive/30 bg-destructive/5 p-6">
        <p role="alert" className="text-sm font-medium text-destructive">
          {errorMessage ?? "Không tìm thấy phòng dịch."}
        </p>
        <Link
          href="/dashboard"
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-600 hover:underline"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          <span>Quay lại Dashboard</span>
        </Link>
      </div>
    );
  }

  const isEnded = room.status === "ENDED" || room.status === "CLOSED";
  // Config is only editable in the IDLE lobby; it is frozen from START onwards.
  const isConfigLocked = room.status !== "IDLE";
  const burnRate = parseDecimalNumber(room.estimatedBurnRatePerMinCredits, 0);
  const activePreviewLang = room.targetLangs.includes(previewLang)
    ? previewLang
    : (room.targetLangs[0] ?? "");

  return (
    <div className="flex min-h-[600px] flex-col gap-3 lg:h-[calc(100vh-8.5rem)]">
      {/* Compact Sticky Top Control Bar */}
      <header className="shrink-0 rounded-2xl border border-border bg-card px-4 py-3 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          {/* Left: Back, Title, Status & Inline Metrics */}
          <div className="flex min-w-0 items-center gap-3">
            <Link
              href="/dashboard"
              aria-label="Quay lại Dashboard"
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-border text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <ArrowLeft className="h-4 w-4" />
            </Link>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="truncate text-base font-bold tracking-tight text-foreground sm:text-lg">
                  {room.title}
                </h1>
                <span
                  data-testid="room-status-badge"
                  className={cn(
                    "rounded-full px-2.5 py-0.5 text-[11px] font-bold",
                    room.status === "ACTIVE"
                      ? "bg-emerald-100 text-emerald-700"
                      : room.status === "PAUSED"
                        ? "bg-amber-100 text-amber-800"
                        : room.status === "IDLE"
                          ? "bg-indigo-100 text-indigo-700"
                          : "bg-slate-200 text-slate-700"
                  )}
                >
                  {room.status}
                </span>
                <span className="rounded bg-muted px-2 py-0.5 font-mono text-[11px] font-bold text-foreground">
                  #{room.roomCode}
                </span>
                {isConfigLocked && (
                  <span
                    data-testid="config-locked-badge"
                    className="inline-flex items-center gap-1 rounded-full bg-slate-200 px-2.5 py-0.5 text-[11px] font-bold text-slate-700"
                  >
                    <Lock className="h-3 w-3" />
                    Đã khóa sau khi bắt đầu
                  </span>
                )}
              </div>
              <div className="mt-0.5 flex flex-wrap items-center gap-2.5 text-[11px] text-muted-foreground">
                <span className="inline-flex items-center gap-1">
                  <Users className="h-3 w-3 text-indigo-600" />
                  <strong className="text-foreground">{room.activeListeners}</strong> /{" "}
                  {room.maxListeners} người nghe
                </span>
                <span>·</span>
                <span className="inline-flex items-center gap-1">
                  <Clock className="h-3 w-3 text-indigo-600" />
                  <strong className="text-foreground">
                    {Math.floor(room.totalDurationSec / 60)}m {room.totalDurationSec % 60}s
                  </strong>
                  {room.maxDurationMinutes ? ` / ${room.maxDurationMinutes}m` : ""}
                </span>
                <span>·</span>
                <span>
                  {room.mode === "1_ON_1" ? "1-on-1 Song công" : "Broadcast"} ·{" "}
                  <strong className="text-foreground">
                    {formatCredits(
                      billingTick ? billingTick.burnRatePerMinCredits : burnRate
                    )}
                    /phút
                  </strong>
                  {room.duplexRouting.enabled && " (x2)"}
                </span>
                {(billingTick || wallet) && (
                  <>
                    <span>·</span>
                    <span
                      data-testid="live-billing-meter"
                      title={
                        billingTick
                          ? `Promo: ${formatCredits(billingTick.buckets.promo)} | Plan: ${formatCredits(billingTick.buckets.plan)} | Top-up: ${formatCredits(billingTick.buckets.topup)}`
                          : undefined
                      }
                      className={cn(
                        "inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 font-medium",
                        room.status === "ACTIVE" &&
                          billingTick?.warningLevel &&
                          billingTick.warningLevel !== "NONE"
                          ? "bg-amber-100 text-amber-800"
                          : "bg-emerald-50 text-emerald-700"
                      )}
                    >
                      <Coins className="h-3 w-3" />
                      <strong>
                        {formatCredits(
                          billingTick
                            ? billingTick.totalCredits
                            : parseDecimalNumber(wallet?.totalCredits ?? "0")
                        )}
                      </strong>
                      {billingTick && (
                        <span className="opacity-75">
                          (Đã dùng: {formatCredits(billingTick.sessionCreditsUsed)}
                          {room.status === "ACTIVE" && billingTick.estimatedRemainingMinutes > 0
                            ? ` · ~${billingTick.estimatedRemainingMinutes.toFixed(1)}m`
                            : ""}
                          )
                        </span>
                      )}
                    </span>
                  </>
                )}
              </div>
            </div>
          </div>

          {/* Right: Compact Mic/VAD/WS + Config Toggle + QR + State Actions */}
          <div className="flex flex-wrap items-center gap-2">
            <HostMicPanel
              roomId={room.roomId}
              roomStatus={room.status}
              variant="toolbar"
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
            />

            <button
              type="button"
              onClick={() => setIsConfigOpen((prev) => !prev)}
              aria-expanded={isConfigOpen}
              className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-border bg-background px-3 text-xs font-semibold text-foreground hover:bg-muted"
            >
              {isConfigLocked ? (
                <Lock className="h-3.5 w-3.5 text-slate-500" />
              ) : (
                <Settings2 className="h-3.5 w-3.5 text-indigo-600" />
              )}
              <span>Cấu hình</span>
            </button>

            <button
              type="button"
              onClick={() => setIsQrOpen(true)}
              className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-indigo-200 bg-indigo-50 px-3 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
            >
              <QrCode className="h-3.5 w-3.5" />
              <span>QR</span>
            </button>

            {room.status === "IDLE" && (
              <button
                type="button"
                disabled={isActionBusy}
                onClick={() => void handleStateAction("START")}
                className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-60"
              >
                <Play className="h-3.5 w-3.5" />
                <span>Bắt đầu phiên (START)</span>
              </button>
            )}
            {room.status === "ACTIVE" && (
              <button
                type="button"
                disabled={isActionBusy}
                onClick={() => void handleStateAction("PAUSE")}
                className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-amber-600 px-3.5 text-xs font-semibold text-white hover:bg-amber-700 disabled:opacity-60"
              >
                <Pause className="h-3.5 w-3.5" />
                <span>Tạm dừng (PAUSE)</span>
              </button>
            )}
            {room.status === "PAUSED" && (
              <button
                type="button"
                disabled={isActionBusy}
                onClick={() => void handleStateAction("RESUME")}
                className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-60"
              >
                <Play className="h-3.5 w-3.5" />
                <span>Tiếp tục (RESUME)</span>
              </button>
            )}
            {!isEnded && (
              <button
                type="button"
                disabled={isActionBusy}
                onClick={() => void handleStateAction("END_ROOM")}
                className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-destructive px-3.5 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-60"
              >
                <Square className="h-3.5 w-3.5" />
                <span>Kết thúc phòng</span>
              </button>
            )}
          </div>
        </div>

        {/* Collapsible Config Drawer (open by default in IDLE, locked after START) */}
        {isConfigOpen && (
          <div className="mt-3 flex flex-col gap-3 border-t border-border pt-3 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1 text-xs font-semibold text-foreground">
                <Globe2 className="h-3.5 w-3.5 text-indigo-600" />
                Ngôn ngữ đích ({room.sourceLang}):
              </span>
              {isConfigLocked
                ? room.targetLangs.map((code) => (
                    <span
                      key={code}
                      className="inline-flex items-center rounded-full border border-border bg-muted px-2.5 py-1 text-xs font-medium text-foreground"
                    >
                      {AVAILABLE_TARGET_LANGS.find((l) => l.code === code)?.label ?? code}
                    </span>
                  ))
                : AVAILABLE_TARGET_LANGS.filter((l) => l.code !== room.sourceLang).map((lang) => {
                    const active = selectedLangs.includes(lang.code);
                    return (
                      <button
                        key={lang.code}
                        type="button"
                        disabled={isActionBusy}
                        onClick={() => handleToggleLang(lang.code)}
                        className={cn(
                          "inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors disabled:opacity-50",
                          active
                            ? "border-indigo-600 bg-indigo-600 text-white"
                            : "border-border bg-background text-foreground hover:bg-muted"
                        )}
                      >
                        {active && <Check className="h-3 w-3" />}
                        <span>{lang.label}</span>
                      </button>
                    );
                  })}
              {!isConfigLocked && (
                <button
                  type="button"
                  disabled={isActionBusy || selectedLangs.length === 0}
                  onClick={() => void handleSaveLanguages()}
                  className="inline-flex h-8 items-center rounded-lg bg-indigo-600 px-3 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
                >
                  Lưu ngôn ngữ đích
                </button>
              )}
            </div>

            <div className="flex items-center gap-2.5">
              <span className="text-xs text-muted-foreground">Tải biên bản (Business+):</span>
              <button
                type="button"
                disabled={isConfigLocked || isActionBusy}
                onClick={() => void handleToggleDownloadPermission()}
                className={cn(
                  "h-8 rounded-lg px-3 text-xs font-semibold transition-colors disabled:opacity-50",
                  room.allowListenerDownload
                    ? "bg-emerald-600 text-white hover:bg-emerald-700"
                    : "border border-border bg-background text-foreground hover:bg-muted"
                )}
              >
                {room.allowListenerDownload ? "Đang cho phép tải" : "Đang khóa tải"}
              </button>
            </div>
          </div>
        )}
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

      {room.status === "ACTIVE" &&
        billingTick?.warningLevel === "LOW_BALANCE_WARNING" &&
        !quotaExhaustedNotice && (
          <div
            role="status"
            data-testid="low-balance-banner"
            className="flex shrink-0 flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-300 bg-amber-50 px-4 py-2 text-xs font-medium text-amber-900"
          >
            <span>
              Cảnh báo: Số dư Credit còn dưới 5 phút (~
              {billingTick.estimatedRemainingMinutes.toFixed(1)} phút). Nạp thêm để tránh gián đoạn.
            </span>
            <button
              type="button"
              onClick={() => setIsQuickTopupOpen(true)}
              className="rounded-lg bg-amber-600 px-3 py-1 text-[11px] font-bold text-white hover:bg-amber-700"
            >
              Nạp nhanh Credit
            </button>
          </div>
        )}

      {room.status === "ACTIVE" &&
        (degradationNotice || billingTick?.warningLevel === "GRACEFUL_DEGRADATION") &&
        !quotaExhaustedNotice && (
          <div
            role="status"
            data-testid="graceful-degradation-banner"
            className="flex shrink-0 flex-wrap items-center justify-between gap-2 rounded-xl border border-orange-300 bg-orange-50 px-4 py-2 text-xs font-medium text-orange-900"
          >
            <span>
              {degradationNotice ??
                "Số dư Credit dưới 1 phút. Hệ thống tự động tạm tắt giọng nói TTS và giữ phụ đề văn bản."}
            </span>
            <button
              type="button"
              onClick={() => setIsQuickTopupOpen(true)}
              className="rounded-lg bg-orange-600 px-3 py-1 text-[11px] font-bold text-white hover:bg-orange-700"
            >
              Nạp nhanh Credit
            </button>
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
            Đi tới Ví & Thanh toán
          </Link>
        </div>
      )}

      {/* Main 50/50 Split-Screen Transcript Workspace (~85% of viewport height) */}
      <LiveTranscriptFeed
        segments={liveSegments}
        sourceLang={room.sourceLang}
        targetLangs={room.targetLangs}
        selectedLang={activePreviewLang}
        onSelectLang={setPreviewLang}
        roomStatus={room.status}
      />

      <RoomShareQrModal
        isOpen={isQrOpen}
        roomId={room.roomId}
        roomCode={room.roomCode}
        roomTitle={room.title}
        joinUrl={room.joinUrl}
        onClose={() => setIsQrOpen(false)}
      />

      <QuickTopupModal
        isOpen={isQuickTopupOpen}
        onClose={() => setIsQuickTopupOpen(false)}
      />
    </div>
  );
}
