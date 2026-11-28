"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  ArrowLeft,
  Check,
  Clock,
  Globe2,
  Loader2,
  Pause,
  Play,
  QrCode,
  Radio,
  Square,
  Users,
} from "lucide-react";
import { HostMicPanel } from "@/components/rooms/host-mic-panel";
import { RoomShareQrModal } from "@/components/rooms/room-share-qr-modal";
import { ApiError } from "@/lib/api-client";
import {
  type RoomItem,
  type RoomStateAction,
  getRoom,
  transitionRoomState,
  updateRoomLanguages,
  updateRoomPermissions,
} from "@/lib/room-api";
import { cn, formatCredits, parseDecimalNumber } from "@/lib/utils";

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

  const [selectedLangs, setSelectedLangs] = useState<string[]>([]);

  useEffect(() => {
    if (!roomId) {
      return;
    }
    let cancelled = false;
    const fetchInitial = async () => {
      setIsLoading(true);
      setErrorMessage(null);
      try {
        const data = await getRoom(roomId);
        if (!cancelled) {
          setRoom(data);
          setSelectedLangs(data.targetLangs);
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
    if (!room || selectedLangs.length === 0 || isActionBusy) {
      return;
    }
    setIsActionBusy(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const updated = await updateRoomLanguages(room.roomId, selectedLangs);
      setRoom(updated);
      setSelectedLangs(updated.targetLangs);
      setStatusMessage("Đã cập nhật nóng ngôn ngữ đích cho toàn bộ người nghe.");
    } catch (error) {
      setErrorMessage(
        error instanceof ApiError ? error.message : "Không thể cập nhật ngôn ngữ đích."
      );
    } finally {
      setIsActionBusy(false);
    }
  };

  const handleToggleDownloadPermission = async () => {
    if (!room || isActionBusy) {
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
  const burnRate = parseDecimalNumber(room.estimatedBurnRatePerMinCredits, 0);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <Link
            href="/dashboard"
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>Quay lại Dashboard</span>
          </Link>
          <div className="mt-1.5 flex flex-wrap items-center gap-2.5">
            <h1 className="text-2xl font-bold tracking-tight text-foreground">{room.title}</h1>
            <span
              data-testid="room-status-badge"
              className={cn(
                "rounded-full px-2.5 py-0.5 text-xs font-bold",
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
          </div>
          <p className="mt-1 text-xs text-muted-foreground">
            Mã phòng <span className="font-mono font-bold text-foreground">#{room.roomCode}</span> ·
            Chế độ <strong>{room.mode === "1_ON_1" ? "1-on-1 Song công" : "Broadcast"}</strong> ·
            Ước tính tiêu hao <strong>{formatCredits(burnRate)}/phút</strong>
            {room.duplexRouting.enabled && " (x2 luồng song công)"}
          </p>
        </div>

        <button
          type="button"
          onClick={() => setIsQrOpen(true)}
          className="inline-flex h-10 items-center gap-2 self-start rounded-xl border border-indigo-200 bg-indigo-50 px-4 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
        >
          <QrCode className="h-4 w-4" />
          <span>Chia sẻ mã QR</span>
        </button>
      </div>

      {errorMessage && (
        <div
          role="alert"
          className="rounded-xl border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs font-medium text-destructive"
        >
          {errorMessage}
        </div>
      )}

      {statusMessage && (
        <div
          role="status"
          className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-700"
        >
          {statusMessage}
        </div>
      )}

      {/* Control Bar & Metrics */}
      <section className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <div className="rounded-2xl border border-border bg-card p-5 shadow-sm">
          <div className="flex items-center gap-2 text-xs font-semibold text-muted-foreground">
            <Users className="h-4 w-4 text-indigo-600" />
            <span>Người nghe đang tham gia</span>
          </div>
          <p className="mt-2 text-2xl font-bold text-foreground">
            {room.activeListeners} / {room.maxListeners}
          </p>
        </div>

        <div className="rounded-2xl border border-border bg-card p-5 shadow-sm">
          <div className="flex items-center gap-2 text-xs font-semibold text-muted-foreground">
            <Clock className="h-4 w-4 text-indigo-600" />
            <span>Thời lượng tích lũy</span>
          </div>
          <p className="mt-2 text-2xl font-bold text-foreground">
            {Math.floor(room.totalDurationSec / 60)}m {room.totalDurationSec % 60}s
          </p>
          {room.maxDurationMinutes && (
            <p className="mt-1 text-[11px] text-amber-700">
              Giới hạn tối đa {room.maxDurationMinutes} phút/phòng (gói Free)
            </p>
          )}
        </div>

        <div className="flex flex-col justify-between rounded-2xl border border-border bg-card p-5 shadow-sm">
          <div className="flex items-center gap-2 text-xs font-semibold text-muted-foreground">
            <Radio className="h-4 w-4 text-emerald-600" />
            <span>Điều khiển phiên (0 Cr ở Lobby IDLE)</span>
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            {room.status === "IDLE" && (
              <button
                type="button"
                disabled={isActionBusy}
                onClick={() => void handleStateAction("START")}
                className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-emerald-600 px-4 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-60"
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
                className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-amber-600 px-4 text-xs font-semibold text-white hover:bg-amber-700 disabled:opacity-60"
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
                className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-emerald-600 px-4 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-60"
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
                className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-destructive px-4 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-60"
              >
                <Square className="h-3.5 w-3.5" />
                <span>Kết thúc phòng</span>
              </button>
            )}
          </div>
        </div>
      </section>

      {/* Microphone Capture, VAD & Binary WS Ingest Panel (EPIC-05) */}
      <HostMicPanel
        roomId={room.roomId}
        roomStatus={room.status}
        onAutoPaused={(message) => {
          setRoom((prev) => (prev ? { ...prev, status: "PAUSED" } : prev));
          setStatusMessage(message);
        }}
      />

      {/* Hot-Config Section */}
      <section className="rounded-2xl border border-border bg-card p-6 shadow-sm">
        <div className="flex items-center gap-2 border-b border-border pb-4">
          <Globe2 className="h-4 w-4 text-indigo-600" />
          <h2 className="text-base font-bold text-foreground">
            Cấu hình nóng trong phiên (Hot-Config)
          </h2>
        </div>

        <div className="mt-4 space-y-4">
          <div>
            <p className="text-xs font-semibold text-foreground">
              Ngôn ngữ đích đang bật (nguồn: {room.sourceLang})
            </p>
            <div className="mt-2 flex flex-wrap gap-2">
              {AVAILABLE_TARGET_LANGS.filter((l) => l.code !== room.sourceLang).map((lang) => {
                const active = selectedLangs.includes(lang.code);
                return (
                  <button
                    key={lang.code}
                    type="button"
                    disabled={isEnded || isActionBusy}
                    onClick={() => handleToggleLang(lang.code)}
                    className={cn(
                      "inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition-colors disabled:opacity-50",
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
            </div>
            <div className="mt-3">
              <button
                type="button"
                disabled={isEnded || isActionBusy || selectedLangs.length === 0}
                onClick={() => void handleSaveLanguages()}
                className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-indigo-600 px-4 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
              >
                <span>Cập nhật ngôn ngữ nóng</span>
              </button>
            </div>
          </div>

          <div className="flex items-center justify-between border-t border-border pt-4">
            <div>
              <p className="text-xs font-semibold text-foreground">
                Cho phép người nghe tải biên bản dịch
              </p>
              <p className="text-[11px] text-muted-foreground">
                Bật/tắt ngay lập tức quyền tải biên bản (yêu cầu gói Business+).
              </p>
            </div>
            <button
              type="button"
              disabled={isEnded || isActionBusy}
              onClick={() => void handleToggleDownloadPermission()}
              className={cn(
                "h-9 rounded-lg px-4 text-xs font-semibold transition-colors disabled:opacity-50",
                room.allowListenerDownload
                  ? "bg-emerald-600 text-white hover:bg-emerald-700"
                  : "border border-border bg-background text-foreground hover:bg-muted"
              )}
            >
              {room.allowListenerDownload ? "Đang cho phép tải" : "Đang khóa tải"}
            </button>
          </div>
        </div>
      </section>

      <RoomShareQrModal
        isOpen={isQrOpen}
        roomId={room.roomId}
        roomCode={room.roomCode}
        roomTitle={room.title}
        joinUrl={room.joinUrl}
        hasPasscode={room.hasPasscode}
        onClose={() => setIsQrOpen(false)}
      />
    </div>
  );
}
