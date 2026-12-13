"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { usePathname } from "next/navigation";
import { Headphones, Info, Loader2, Lock, Users, Volume2, VolumeX } from "lucide-react";
import { apiErrorMessage } from "@/lib/api-base";
import type { SubtitleSegmentPayload } from "@/lib/audio-ingest-client";
import { mergeTranscriptSegments, toLiveTranscriptSegment } from "@/lib/live-transcript-segments";
import {
  AdaptiveAudioQueue,
  prefetchAudioAsObjectUrl,
  resolveTtsSegmentAudioUrl,
} from "@/lib/adaptive-audio-queue";
import { LanguageSwitcher } from "@/components/layout/language-switcher";
import { ListenerTranscriptDownload } from "@/components/rooms/listener-transcript-download";
import {
  LiveTranscriptFeed,
  type LiveTranscriptSegment,
} from "@/components/rooms/live-transcript-feed";
import { getCurrentLocale } from "@/lib/i18n/locale-store";
import { roomsMessages } from "@/lib/i18n/messages/rooms";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { translateFromDictionary } from "@/lib/i18n/translate";
import {
  type JoinRoomResponse,
  type RoomCheckResponse,
  checkRoomCode,
  getAllRoomTranscriptsAfter,
  isRoomGoneError,
  joinRoom,
  sendListenerHeartbeat,
} from "@/lib/room-api";
import {
  createListenerSubscriber,
  type ListenerSubscriber,
} from "@/lib/listener-subscriber";
import {
  type SpeakerStatus,
  type SubscriberConnectionState,
} from "@/lib/subtitle-subscriber";
import { pathSegmentAt } from "@/lib/route-segment";

const HEARTBEAT_INTERVAL_MS = 15_000;
function safeDecodeRoomCode(raw: string): string {
  try {
    return decodeURIComponent(raw);
  } catch {
    return raw;
  }
}

