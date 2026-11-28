"use client";

import React, { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { Headphones, Info, Loader2, Lock, Users, Volume2, VolumeX } from "lucide-react";
import { ApiError } from "@/lib/api-client";
import {
  type JoinRoomResponse,
  type RoomCheckResponse,
  checkRoomCode,
  joinRoom,
  sendListenerHeartbeat,
} from "@/lib/room-api";

const HEARTBEAT_INTERVAL_MS = 15_000;

function safeDecodeRoomCode(raw: string): string {
  try {
    return decodeURIComponent(raw);
  } catch {
    return raw;
  }
}

export default function GuestRoomJoinPage() {
  const params = useParams<{ roomCode: string }>();
  const rawRoomCode = safeDecodeRoomCode(params?.roomCode ?? "");

  const [roomInfo, setRoomInfo] = useState<RoomCheckResponse | null>(null);
  const [isChecking, setIsChecking] = useState(true);
  const [checkError, setCheckError] = useState<string | null>(null);

  const [displayName, setDisplayName] = useState("");
  const [passcode, setPasscode] = useState("");
  const [preferredLang, setPreferredLang] = useState("");
  const [isJoining, setIsJoining] = useState(false);
  const [joinError, setJoinError] = useState<string | null>(null);

  const [joinedSession, setJoinedSession] = useState<JoinRoomResponse | null>(null);
  const [ttsEnabled, setTtsEnabled] = useState(false);
  const [activeListeners, setActiveListeners] = useState<number>(0);
  const [roomEndedNotice, setRoomEndedNotice] = useState<string | null>(null);

  useEffect(() => {
    if (!rawRoomCode) {
      setIsChecking(false);
      setCheckError("Mã phòng không hợp lệ.");
      return;
    }
    let cancelled = false;
    const inspect = async () => {
      setIsChecking(true);
      setCheckError(null);
      try {
        const info = await checkRoomCode(rawRoomCode);
        if (cancelled) {
          return;
        }
        setRoomInfo(info);
        setActiveListeners(info.activeListeners);
        if (info.targetLangs.length > 0) {
          setPreferredLang(info.targetLangs[0].code);
        }
      } catch (error) {
        if (!cancelled) {
          setCheckError(
            error instanceof ApiError
              ? error.message
              : "Không tìm thấy phòng dịch hoặc phòng đã kết thúc."
          );
        }
      } finally {
        if (!cancelled) {
          setIsChecking(false);
        }
      }
    };
    void inspect();
    return () => {
      cancelled = true;
    };
  }, [rawRoomCode]);

  // Keep presence alive every 15s while connected; stop immediately if the room ends.
  useEffect(() => {
    if (!joinedSession || roomEndedNotice) {
      return;
    }
    const tick = async () => {
      try {
        const res = await sendListenerHeartbeat(
          joinedSession.roomId,
          joinedSession.ephemeralToken,
          { preferredLang: preferredLang || joinedSession.preferredLang, ttsEnabled }
        );
        setActiveListeners(res.activeListeners);
      } catch (error) {
        if (error instanceof ApiError && (error.status === 400 || error.status === 404 || error.status === 410)) {
          setRoomEndedNotice("Phòng dịch đã kết thúc bởi Host.");
        }
      }
    };
    const timer = window.setInterval(() => {
      void tick();
    }, HEARTBEAT_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [joinedSession, preferredLang, ttsEnabled, roomEndedNotice]);

  const handleJoinSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!roomInfo || isJoining) {
      return;
    }
    setIsJoining(true);
    setJoinError(null);
    try {
      const response = await joinRoom({
        roomCode: roomInfo.roomCode,
        passcode: roomInfo.requiresPasscode ? passcode.trim() : null,
        displayName: displayName.trim(),
        preferredLang: preferredLang || undefined,
      });
      setJoinedSession(response);
      setActiveListeners(response.room.activeListeners);
    } catch (error) {
      setJoinError(
        error instanceof ApiError ? error.message : "Không thể tham gia phòng lúc này."
      );
    } finally {
      setIsJoining(false);
    }
  };

  const selectedLangOption = roomInfo?.targetLangs.find((l) => l.code === preferredLang);
  const isTtsAvailable = Boolean(selectedLangOption?.ttsSupported);

  const handleToggleTts = async () => {
    if (!joinedSession || !isTtsAvailable || roomEndedNotice) {
      return;
    }
    const nextValue = !ttsEnabled;
    setTtsEnabled(nextValue);
    try {
      const res = await sendListenerHeartbeat(
        joinedSession.roomId,
        joinedSession.ephemeralToken,
        { preferredLang: preferredLang || joinedSession.preferredLang, ttsEnabled: nextValue }
      );
      setActiveListeners(res.activeListeners);
    } catch (error) {
      if (error instanceof ApiError && (error.status === 400 || error.status === 404 || error.status === 410)) {
        setRoomEndedNotice("Phòng dịch đã kết thúc bởi Host.");
      }
    }
  };

  return (
    <main className="mx-auto flex min-h-screen max-w-lg flex-col justify-center px-4 py-10">
      <div className="rounded-2xl border border-border bg-card p-6 shadow-sm">
        <div className="flex items-center gap-2.5">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-600/10 text-indigo-600">
            <Headphones className="h-5 w-5" />
          </div>
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wider text-indigo-600">
              VoiceBridge AI · Listener View
            </p>
            <h1 className="text-lg font-bold text-foreground">
              {roomInfo ? roomInfo.title : `Tham gia phòng #${rawRoomCode}`}
            </h1>
          </div>
        </div>

        {/* Mandatory AI Consent Banner (FR-107) */}
        <div
          role="note"
          className="mt-4 flex items-start gap-2 rounded-xl border border-indigo-200 bg-indigo-50/70 px-3.5 py-2.5 text-xs text-indigo-900"
        >
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-indigo-600" />
          <span>
            Phiên này đang được phiên dịch và có thể lưu biên bản tự động bằng AI theo chính sách
            quyền riêng tư.
          </span>
        </div>

        {isChecking && (
          <div className="flex items-center justify-center gap-2 py-12 text-sm text-muted-foreground">
            <Loader2 className="h-5 w-5 animate-spin text-indigo-600" />
            <span>Đang kiểm tra mã phòng...</span>
          </div>
        )}

        {!isChecking && checkError && (
          <div
            role="alert"
            className="mt-5 rounded-xl border border-destructive/30 bg-destructive/10 p-4 text-xs font-medium text-destructive"
          >
            {checkError}
          </div>
        )}

        {!isChecking && roomInfo && !joinedSession && (
          <form onSubmit={(e) => void handleJoinSubmit(e)} className="mt-5 space-y-4">
            <div className="flex items-center justify-between rounded-xl bg-muted/40 px-3.5 py-2.5 text-xs">
              <span className="text-muted-foreground">
                Mã phòng: <strong className="font-mono text-foreground">{roomInfo.roomCode}</strong>
              </span>
              <span className="inline-flex items-center gap-1 font-semibold text-foreground">
                <Users className="h-3.5 w-3.5 text-indigo-600" />
                {roomInfo.activeListeners}/{roomInfo.maxListeners}
              </span>
            </div>

            <div className="space-y-1.5">
              <label htmlFor="guest-display-name" className="block text-xs font-semibold text-foreground">
                Tên hiển thị của bạn
              </label>
              <input
                id="guest-display-name"
                type="text"
                required
                maxLength={64}
                placeholder="VD: Minh Nguyễn"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                className="h-10 w-full rounded-xl border border-border bg-background px-3.5 text-sm text-foreground outline-none focus:border-indigo-600"
              />
            </div>

            {roomInfo.requiresPasscode && (
              <div className="space-y-1.5">
                <label
                  htmlFor="guest-passcode"
                  className="inline-flex items-center gap-1 text-xs font-semibold text-foreground"
                >
                  <Lock className="h-3.5 w-3.5 text-amber-600" />
                  <span>Mật khẩu phòng</span>
                </label>
                <input
                  id="guest-passcode"
                  type="password"
                  required
                  placeholder="Nhập mật khẩu do Host cung cấp"
                  value={passcode}
                  onChange={(e) => setPasscode(e.target.value)}
                  className="h-10 w-full rounded-xl border border-border bg-background px-3.5 text-sm text-foreground outline-none focus:border-indigo-600"
                />
              </div>
            )}

            <div className="space-y-1.5">
              <label htmlFor="guest-lang" className="block text-xs font-semibold text-foreground">
                Ngôn ngữ muốn nghe
              </label>
              <select
                id="guest-lang"
                value={preferredLang}
                onChange={(e) => setPreferredLang(e.target.value)}
                className="h-10 w-full rounded-xl border border-border bg-background px-3 text-sm text-foreground outline-none focus:border-indigo-600"
              >
                {roomInfo.targetLangs.map((lang) => (
                  <option key={lang.code} value={lang.code}>
                    {lang.code} {lang.ttsSupported ? "· Có giọng đọc AI (TTS)" : "· Chỉ phụ đề"}
                  </option>
                ))}
              </select>
            </div>

            {joinError && (
              <p
                role="alert"
                className="rounded-xl bg-destructive/10 px-3.5 py-2.5 text-xs font-medium text-destructive"
              >
                {joinError}
              </p>
            )}

            <button
              type="submit"
              disabled={isJoining || roomInfo.isFull || !displayName.trim()}
              className="inline-flex h-10 w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
            >
              {isJoining && <Loader2 className="h-4 w-4 animate-spin" />}
              <span>{roomInfo.isFull ? "Phòng đã đạt sĩ số tối đa" : "Tham gia phòng ngay"}</span>
            </button>
          </form>
        )}

        {joinedSession && (
          <div className="mt-5 space-y-4">
            {roomEndedNotice && (
              <div
                role="alert"
                className="rounded-xl border border-amber-300 bg-amber-50 p-3.5 text-xs font-semibold text-amber-900"
              >
                {roomEndedNotice}
              </div>
            )}
            <div
              role="status"
              className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-xs text-emerald-800"
            >
              <p className="font-bold">Đã kết nối vào phòng #{joinedSession.roomCode}</p>
              <p className="mt-1">
                Xin chào <strong>{joinedSession.displayName}</strong> · Kênh ngôn ngữ:{" "}
                <span className="font-mono font-semibold">{preferredLang}</span> · Đang nghe:{" "}
                <strong>{activeListeners}</strong> người.
              </p>
            </div>

            <div className="flex items-center justify-between rounded-xl border border-border bg-muted/30 p-4">
              <div>
                <p className="text-xs font-semibold text-foreground">Giọng đọc AI (Neural TTS)</p>
                <p className="text-[11px] text-muted-foreground">
                  {isTtsAvailable
                    ? "Chỉ kích hoạt TTS khi bạn bật loa để tối ưu chi phí cho Host."
                    : "Gói hiện tại hoặc ngôn ngữ này chỉ hỗ trợ phụ đề văn bản."}
                </p>
              </div>
              <button
                type="button"
                disabled={!isTtsAvailable || Boolean(roomEndedNotice)}
                onClick={() => void handleToggleTts()}
                className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-border bg-background px-3.5 text-xs font-semibold text-foreground hover:bg-muted disabled:cursor-not-allowed disabled:opacity-50"
              >
                {ttsEnabled ? (
                  <>
                    <Volume2 className="h-4 w-4 text-emerald-600" />
                    <span>Đang bật loa</span>
                  </>
                ) : (
                  <>
                    <VolumeX className="h-4 w-4 text-muted-foreground" />
                    <span>Đang tắt loa</span>
                  </>
                )}
              </button>
            </div>
          </div>
        )}
      </div>
    </main>
  );
}
