"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useParams } from "next/navigation";
import { Headphones, Info, Loader2, Lock, Users, Volume2, VolumeX } from "lucide-react";
import { ApiError } from "@/lib/api-client";
import { formatSessionElapsed } from "@/lib/transcript-time";
import type { SubtitleSegmentPayload } from "@/lib/audio-ingest-client";
import { AdaptiveAudioQueue, resolveTtsSegmentAudioUrl } from "@/lib/adaptive-audio-queue";
import {
  LiveTranscriptFeed,
  type LiveTranscriptSegment,
} from "@/components/rooms/live-transcript-feed";
import {
  type JoinRoomResponse,
  type RoomCheckResponse,
  checkRoomCode,
  getRoomTranscripts,
  joinRoom,
  sendListenerHeartbeat,
} from "@/lib/room-api";
import { SubtitleSubscriber } from "@/lib/subtitle-subscriber";

const HEARTBEAT_INTERVAL_MS = 15_000;
const MAX_SEGMENTS_PER_LANG = 200;

function mergeTranscriptSegments(
  prev: LiveTranscriptSegment[],
  incoming: LiveTranscriptSegment[]
): LiveTranscriptSegment[] {
  const merged = [...prev];
  for (const seg of incoming) {
    const idx = merged.findIndex(
      (item) => item.segmentId === seg.segmentId && item.targetLang === seg.targetLang
    );
    if (idx === -1) {
      merged.push(seg);
    } else if (seg.isFinal || !merged[idx].isFinal) {
      merged[idx] = seg;
    }
  }
  const byLang = new Map<string, LiveTranscriptSegment[]>();
  for (const item of merged) {
    const bucket = byLang.get(item.targetLang) ?? [];
    bucket.push(item);
    byLang.set(item.targetLang, bucket);
  }
  const result: LiveTranscriptSegment[] = [];
  for (const bucket of byLang.values()) {
    bucket.sort((a, b) => a.seqStart - b.seqStart);
    result.push(...bucket.slice(-MAX_SEGMENTS_PER_LANG));
  }
  return result;
}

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
  const [degradationNotice, setDegradationNotice] = useState<string | null>(null);
  const [roomEndedNotice, setRoomEndedNotice] = useState<string | null>(null);
  const [liveSegments, setLiveSegments] = useState<LiveTranscriptSegment[]>([]);
  const subscriberRef = useRef<SubtitleSubscriber | null>(null);
  const audioQueueRef = useRef<AdaptiveAudioQueue | null>(null);
  const historyReqIdRef = useRef(0);
  // Kept in sync every render so the long-lived onSubtitleSegment callback (defined inside an
  // effect that does not re-run on every ttsEnabled/preferredLang change) always reads current values.
  const ttsEnabledRef = useRef(ttsEnabled);
  ttsEnabledRef.current = ttsEnabled;
  // Same fallback as activeLang/initialLang below: preferredLang starts empty until the user
  // explicitly switches language, so fall back to the room's default for this listener.
  const activePreferredLang = preferredLang || joinedSession?.preferredLang || "";
  const preferredLangRef = useRef(activePreferredLang);
  preferredLangRef.current = activePreferredLang;
  const isMountedRef = useRef(true);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  const upsertLiveSegment = useCallback((payload: SubtitleSegmentPayload) => {
    const timestampLabel = formatSessionElapsed(payload.startTimeMs);
    setLiveSegments((prev) =>
      mergeTranscriptSegments(prev, [
        {
          segmentId: payload.segmentId,
          seqStart: payload.seqStart,
          isFinal: payload.isFinal,
          sourceLang: payload.sourceLang,
          sourceText: payload.sourceText,
          targetLang: payload.targetLang,
          translatedText: payload.translatedText,
          timestampLabel,
        },
      ])
    );
  }, []);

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

  // Subscribe to realtime SUBTITLE_SEGMENT fan-out and hydrate prior Final segments on join/F5.
  useEffect(() => {
    if (!joinedSession || roomEndedNotice) {
      return;
    }
    const initialLang = preferredLang || joinedSession.preferredLang;
    let cancelled = false;

    const hydrateHistory = async () => {
      const reqId = ++historyReqIdRef.current;
      try {
        const history = await getRoomTranscripts(
          joinedSession.roomId,
          { lang: initialLang },
          joinedSession.ephemeralToken
        );
        if (cancelled || !isMountedRef.current || reqId !== historyReqIdRef.current) {
          return;
        }
        setLiveSegments((prev) =>
          mergeTranscriptSegments(
            prev,
            history.segments.map((seg) => ({
              segmentId: seg.segmentId,
              seqStart: seg.seqStart,
              isFinal: seg.isFinal,
              sourceLang: seg.sourceLang,
              sourceText: seg.sourceText,
              targetLang: seg.targetLang,
              translatedText: seg.translatedText,
              timestampLabel: formatSessionElapsed(seg.startTimeMs),
            }))
          )
        );
      } catch {
        // Non-fatal: live WebSocket subtitles continue even if history sync fails.
      }
    };
    void hydrateHistory();

    const subscriber = new SubtitleSubscriber({
      roomId: joinedSession.roomId,
      token: joinedSession.ephemeralToken,
      lang: initialLang,
      callbacks: {
        onSubtitleSegment: (payload) => {
          upsertLiveSegment(payload);
          const audioUrl = resolveTtsSegmentAudioUrl(payload, {
            ttsEnabled: ttsEnabledRef.current,
            preferredLang: preferredLangRef.current,
          });
          if (audioUrl) {
            audioQueueRef.current ??= new AdaptiveAudioQueue();
            audioQueueRef.current.enqueue(audioUrl);
          }
        },
        onGracefulDegradation: (message) => {
          setTtsEnabled(false);
          audioQueueRef.current?.clear();
          setDegradationNotice(message);
        },
        onQuotaExhausted: (message) => {
          setTtsEnabled(false);
          audioQueueRef.current?.clear();
          setRoomEndedNotice(message);
        },
      },
    });
    subscriberRef.current = subscriber;
    subscriber.connect();

    return () => {
      cancelled = true;
      subscriber.disconnect();
      if (subscriberRef.current === subscriber) {
        subscriberRef.current = null;
      }
      audioQueueRef.current?.destroy();
      audioQueueRef.current = null;
    };
    // Intentionally keyed on joinedSession & roomEndedNotice so language switches reuse the open WS.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [joinedSession, roomEndedNotice, upsertLiveSegment]);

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

  const selectedLangOption = (roomInfo ?? joinedSession?.room)?.targetLangs.find(
    (l) => l.code === preferredLang
  );
  const isTtsAvailable = Boolean(selectedLangOption?.ttsSupported);

  const handleSelectLang = async (nextLang: string) => {
    setPreferredLang(nextLang);
    const nextOption = (roomInfo ?? joinedSession?.room)?.targetLangs.find(
      (l) => l.code === nextLang
    );
    const nextTts = Boolean(nextOption?.ttsSupported) && ttsEnabled;
    if (nextTts !== ttsEnabled) {
      setTtsEnabled(nextTts);
    }
    // Switching language invalidates any audio already queued for the old channel.
    audioQueueRef.current?.clear();
    if (!joinedSession || roomEndedNotice) {
      return;
    }
    subscriberRef.current?.switchLanguage(nextLang);
    const reqId = ++historyReqIdRef.current;
    void getRoomTranscripts(
      joinedSession.roomId,
      { lang: nextLang },
      joinedSession.ephemeralToken
    )
      .then((history) => {
        if (!isMountedRef.current || reqId !== historyReqIdRef.current) {
          return;
        }
        setLiveSegments((prev) =>
          mergeTranscriptSegments(
            prev,
            history.segments.map((seg) => ({
              segmentId: seg.segmentId,
              seqStart: seg.seqStart,
              isFinal: seg.isFinal,
              sourceLang: seg.sourceLang,
              sourceText: seg.sourceText,
              targetLang: seg.targetLang,
              translatedText: seg.translatedText,
              timestampLabel: formatSessionElapsed(seg.startTimeMs),
            }))
          )
        );
      })
      .catch(() => undefined);
    try {
      const res = await sendListenerHeartbeat(
        joinedSession.roomId,
        joinedSession.ephemeralToken,
        { preferredLang: nextLang, ttsEnabled: nextTts }
      );
      setActiveListeners(res.activeListeners);
    } catch (error) {
      if (
        error instanceof ApiError &&
        (error.status === 400 || error.status === 404 || error.status === 410)
      ) {
        setRoomEndedNotice("Phòng dịch đã kết thúc bởi Host.");
      }
    }
  };

  const handleToggleTts = async () => {
    if (!joinedSession || !isTtsAvailable || roomEndedNotice) {
      return;
    }
    const nextValue = !ttsEnabled;
    setTtsEnabled(nextValue);
    if (!nextValue) {
      audioQueueRef.current?.clear();
    }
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

  if (joinedSession) {
    const activeRoom = roomInfo ?? joinedSession.room;
    const activeLang = preferredLang || joinedSession.preferredLang;

    return (
      <main className="flex min-h-screen flex-col bg-background lg:h-screen lg:overflow-hidden">
        {/* Compact Listener Top Bar */}
        <header className="shrink-0 border-b border-border bg-card px-4 py-2.5">
          <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-3">
            <div className="flex min-w-0 items-center gap-2.5">
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-indigo-600/10 text-indigo-600">
                <Headphones className="h-4 w-4" />
              </div>
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h1 className="truncate text-base font-bold text-foreground">
                    {activeRoom.title}
                  </h1>
                  <span className="rounded bg-muted px-2 py-0.5 font-mono text-[11px] font-bold text-foreground">
                    #{joinedSession.roomCode}
                  </span>
                </div>
                <p role="status" className="text-[11px] text-emerald-700">
                  Đã kết nối vào phòng #{joinedSession.roomCode} ·{" "}
                  <strong>{joinedSession.displayName}</strong> · Kênh{" "}
                  <span className="font-mono font-semibold">{activeLang}</span> · Đang nghe:{" "}
                  <strong>{activeListeners}</strong> người
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={!isTtsAvailable || Boolean(roomEndedNotice)}
                onClick={() => void handleToggleTts()}
                title={
                  isTtsAvailable
                    ? "Bật hoặc tắt giọng đọc AI (Neural TTS)"
                    : "Gói hiện tại hoặc ngôn ngữ này chỉ hỗ trợ phụ đề văn bản"
                }
                className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-border bg-background px-3.5 text-xs font-semibold text-foreground hover:bg-muted disabled:cursor-not-allowed disabled:opacity-50"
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

          {/* Slim 1-line AI Consent Banner (FR-107) */}
          <div
            role="note"
            className="mx-auto mt-2 flex max-w-[1600px] items-center gap-2 rounded-lg border border-indigo-200 bg-indigo-50/70 px-3 py-1.5 text-[11px] text-indigo-900"
          >
            <Info className="h-3.5 w-3.5 shrink-0 text-indigo-600" />
            <span>
              Phiên này đang được phiên dịch và có thể lưu biên bản tự động bằng AI theo chính sách
              quyền riêng tư.
            </span>
          </div>

          {degradationNotice && !roomEndedNotice && (
            <div
              role="status"
              className="mx-auto mt-2 max-w-[1600px] rounded-lg border border-orange-300 bg-orange-50 px-3 py-2 text-xs font-medium text-orange-900"
            >
              {degradationNotice}
            </div>
          )}

          {roomEndedNotice && (
            <div
              role="alert"
              className="mx-auto mt-2 max-w-[1600px] rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs font-semibold text-amber-900"
            >
              {roomEndedNotice}
            </div>
          )}
        </header>

        {/* Full-Height 50/50 Split-Screen Transcript Workspace */}
        <div className="mx-auto flex min-h-0 w-full max-w-[1600px] flex-1 p-3 sm:p-4">
          <LiveTranscriptFeed
            segments={liveSegments}
            sourceLang={activeRoom.sourceLang}
            targetLangs={activeRoom.targetLangs.map((l) => l.code)}
            selectedLang={activeLang}
            onSelectLang={(lang) => void handleSelectLang(lang)}
            roomStatus={roomEndedNotice ? "ENDED" : activeRoom.status}
          />
        </div>
      </main>
    );
  }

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
      </div>
    </main>
  );
}