export default function GuestRoomJoinPage() {
  const t = useDomainTranslator(roomsMessages);
  // Read from the URL, not useParams: the static export serves one placeholder page for every code.
  const rawRoomCode = safeDecodeRoomCode(pathSegmentAt(usePathname(), 1));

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
  const [subscriberState, setSubscriberState] = useState<SubscriberConnectionState>("CONNECTING");
  const [subscriberError, setSubscriberError] = useState<string | null>(null);
  const [reconnectNonce, setReconnectNonce] = useState(0);
  const [liveSegments, setLiveSegments] = useState<LiveTranscriptSegment[]>([]);
  const [speakerStatus, setSpeakerStatus] = useState<SpeakerStatus>("ONLINE");
  // Live room status from ROOM_STATE_CHANGED; null until the first change after joining.
  const [liveRoomStatus, setLiveRoomStatus] = useState<string | null>(null);
  const [pauseReason, setPauseReason] = useState<string | null>(null);
  // Highest backfillVersion seen; a higher one means backfilled sentences were added.
  const backfillVersionRef = useRef<number | null>(null);
  // Set until a full (afterSeq 0) history load lands: a newer hydrate supersedes older ones,
  // and an incremental one could never return backfilled rows (lower seqStart).
  const fullRehydratePendingRef = useRef(false);
  const subscriberRef = useRef<ListenerSubscriber | null>(null);
  const audioQueueRef = useRef<AdaptiveAudioQueue | null>(null);
  const ensureAudioQueue = useCallback((): AdaptiveAudioQueue => {
    audioQueueRef.current ??= new AdaptiveAudioQueue(undefined, {
      prefetch: prefetchAudioAsObjectUrl,
    });
    return audioQueueRef.current;
  }, []);
  useEffect(
    () => () => {
      audioQueueRef.current?.destroy();
      audioQueueRef.current = null;
    },
    []
  );
  const historyReqIdRef = useRef(0);
  const ephemeralTokenRef = useRef("");

  useEffect(() => {
    ephemeralTokenRef.current = joinedSession?.ephemeralToken ?? "";
  }, [joinedSession]);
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
    setLiveSegments((prev) => mergeTranscriptSegments(prev, [toLiveTranscriptSegment(payload)]));
  }, []);

  useEffect(() => {
    if (!rawRoomCode) {
      setIsChecking(false);
      setCheckError(
        translateFromDictionary(roomsMessages, getCurrentLocale(), "guest.invalidRoomCode")
      );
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
            apiErrorMessage(
              error,
              translateFromDictionary(roomsMessages, getCurrentLocale(), "guest.checkRoomError")
            )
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

  const hydrateHistory = useCallback(
    async (
      targetLang: string,
      options?: { tokenOverride?: string; afterSeq?: number }
    ) => {
      if (!joinedSession) {
        return;
      }
      const token =
        options?.tokenOverride || ephemeralTokenRef.current || joinedSession.ephemeralToken;
      const reqId = ++historyReqIdRef.current;
      const afterSeq = fullRehydratePendingRef.current ? 0 : (options?.afterSeq ?? 0);
      try {
        const segments = await getAllRoomTranscriptsAfter(
          joinedSession.roomId,
          { lang: targetLang, afterSeq },
          token
        );
        if (!isMountedRef.current || reqId !== historyReqIdRef.current) {
          return;
        }
        if (afterSeq === 0) {
          fullRehydratePendingRef.current = false;
        }
        if (segments.length > 0) {
          const maxSeq = segments.reduce((acc, seg) => Math.max(acc, seg.seqStart), 0);
          subscriberRef.current?.noteFinalSeq(maxSeq);
        }
        const normalized = segments.map((seg) =>
          toLiveTranscriptSegment({
            ...seg,
            translatedText: seg.translatedText || seg.sourceText,
          })
        );
        setLiveSegments((prev) => mergeTranscriptSegments(prev, normalized));
      } catch {
        // Non-fatal: live WebSocket subtitles continue even if history sync fails.
      }
    },
    [joinedSession]
  );

  /** Record a backfillVersion; true when it is newer than one already known (rehydrate). */
  const noteBackfillVersion = (version: number): boolean => {
    const known = backfillVersionRef.current;
    if (known !== null && version <= known) {
      return false;
    }
    backfillVersionRef.current = version;
    // The first value only sets the baseline: the join-time history load already has it all.
    if (known === null) {
      return false;
    }
    fullRehydratePendingRef.current = true;
    return true;
  };

  // Subscribe to realtime SUBTITLE_SEGMENT fan-out and hydrate prior Final segments on join/F5.
  useEffect(() => {
    if (!joinedSession || roomEndedNotice) {
      return;
    }
    const initialLang = preferredLang || joinedSession.preferredLang;
    setSubscriberState("CONNECTING");
    setSubscriberError(null);
    let cancelled = false;

    void hydrateHistory(initialLang, { tokenOverride: ephemeralTokenRef.current || joinedSession.ephemeralToken });

    const subscriber = createListenerSubscriber({
      roomId: joinedSession.roomId,
      realtime: joinedSession.realtime ?? null,
      getToken: async (options) => {
        if (!options?.forceRefresh) {
          return ephemeralTokenRef.current || joinedSession.ephemeralToken;
        }
        try {
          const refreshed = await joinRoom({
            roomCode: joinedSession.roomCode,
            passcode: roomInfo?.requiresPasscode ? passcode.trim() : null,
            displayName: joinedSession.displayName,
            preferredLang: preferredLangRef.current || undefined,
          });
          if (!cancelled && isMountedRef.current) {
            ephemeralTokenRef.current = refreshed.ephemeralToken;
            setActiveListeners(refreshed.room.activeListeners);
            if (ttsEnabledRef.current) {
              void sendListenerHeartbeat(refreshed.roomId, refreshed.ephemeralToken, {
                preferredLang: preferredLangRef.current || refreshed.preferredLang,
                ttsEnabled: true,
              }).catch(() => undefined);
            }
          }
          return refreshed.ephemeralToken;
        } catch {
          return null;
        }
      },
      lang: initialLang,
      callbacks: {
        onStateChange: (nextState) => {
          setSubscriberState(nextState);
          if (nextState === "CONNECTED" || nextState === "RECONNECTING") {
            setSubscriberError(null);
          }
        },
        onSubscribed: (_lang, info) => {
          if (info?.speakerStatus) {
            setSpeakerStatus(info.speakerStatus);
          }
          if (info?.roomStatus) {
            setLiveRoomStatus(info.roomStatus);
            if (info.roomStatus !== "PAUSED") {
              setPauseReason(null);
            }
          }
          if (info?.backfillVersion !== undefined && noteBackfillVersion(info.backfillVersion)) {
            // Full rehydrate below picks up both missed Finals and backfilled sentences.
            void hydrateHistory(preferredLangRef.current || initialLang, { afterSeq: 0 });
            return;
          }
          if (info?.isReconnect && !info.serverCatchUp) {
            void hydrateHistory(preferredLangRef.current || initialLang, {
              afterSeq: info.afterSeq,
            });
          }
        },
        onSpeakerStatus: (status) => {
          setSpeakerStatus(status);
        },
        onBackfillCompleted: (version) => {
          if (noteBackfillVersion(version)) {
            void hydrateHistory(preferredLangRef.current || initialLang, { afterSeq: 0 });
          }
        },
        onRoomStateChanged: (status, reason) => {
          setLiveRoomStatus(status);
          setPauseReason(status === "PAUSED" ? (reason ?? null) : null);
        },
        onCatchUpTruncated: (nextAfterSeq) => {
          void hydrateHistory(preferredLangRef.current || initialLang, {
            afterSeq: nextAfterSeq,
          });
        },
        onSubtitleSegment: (payload) => {
          upsertLiveSegment(payload);
          if (!payload.replay && !payload.backfill) {
            // Live speech proves the speaker is back even if a SPEAKER_STATUS was missed.
            setSpeakerStatus("ONLINE");
          }
          const audioUrl = resolveTtsSegmentAudioUrl(payload, {
            ttsEnabled: ttsEnabledRef.current,
            preferredLang: preferredLangRef.current,
          });
          if (audioUrl) {
            ensureAudioQueue().enqueue(audioUrl);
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
        onRoomEnded: (message) => {
          setTtsEnabled(false);
          audioQueueRef.current?.clear();
          setRoomEndedNotice(message);
        },
        onError: (message) => {
          setSubscriberError(message);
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
      // Keep the queue (and its iOS-unlocked audio element) across reconnects; only drop clips.
      audioQueueRef.current?.clear();
    };
    // Intentionally keyed on joinedSession, roomEndedNotice & reconnectNonce so language switches reuse the open WS.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [joinedSession, roomEndedNotice, reconnectNonce, upsertLiveSegment, hydrateHistory]);

  // Keep presence alive every 15s while connected; stop immediately if the room ends.
  useEffect(() => {
    if (!joinedSession || roomEndedNotice) {
      return;
    }
    const tick = async () => {
      try {
        const res = await sendListenerHeartbeat(
          joinedSession.roomId,
          ephemeralTokenRef.current || joinedSession.ephemeralToken,
          {
            preferredLang: preferredLang || joinedSession.preferredLang,
            ttsEnabled,
          }
        );
        setActiveListeners(res.activeListeners);
      } catch (error) {
        if (isRoomGoneError(error)) {
          setRoomEndedNotice(
            translateFromDictionary(roomsMessages, getCurrentLocale(), "guest.roomEndedByHost")
          );
        }
      }
    };
    const timer = window.setInterval(() => {
      void tick();
    }, HEARTBEAT_INTERVAL_MS);
    const onVisibilityChange = () => {
      if (document.visibilityState === "visible") {
        void tick();
      }
    };
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibilityChange);
    };
  }, [joinedSession, preferredLang, ttsEnabled, roomEndedNotice]);

  const handleJoinSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    // Synchronous, inside the submit gesture: unlocks audio playback on iOS Safari.
    ensureAudioQueue().unlock();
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
      setJoinError(apiErrorMessage(error, t("guest.joinError")));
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
    void hydrateHistory(nextLang);
    try {
      const res = await sendListenerHeartbeat(
        joinedSession.roomId,
        ephemeralTokenRef.current || joinedSession.ephemeralToken,
        {
          preferredLang: nextLang,
          ttsEnabled: nextTts,
        }
      );
      setActiveListeners(res.activeListeners);
    } catch (error) {
      if (isRoomGoneError(error)) {
        setRoomEndedNotice(t("guest.roomEndedByHost"));
      }
    }
  };

  const handleToggleTts = async () => {
    if (!joinedSession || !isTtsAvailable || roomEndedNotice) {
      return;
    }
    const nextValue = !ttsEnabled;
    setTtsEnabled(nextValue);
    if (nextValue) {
      // Synchronous, inside the click gesture: unlocks audio playback on iOS Safari.
      ensureAudioQueue().unlock();
    } else {
      audioQueueRef.current?.clear();
    }
    try {
      const res = await sendListenerHeartbeat(
        joinedSession.roomId,
        ephemeralTokenRef.current || joinedSession.ephemeralToken,
        {
          preferredLang: preferredLang || joinedSession.preferredLang,
          ttsEnabled: nextValue,
        }
      );
      setActiveListeners(res.activeListeners);
    } catch (error) {
      if (isRoomGoneError(error)) {
        setRoomEndedNotice(t("guest.roomEndedByHost"));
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
                {subscriberState === "ERROR" || subscriberState === "DISCONNECTED" ? (
                  <p role="status" className="text-[11px] font-medium text-destructive">
                    {t("guest.statusError", { roomCode: joinedSession.roomCode })}
                  </p>
                ) : subscriberState === "OFFLINE" ? (
                  <p role="status" className="text-[11px] font-medium text-amber-700">
                    {t("guest.statusOffline", { roomCode: joinedSession.roomCode })}
                  </p>
                ) : subscriberState === "RECONNECTING" ? (
                  <p role="status" className="text-[11px] font-medium text-amber-700">
                    {t("guest.statusReconnecting", { roomCode: joinedSession.roomCode })}
                  </p>
                ) : subscriberState === "CONNECTING" ? (
                  <p role="status" className="text-[11px] font-medium text-muted-foreground">
                    {t("guest.statusConnecting", { roomCode: joinedSession.roomCode })}
                  </p>
                ) : (
                  <p role="status" className="text-[11px] text-emerald-700">
                    {t("guest.connectedStatusPrefix", { roomCode: joinedSession.roomCode })}{" "}
                    <strong>{joinedSession.displayName}</strong> · {t("guest.channelLabel")}{" "}
                    <span className="font-mono font-semibold">{activeLang}</span> ·{" "}
                    {t("guest.listeningLabel")} <strong>{activeListeners}</strong>{" "}
                    {t("guest.listenersUnit")}
                  </p>
                )}
              </div>
            </div>

            <div className="flex items-center gap-2">
              <LanguageSwitcher />
              <button
                type="button"
                disabled={!isTtsAvailable || Boolean(roomEndedNotice)}
                onClick={() => void handleToggleTts()}
                title={
                  isTtsAvailable
                    ? t("guest.ttsTitleSupported")
                    : t("guest.ttsTitleUnsupported")
                }
                className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-border bg-background px-3.5 text-xs font-semibold text-foreground hover:bg-muted disabled:cursor-not-allowed disabled:opacity-50"
              >
                {ttsEnabled ? (
                  <>
                    <Volume2 className="h-4 w-4 text-emerald-600" />
                    <span>{t("guest.ttsOn")}</span>
                  </>
                ) : (
                  <>
                    <VolumeX className="h-4 w-4 text-muted-foreground" />
                    <span>{t("guest.ttsOff")}</span>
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
            <span>{t("guest.consentBanner")}</span>
          </div>

          {!roomEndedNotice &&
            (subscriberState === "OFFLINE" || subscriberState === "ERROR" || subscriberError) && (
              <div
                role="alert"
                className="mx-auto mt-2 flex max-w-[1600px] items-center justify-between gap-2 rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs font-medium text-destructive"
              >
                <span>
                  {subscriberError ||
                    t("guest.statusOffline", { roomCode: joinedSession.roomCode })}
                </span>
                {subscriberState === "OFFLINE" && (
                  <button
                    type="button"
                    onClick={() => subscriberRef.current?.retryNow()}
                    className="shrink-0 rounded-md border border-destructive/40 bg-background px-2.5 py-1 text-[11px] font-semibold text-destructive hover:bg-destructive/10"
                  >
                    {t("guest.retryNow")}
                  </button>
                )}
                {subscriberState === "ERROR" && (
                  <button
                    type="button"
                    onClick={() => {
                      void (async () => {
                        try {
                          // Re-admit listener presence in Redis before opening a new subscribe WS (4403).
                          const hb = await sendListenerHeartbeat(
                            joinedSession.roomId,
                            ephemeralTokenRef.current || joinedSession.ephemeralToken,
                            {
                              preferredLang: preferredLangRef.current || joinedSession.preferredLang,
                              ttsEnabled: ttsEnabledRef.current,
                            }
                          );
                          setActiveListeners(hb.activeListeners);
                        } catch (error) {
                          if (isRoomGoneError(error)) {
                            setTtsEnabled(false);
                            audioQueueRef.current?.clear();
                            setRoomEndedNotice(t("guest.roomEndedByHost"));
                            return;
                          }
                        }
                        setSubscriberError(null);
                        setReconnectNonce((n) => n + 1);
                      })();
                    }}
                    className="shrink-0 rounded-md border border-destructive/40 bg-background px-2.5 py-1 text-[11px] font-semibold text-destructive hover:bg-destructive/10"
                  >
                    {t("guest.reconnect")}
                  </button>
                )}
              </div>
            )}

          {!roomEndedNotice && speakerStatus === "RECONNECTING" && (
            <div
              role="status"
              data-testid="speaker-reconnecting-banner"
              className="mx-auto mt-2 flex max-w-[1600px] items-center gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs font-medium text-amber-900"
            >
              <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin" />
              <span>{t("guest.speakerReconnecting")}</span>
            </div>
          )}

          {!roomEndedNotice && (liveRoomStatus ?? activeRoom.status) === "PAUSED" && (
            <div
              role="status"
              data-testid="room-paused-notice"
              className="mx-auto mt-2 max-w-[1600px] rounded-lg border border-border bg-muted px-3 py-2 text-xs font-medium text-foreground"
            >
              {pauseReason === "SPEAKER_OFFLINE"
                ? t("guest.roomPausedSpeakerOffline")
                : t("guest.roomPaused")}
            </div>
          )}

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
          {roomEndedNotice && (
            <div className="mx-auto mt-2 max-w-[1600px]">
              <ListenerTranscriptDownload
                roomId={joinedSession.roomId}
                ephemeralToken={joinedSession.ephemeralToken}
              />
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
            roomStatus={roomEndedNotice ? "ENDED" : (liveRoomStatus ?? activeRoom.status)}
          />
        </div>
      </main>
    );
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-lg flex-col justify-center px-4 py-10">
      <div className="rounded-2xl border border-border bg-card p-6 shadow-sm">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-600/10 text-indigo-600">
              <Headphones className="h-5 w-5" />
            </div>
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-wider text-indigo-600">
                {t("guest.listenerViewEyebrow")}
              </p>
              <h1 className="text-lg font-bold text-foreground">
                {roomInfo
                  ? roomInfo.title
                  : t("guest.joinRoomTitleFallback", { roomCode: rawRoomCode })}
              </h1>
            </div>
          </div>
          <LanguageSwitcher />
        </div>

        {/* Mandatory AI Consent Banner (FR-107) */}
        <div
          role="note"
          className="mt-4 flex items-start gap-2 rounded-xl border border-indigo-200 bg-indigo-50/70 px-3.5 py-2.5 text-xs text-indigo-900"
        >
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-indigo-600" />
          <span>{t("guest.consentBanner")}</span>
        </div>

        {isChecking && (
          <div className="flex items-center justify-center gap-2 py-12 text-sm text-muted-foreground">
            <Loader2 className="h-5 w-5 animate-spin text-indigo-600" />
            <span>{t("guest.checkingRoom")}</span>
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
                {t("guest.roomCodeLabel")} <strong className="font-mono text-foreground">{roomInfo.roomCode}</strong>
              </span>
              <span className="inline-flex items-center gap-1 font-semibold text-foreground">
                <Users className="h-3.5 w-3.5 text-indigo-600" />
                {roomInfo.activeListeners}/{roomInfo.maxListeners}
              </span>
            </div>

            <div className="space-y-1.5">
              <label
                htmlFor="guest-display-name"
                className="block text-xs font-semibold text-foreground"
              >
                {t("guest.displayNameLabel")}
              </label>
              <input
                id="guest-display-name"
                type="text"
                required
                maxLength={64}
                placeholder={t("guest.displayNamePlaceholder")}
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
                  <span>{t("guest.passcodeLabel")}</span>
                </label>
                <input
                  id="guest-passcode"
                  type="password"
                  required
                  placeholder={t("guest.passcodePlaceholder")}
                  value={passcode}
                  onChange={(e) => setPasscode(e.target.value)}
                  className="h-10 w-full rounded-xl border border-border bg-background px-3.5 text-sm text-foreground outline-none focus:border-indigo-600"
                />
              </div>
            )}

            <div className="space-y-1.5">
              <label htmlFor="guest-lang" className="block text-xs font-semibold text-foreground">
                {t("guest.preferredLangLabel")}
              </label>
              <select
                id="guest-lang"
                value={preferredLang}
                onChange={(e) => setPreferredLang(e.target.value)}
                className="h-10 w-full rounded-xl border border-border bg-background px-3 text-sm text-foreground outline-none focus:border-indigo-600"
              >
                {roomInfo.targetLangs.map((lang) => (
                  <option key={lang.code} value={lang.code}>
                    {lang.code}{" "}
                    {lang.ttsSupported
                      ? t("guest.langOptionTts")
                      : t("guest.langOptionSubtitleOnly")}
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
              <span>{roomInfo.isFull ? t("guest.roomFullBtn") : t("guest.joinNowBtn")}</span>
            </button>
          </form>
        )}
      </div>
    </main>
  );
}
