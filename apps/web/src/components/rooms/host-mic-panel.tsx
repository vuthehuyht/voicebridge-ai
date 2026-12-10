"use client";

import React, { useCallback, useEffect, useImperativeHandle, useRef, useState } from "react";
import { Activity, Mic, MicOff, Monitor, RefreshCw, Wifi, WifiOff } from "lucide-react";
import { apiErrorMessage } from "@/lib/api-base";
import {
  AudioIngestClient,
  type BackfillProgressPayload,
  type BillingTickPayload,
  type IngestBufferStats,
  type IngestConnectionState,
  type QuotaExhaustedPayload,
  type SourceTranscriptPayload,
  type StreamAckPayload,
  type SubtitleSegmentPayload,
} from "@/lib/audio-ingest-client";
import { DEFAULT_RING_BUFFER_MAX_FRAMES } from "@/lib/audio-ring-buffer";
import { silentRefreshSession } from "@/lib/auth-refresh";
import { getAuthSession } from "@/lib/auth-storage";
import { roomsMessages } from "@/lib/i18n/messages/rooms";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { cn } from "@/lib/utils";

export type AudioInputSource = "mic" | "tab";

/** Lets Host Studio start capture from its own START/RESUME click (getDisplayMedia needs a user gesture). */
export interface HostMicPanelHandle {
  startCapture: () => void;
}

interface HostMicPanelProps {
  ref?: React.Ref<HostMicPanelHandle>;
  roomId: string;
  roomStatus: string;
  variant?: "card" | "toolbar" | "sidebar";
  onAutoPaused?: (message: string) => void;
  onSourceTranscript?: (payload: SourceTranscriptPayload) => void;
  onSubtitleSegment?: (payload: SubtitleSegmentPayload) => void;
  onBillingTick?: (payload: BillingTickPayload) => void;
  onGracefulDegradation?: (message: string) => void;
  onQuotaExhausted?: (payload: QuotaExhaustedPayload) => void;
  onPauseRoom?: () => Promise<void>;
  /** Ingest closed with 4409: re-read the room so PAUSED keeps the backlog and ENDED drops it. */
  onRoomNotActive?: () => void;
}

interface WorkletAudioFrameMessage {
  type: "AUDIO_FRAME";
  pcmBuffer: ArrayBuffer;
  isSpeech: boolean;
  rmsLevel: number;
  timestampMs: number;
}

interface IngestConnectionNoticeProps {
  wsState: IngestConnectionState;
  compact: boolean;
  bufferStats: IngestBufferStats;
  pauseBusy: boolean;
  pauseError: string | null;
  onRetryNow: () => void;
  onReconnect: () => void;
  onPauseRoom?: () => Promise<void>;
}

const INITIAL_BUFFER_STATS: IngestBufferStats = {
  bufferedFrames: 0,
  bufferedSeconds: 0,
  maxSeconds: DEFAULT_RING_BUFFER_MAX_FRAMES / 10,
  lostAudioRange: null,
};

const BACKFILL_DONE_DISMISS_MS = 5_000;

function formatClockHm(tsMs: number): string {
  const d = new Date(tsMs);
  const hh = String(d.getHours()).padStart(2, "0");
  const mm = String(d.getMinutes()).padStart(2, "0");
  return `${hh}:${mm}`;
}

/** Spec 04 §3.1: tell the Host while audio is not reaching the server and offer a retry. */
function IngestConnectionNotice({
  wsState,
  compact,
  bufferStats,
  pauseBusy,
  pauseError,
  onRetryNow,
  onReconnect,
  onPauseRoom,
}: IngestConnectionNoticeProps) {
  const t = useDomainTranslator(roomsMessages);
  const boxClass = compact
    ? "inline-flex flex-wrap items-center gap-2 rounded-lg px-2.5 py-1 text-[11px] font-medium"
    : "mt-4 flex flex-wrap items-center justify-between gap-2 rounded-xl px-4 py-2.5 text-xs font-medium";
  const buttonClass =
    "inline-flex items-center gap-1 rounded-md bg-indigo-600 px-2 py-0.5 text-[11px] font-semibold text-white hover:bg-indigo-700";

  if (wsState === "RECONNECTING") {
    return (
      <div
        role="status"
        data-testid="ingest-connection-notice"
        className={cn(boxClass, "border border-amber-300 bg-amber-50 text-amber-800")}
      >
        {bufferStats.bufferedSeconds > 0
          ? t("mic.reconnectingWithDuration", {
              seconds: Math.round(bufferStats.bufferedSeconds),
            })
          : t("mic.reconnecting")}
      </div>
    );
  }
  if (wsState === "OFFLINE" || wsState === "ERROR") {
    const offline = wsState === "OFFLINE";
    const nearFull =
      offline &&
      bufferStats.maxSeconds > 0 &&
      bufferStats.bufferedSeconds / bufferStats.maxSeconds >= 0.8;
    return (
      <div
        role="alertdialog"
        aria-label={t("mic.lostAudioTitle")}
        data-testid="ingest-connection-notice"
        className={cn(boxClass, "border border-destructive/30 bg-destructive/10 text-destructive")}
      >
        <div className="flex flex-col gap-0.5">
          <span>
            <strong>{t("mic.lostAudioTitle")}.</strong>{" "}
            {offline ? t("mic.lostAudioOfflineHint") : t("mic.lostAudioErrorHint")}
          </span>
          {offline && (
            <span data-testid="ingest-buffer-progress" className="text-[11px]">
              {t("mic.bufferProgress", {
                seconds: Math.round(bufferStats.bufferedSeconds),
                maxSeconds: Math.round(bufferStats.maxSeconds),
              })}
            </span>
          )}
          {nearFull && (
            <span data-testid="buffer-near-full-warning" className="text-[11px] font-semibold">
              {t("mic.bufferNearFull")}
            </span>
          )}
          {bufferStats.lostAudioRange !== null && (
            <span data-testid="lost-audio-warning" className="text-[11px] font-semibold">
              {t("mic.lostAudioWarning", {
                fromTime: formatClockHm(bufferStats.lostAudioRange.fromTs),
                toTime: formatClockHm(bufferStats.lostAudioRange.toTs),
              })}
            </span>
          )}
          {pauseError && (
            <span role="alert" data-testid="pause-room-error" className="text-[11px] font-semibold">
              {pauseError}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5">
          <button type="button" onClick={offline ? onRetryNow : onReconnect} className={buttonClass}>
            <RefreshCw className="h-3 w-3" />
            {offline ? t("mic.retryNow") : t("mic.reconnect")}
          </button>
          {offline && onPauseRoom && (
            <button
              type="button"
              data-testid="pause-room-offline-btn"
              disabled={pauseBusy}
              onClick={() => void onPauseRoom()}
              className="inline-flex items-center gap-1 rounded-md border border-destructive/40 bg-background px-2 py-0.5 text-[11px] font-semibold text-destructive hover:bg-destructive/10 disabled:opacity-50"
            >
              {t("mic.pauseRoomButton")}
            </button>
          )}
        </div>
      </div>
    );
  }
  return null;
}

interface IngestNoticesProps extends IngestConnectionNoticeProps {
  roomStatus: string;
  backfillNotice: string | null;
}

function IngestNotices({
  roomStatus,
  backfillNotice,
  compact,
  ...noticeProps
}: IngestNoticesProps) {
  return (
    <>
      {roomStatus === "ACTIVE" && <IngestConnectionNotice compact={compact} {...noticeProps} />}
      {backfillNotice && (
        <div
          role="status"
          data-testid="backfill-notice"
          className={
            compact
              ? "rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-[11px] font-medium text-indigo-800"
              : "mt-4 rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-2.5 text-xs font-medium text-indigo-800"
          }
        >
          {backfillNotice}
        </div>
      )}
    </>
  );
}

export function HostMicPanel({
  ref,
  roomId,
  roomStatus,
  variant = "card",
  onAutoPaused,
  onSourceTranscript,
  onSubtitleSegment,
  onBillingTick,
  onGracefulDegradation,
  onQuotaExhausted,
  onPauseRoom,
  onRoomNotActive,
}: HostMicPanelProps) {
  const t = useDomainTranslator(roomsMessages);
  const [inputSource, setInputSource] = useState<AudioInputSource>("mic");
  const [isMicActive, setIsMicActive] = useState(false);
  const [isSpeech, setIsSpeech] = useState(false);
  const [rmsLevel, setRmsLevel] = useState(0);
  const [wsState, setWsState] = useState<IngestConnectionState>("DISCONNECTED");
  const [ackStats, setAckStats] = useState<StreamAckPayload>({
    lastReceivedSeq: 0,
    lastCommittedSeq: 0,
  });
  const [bufferedFrames, setBufferedFrames] = useState(0);
  const [bufferStats, setBufferStats] = useState<IngestBufferStats>(INITIAL_BUFFER_STATS);
  const [backfillNotice, setBackfillNotice] = useState<string | null>(null);
  const [pauseBusy, setPauseBusy] = useState(false);
  const [pauseError, setPauseError] = useState<string | null>(null);
  const [micError, setMicError] = useState<string | null>(null);

  const streamRef = useRef<MediaStream | null>(null);
  const audioContextRef = useRef<AudioContext | null>(null);
  const workletNodeRef = useRef<AudioWorkletNode | null>(null);
  const ingestClientRef = useRef<AudioIngestClient | null>(null);
  const isStartingRef = useRef(false);
  const captureGenerationRef = useRef(0);
  const roomStatusRef = useRef(roomStatus);
  roomStatusRef.current = roomStatus;
  const onAutoPausedRef = useRef(onAutoPaused);
  onAutoPausedRef.current = onAutoPaused;
  const onSourceTranscriptRef = useRef(onSourceTranscript);
  onSourceTranscriptRef.current = onSourceTranscript;
  const onSubtitleSegmentRef = useRef(onSubtitleSegment);
  onSubtitleSegmentRef.current = onSubtitleSegment;
  const onBillingTickRef = useRef(onBillingTick);
  onBillingTickRef.current = onBillingTick;
  const onGracefulDegradationRef = useRef(onGracefulDegradation);
  onGracefulDegradationRef.current = onGracefulDegradation;
  const onQuotaExhaustedRef = useRef(onQuotaExhausted);
  onQuotaExhaustedRef.current = onQuotaExhausted;
  const onPauseRoomRef = useRef(onPauseRoom);
  onPauseRoomRef.current = onPauseRoom;
  const onRoomNotActiveRef = useRef(onRoomNotActive);
  onRoomNotActiveRef.current = onRoomNotActive;
  const backfillToastTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const wasSpeechRef = useRef(false);

  const clearBackfillToastTimer = useCallback(() => {
    if (backfillToastTimerRef.current !== null) {
      clearTimeout(backfillToastTimerRef.current);
      backfillToastTimerRef.current = null;
    }
  }, []);

  const showTransientNotice = useCallback(
    (message: string) => {
      clearBackfillToastTimer();
      setBackfillNotice(message);
      backfillToastTimerRef.current = setTimeout(() => {
        backfillToastTimerRef.current = null;
        setBackfillNotice(null);
      }, BACKFILL_DONE_DISMISS_MS);
    },
    [clearBackfillToastTimer]
  );

  const disconnectIngest = useCallback(
    (options?: { preserveBacklog?: boolean }) => {
      if (options?.preserveBacklog) {
        ingestClientRef.current?.disconnect({ preserveBacklog: true });
        setWsState("DISCONNECTED");
        setPauseError(null);
        return;
      }
      clearBackfillToastTimer();
      if (ingestClientRef.current) {
        ingestClientRef.current.disconnect();
        ingestClientRef.current = null;
      }
      setWsState("DISCONNECTED");
      setBufferedFrames(0);
      setBufferStats(INITIAL_BUFFER_STATS);
      setBackfillNotice(null);
      setPauseError(null);
    },
    [clearBackfillToastTimer]
  );

  const stopMicrophone = useCallback(
    (options?: { disconnectWs?: boolean }) => {
      // Bump generation so any in-flight startMicrophone() await aborts & cleans up immediately.
      captureGenerationRef.current += 1;
      isStartingRef.current = false;
      // PAUSED keeps its backlog for RESUME (spec 03 §2.6.4.6), even when the mic stops.
      const keepsBacklog =
        roomStatusRef.current === "ACTIVE" || roomStatusRef.current === "PAUSED";
      if (options?.disconnectWs || !keepsBacklog) {
        disconnectIngest();
      }
      if (workletNodeRef.current) {
        workletNodeRef.current.port.onmessage = null;
        workletNodeRef.current.disconnect();
        workletNodeRef.current = null;
      }
      if (audioContextRef.current) {
        audioContextRef.current.onstatechange = null;
        void audioContextRef.current.close();
        audioContextRef.current = null;
      }
      if (streamRef.current) {
        for (const track of streamRef.current.getTracks()) {
          track.onended = null;
          track.stop();
        }
        streamRef.current = null;
      }
      if (wasSpeechRef.current && ingestClientRef.current && !options?.disconnectWs && roomStatusRef.current === "ACTIVE") {
        ingestClientRef.current.sendEndOfSpeech();
      }
      setIsMicActive(false);
      setIsSpeech(false);
      setRmsLevel(0);
      wasSpeechRef.current = false;
    },
    [disconnectIngest]
  );

  const resolveFreshToken = useCallback(
    async (options?: { forceRefresh?: boolean }): Promise<string | null> => {
      if (options?.forceRefresh) {
        const refreshed = await silentRefreshSession();
        return refreshed?.tokens.accessToken ?? null;
      }
      let session = getAuthSession();
      if (!session?.tokens.accessToken) {
        session = await silentRefreshSession();
      }
      return session?.tokens.accessToken ?? null;
    },
    []
  );

  const connectIngest = useCallback(() => {
    if (ingestClientRef.current) {
      ingestClientRef.current.connect();
      return;
    }
    const client = new AudioIngestClient({
      roomId,
      getToken: resolveFreshToken,
      callbacks: {
        onStateChange: (nextState) => {
          setWsState(nextState);
          if (nextState === "CONNECTED") {
            setPauseError(null);
          }
        },
        onAck: (ack, remainingBuffered) => {
          setAckStats(ack);
          setBufferedFrames(remainingBuffered);
        },
        onBufferStatusChange: (stats) => {
          setBufferStats(stats);
          setBufferedFrames(stats.bufferedFrames);
        },
        onBackfillStart: (payload: BackfillProgressPayload) => {
          clearBackfillToastTimer();
          setBackfillNotice(
            t("mic.backfillToast", {
              seconds: Math.max(1, Math.round(payload.totalFrames / 10)),
            })
          );
        },
        onBackfillDone: () => {
          showTransientNotice(t("mic.backfillDoneToast"));
        },
        onRoomNotActive: () => {
          onRoomNotActiveRef.current?.();
        },
        onSourceTranscript: (payload) => {
          onSourceTranscriptRef.current?.(payload);
        },
        onSubtitleSegment: (payload) => {
          onSubtitleSegmentRef.current?.(payload);
        },
        onBillingTick: (payload) => {
          onBillingTickRef.current?.(payload);
        },
        onGracefulDegradation: (message) => {
          onGracefulDegradationRef.current?.(message);
        },
        onQuotaExhausted: (payload) => {
          onQuotaExhaustedRef.current?.(payload);
        },
        onAutoPaused: (message) => {
          setMicError(message);
          onAutoPausedRef.current?.(message);
        },
        onError: (message) => {
          setMicError(message);
        },
      },
    });
    ingestClientRef.current = client;
    client.connect();
  }, [clearBackfillToastTimer, resolveFreshToken, roomId, showTransientNotice, t]);

  const handlePauseRoom = useCallback(async () => {
    const fn = onPauseRoomRef.current;
    if (!fn || pauseBusy) {
      return;
    }
    setPauseBusy(true);
    setPauseError(null);
    try {
      await fn();
    } catch (error) {
      setPauseError(apiErrorMessage(error, t("mic.pauseRoomError")));
    } finally {
      setPauseBusy(false);
    }
  }, [pauseBusy, t]);

  const retryIngestNow = useCallback(() => {
    ingestClientRef.current?.retryNow();
  }, []);

  // An ERROR client never retries on its own, so replace it with a fresh one.
  const reconnectIngest = useCallback(() => {
    if (roomStatusRef.current !== "ACTIVE") {
      return;
    }
    disconnectIngest();
    setMicError(null);
    connectIngest();
  }, [connectIngest, disconnectIngest]);

  const startMicrophone = useCallback(async () => {
    if (isStartingRef.current || isMicActive) {
      return;
    }
    setMicError(null);
    if (typeof navigator === "undefined" || !navigator.mediaDevices) {
      setMicError(inputSource === "tab" ? t("mic.noTabSupport") : t("mic.noMicSupport"));
      return;
    }
    if (inputSource === "mic" && typeof navigator.mediaDevices.getUserMedia !== "function") {
      setMicError(t("mic.noMicSupport"));
      return;
    }
    if (inputSource === "tab" && typeof navigator.mediaDevices.getDisplayMedia !== "function") {
      setMicError(t("mic.noTabSupport"));
      return;
    }
    if (typeof AudioContext === "undefined") {
      setMicError(t("mic.noWebAudioSupport"));
      return;
    }

    isStartingRef.current = true;
    const generation = ++captureGenerationRef.current;
    let rawDisplayStream: MediaStream | null = null;
    let stream: MediaStream | null = null;
    let audioContext: AudioContext | null = null;

    const cleanupLocal = () => {
      if (audioContext) {
        audioContext.onstatechange = null;
        void audioContext.close();
        audioContext = null;
      }
      if (stream) {
        for (const track of stream.getTracks()) {
          track.onended = null;
          track.stop();
        }
        stream = null;
      }
      if (rawDisplayStream) {
        for (const track of rawDisplayStream.getTracks()) {
          track.onended = null;
          track.stop();
        }
        rawDisplayStream = null;
      }
    };

    try {
      if (inputSource === "tab") {
        rawDisplayStream = await navigator.mediaDevices.getDisplayMedia({
          video: true,
          audio: true,
        });
        for (const videoTrack of rawDisplayStream.getVideoTracks()) {
          videoTrack.stop();
        }
        const audioTracks = rawDisplayStream.getAudioTracks();
        if (audioTracks.length === 0) {
          cleanupLocal();
          setMicError(t("mic.noTabAudioTrack"));
          return;
        }
        stream = new MediaStream(audioTracks);
      } else {
        stream = await navigator.mediaDevices.getUserMedia({
          audio: {
            channelCount: 1,
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
          },
        });
      }
      if (generation !== captureGenerationRef.current) {
        cleanupLocal();
        return;
      }

      for (const track of stream.getTracks()) {
        track.onended = () => {
          if (generation !== captureGenerationRef.current) {
            return;
          }
          stopMicrophone();
          setMicError(t("mic.captureEnded"));
        };
      }

      audioContext = new AudioContext();
      if (audioContext.state === "suspended") {
        await audioContext.resume();
      }
      if (generation !== captureGenerationRef.current) {
        cleanupLocal();
        return;
      }

      const activeContext = audioContext;
      activeContext.onstatechange = () => {
        if (generation !== captureGenerationRef.current) {
          return;
        }
        const ctxState = activeContext.state as string;
        if (ctxState === "suspended" || ctxState === "interrupted") {
          stopMicrophone();
          setMicError(t("mic.audioContextInterrupted"));
        }
      };

      if (!audioContext.audioWorklet) {
        cleanupLocal();
        setMicError(t("mic.noWorkletSupport"));
        return;
      }

      await audioContext.audioWorklet.addModule("/worklets/pcm-capture-processor.js");
      if (generation !== captureGenerationRef.current) {
        cleanupLocal();
        return;
      }

      const source = audioContext.createMediaStreamSource(stream);
      const workletNode = new AudioWorkletNode(audioContext, "pcm-capture-processor");

      workletNode.port.onmessage = (event: MessageEvent<WorkletAudioFrameMessage>) => {
        const data = event.data;
        if (!data || data.type !== "AUDIO_FRAME") {
          return;
        }
        setIsSpeech(data.isSpeech);
        setRmsLevel(data.rmsLevel);

        const client = ingestClientRef.current;
        if (client) {
          client.sendAudioFrame(new Uint8Array(data.pcmBuffer), data.isSpeech, {
            timestampMs: data.timestampMs,
          });
          if (wasSpeechRef.current && !data.isSpeech) {
            client.sendEndOfSpeech();
          }
          setBufferedFrames(client.ringBuffer.size);
        }
        wasSpeechRef.current = data.isSpeech;
      };

      source.connect(workletNode);
      // Keep the audio graph alive without routing raw microphone audio back to speakers.
      const silentGain = audioContext.createGain();
      silentGain.gain.value = 0;
      workletNode.connect(silentGain);
      silentGain.connect(audioContext.destination);

      streamRef.current = stream;
      audioContextRef.current = audioContext;
      workletNodeRef.current = workletNode;
      setIsMicActive(true);

      if (roomStatusRef.current === "ACTIVE") {
        connectIngest();
      }
    } catch (error) {
      cleanupLocal();
      if (generation === captureGenerationRef.current) {
        stopMicrophone();
        const label = inputSource === "tab" ? t("mic.labelTab") : t("mic.labelMic");
        setMicError(
          error instanceof Error
            ? t("mic.accessErrorWithReason", { label, reason: error.message })
            : t("mic.accessErrorGeneric", { label })
        );
      }
    } finally {
      if (generation === captureGenerationRef.current) {
        isStartingRef.current = false;
      }
    }
  }, [connectIngest, inputSource, isMicActive, stopMicrophone, t]);

  useImperativeHandle(
    ref,
    () => ({
      startCapture: () => {
        void startMicrophone();
      },
    }),
    [startMicrophone]
  );

  // Auto-connect WS & start per-second billing as soon as room becomes ACTIVE.
  useEffect(() => {
    if (roomStatus === "ACTIVE") {
      connectIngest();
      return;
    }
    if (roomStatus === "PAUSED") {
      disconnectIngest({ preserveBacklog: true });
      return;
    }
    const hadBacklog = ingestClientRef.current?.hasPendingBacklog() ?? false;
    disconnectIngest();
    if (roomStatus === "ENDED" || roomStatus === "CLOSED") {
      stopMicrophone({ disconnectWs: true });
      if (hadBacklog) {
        showTransientNotice(t("mic.backlogDiscardedEnded"));
      }
    }
  }, [connectIngest, disconnectIngest, roomStatus, showTransientNotice, stopMicrophone, t]);

  // Release microphone & WebSocket cleanly on unmount.
  useEffect(() => {
    return () => {
      clearBackfillToastTimer();
      stopMicrophone({ disconnectWs: true });
    };
  }, [clearBackfillToastTimer, stopMicrophone]);

  // Warn Host before closing tab while buffered audio is still waiting to sync.
  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    const handleBeforeUnload = (event: BeforeUnloadEvent) => {
      if (ingestClientRef.current?.hasPendingBacklog()) {
        event.preventDefault();
        event.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => {
      window.removeEventListener("beforeunload", handleBeforeUnload);
    };
  }, []);

  const isEnded = roomStatus === "ENDED" || roomStatus === "CLOSED";
  const levelPercent = Math.min(100, Math.round(rmsLevel * 300));

  const toolbarToggleLabel = (): string => {
    if (isMicActive) {
      return inputSource === "tab" ? t("mic.toolbarStopTab") : t("mic.toolbarStopMic");
    }
    if (inputSource === "tab") {
      return roomStatus === "IDLE" ? t("mic.toolbarCheckTabIdle") : t("mic.toolbarStartTab");
    }
    return roomStatus === "IDLE" ? t("mic.toolbarCheckMicIdle") : t("mic.toolbarStartMic");
  };

  if (variant === "toolbar") {
    return (
      <div data-testid="host-mic-panel" className="flex flex-wrap items-center gap-2">
        <div className="flex flex-wrap items-center gap-2 rounded-xl border border-border bg-muted/40 px-2.5 py-1.5">
          <div
            role="group"
            aria-label={t("mic.sourceGroupAria")}
            className="inline-flex items-center rounded-lg border border-border bg-background p-0.5"
          >
            <button
              type="button"
              disabled={isMicActive || isEnded}
              aria-pressed={inputSource === "mic"}
              onClick={() => setInputSource("mic")}
              className={cn(
                "inline-flex h-6 items-center gap-1 rounded-md px-2 text-[11px] font-semibold transition-colors disabled:opacity-50",
                inputSource === "mic"
                  ? "bg-indigo-600 text-white"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              <Mic className="h-3 w-3" />
              <span>{t("mic.sourceMic")}</span>
            </button>
            <button
              type="button"
              disabled={isMicActive || isEnded}
              aria-pressed={inputSource === "tab"}
              onClick={() => setInputSource("tab")}
              className={cn(
                "inline-flex h-6 items-center gap-1 rounded-md px-2 text-[11px] font-semibold transition-colors disabled:opacity-50",
                inputSource === "tab"
                  ? "bg-indigo-600 text-white"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              <Monitor className="h-3 w-3" />
              <span>{t("mic.sourceTab")}</span>
            </button>
          </div>

          <button
            type="button"
            disabled={isEnded}
            onClick={() => (isMicActive ? stopMicrophone() : void startMicrophone())}
            className={cn(
              "inline-flex h-7 items-center gap-1.5 rounded-lg px-2.5 text-xs font-semibold transition-colors disabled:opacity-50",
              isMicActive
                ? "bg-destructive text-white hover:opacity-90"
                : "bg-indigo-600 text-white hover:bg-indigo-700"
            )}
          >
            {isMicActive ? (
              <MicOff className="h-3.5 w-3.5" />
            ) : inputSource === "tab" ? (
              <Monitor className="h-3.5 w-3.5" />
            ) : (
              <Mic className="h-3.5 w-3.5" />
            )}
            <span>{toolbarToggleLabel()}</span>
          </button>

          <span
            data-testid="vad-indicator"
            className={cn(
              "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-bold",
              !isMicActive
                ? "bg-slate-200 text-slate-600"
                : isSpeech
                  ? "bg-emerald-100 text-emerald-700"
                  : "bg-slate-200 text-slate-700"
            )}
          >
            <span
              className={cn(
                "h-1.5 w-1.5 rounded-full",
                isMicActive && isSpeech ? "animate-pulse bg-emerald-500" : "bg-slate-400"
              )}
            />
            {!isMicActive ? t("mic.vadOffShort") : isSpeech ? "VAD=1" : "VAD=0"}
          </span>

          <div
            className="hidden h-2 w-12 overflow-hidden rounded-full bg-slate-200 sm:block"
            title={t("mic.levelTitle")}
          >
            <div
              data-testid="mic-level-bar"
              className={cn(
                "h-full transition-all duration-75",
                isSpeech ? "bg-emerald-500" : "bg-indigo-400"
              )}
              style={{ width: `${isMicActive ? levelPercent : 0}%` }}
            />
          </div>

          <span
            data-testid="ws-ingest-state"
            className="hidden items-center gap-1 text-[11px] font-semibold text-muted-foreground md:inline-flex"
          >
            {wsState === "CONNECTED" ? (
              <Wifi className="h-3.5 w-3.5 text-emerald-600" />
            ) : (
              <WifiOff className="h-3.5 w-3.5 text-slate-400" />
            )}
            <span>{wsState}</span>
          </span>

          <span
            data-testid="ring-buffer-count"
            className="hidden font-mono text-[11px] text-muted-foreground xl:inline"
          >
            ACK {ackStats.lastReceivedSeq}/{ackStats.lastCommittedSeq} · {bufferedFrames}/
            {DEFAULT_RING_BUFFER_MAX_FRAMES}
          </span>
        </div>

        <IngestNotices
          roomStatus={roomStatus}
          wsState={wsState}
          compact={true}
          bufferStats={bufferStats}
          pauseBusy={pauseBusy}
          pauseError={pauseError}
          backfillNotice={backfillNotice}
          onRetryNow={retryIngestNow}
          onReconnect={reconnectIngest}
          onPauseRoom={onPauseRoom ? handlePauseRoom : undefined}
        />

        {micError && (
          <span
            role="alert"
            className="rounded-lg border border-destructive/30 bg-destructive/10 px-2.5 py-1 text-[11px] font-medium text-destructive"
          >
            {micError}
          </span>
        )}
      </div>
    );
  }

  if (variant === "sidebar") {
    return (
      <div data-testid="host-mic-panel" className="flex flex-col gap-2.5">
        <div
          role="group"
          aria-label={t("mic.sourceGroupAria")}
          className="grid grid-cols-2 gap-1.5"
        >
          <button
            type="button"
            disabled={isMicActive || isEnded}
            aria-pressed={inputSource === "mic"}
            onClick={() => setInputSource("mic")}
            className={cn(
              "inline-flex h-9 items-center justify-center gap-1.5 rounded-lg text-xs font-semibold transition-colors disabled:opacity-50",
              inputSource === "mic"
                ? "bg-indigo-600 text-white"
                : "border border-border bg-background text-muted-foreground hover:text-foreground"
            )}
          >
            <Mic className="h-3.5 w-3.5" />
            <span>{t("mic.sourceMic")}</span>
          </button>
          <button
            type="button"
            disabled={isMicActive || isEnded}
            aria-pressed={inputSource === "tab"}
            onClick={() => setInputSource("tab")}
            className={cn(
              "inline-flex h-9 items-center justify-center gap-1.5 rounded-lg text-xs font-semibold transition-colors disabled:opacity-50",
              inputSource === "tab"
                ? "bg-indigo-600 text-white"
                : "border border-border bg-background text-muted-foreground hover:text-foreground"
            )}
          >
            <Monitor className="h-3.5 w-3.5" />
            <span>{t("mic.sourceTab")}</span>
          </button>
        </div>

        <button
          type="button"
          disabled={isEnded}
          onClick={() => (isMicActive ? stopMicrophone() : void startMicrophone())}
          className={cn(
            "inline-flex h-10 w-full items-center justify-center gap-1.5 rounded-lg text-xs font-semibold transition-colors disabled:opacity-50",
            isMicActive
              ? "bg-destructive text-white hover:opacity-90"
              : "bg-indigo-600 text-white hover:bg-indigo-700"
          )}
        >
          {isMicActive ? (
            <MicOff className="h-4 w-4" />
          ) : inputSource === "tab" ? (
            <Monitor className="h-4 w-4" />
          ) : (
            <Mic className="h-4 w-4" />
          )}
          <span>{toolbarToggleLabel()}</span>
        </button>

        <div className="flex items-center justify-between gap-2">
          <span
            data-testid="vad-indicator"
            className={cn(
              "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-bold",
              !isMicActive
                ? "bg-slate-200 text-slate-600"
                : isSpeech
                  ? "bg-emerald-100 text-emerald-700"
                  : "bg-slate-200 text-slate-700"
            )}
          >
            <span
              className={cn(
                "h-1.5 w-1.5 rounded-full",
                isMicActive && isSpeech ? "animate-pulse bg-emerald-500" : "bg-slate-400"
              )}
            />
            {!isMicActive ? t("mic.vadOffShort") : isSpeech ? "VAD=1" : "VAD=0"}
          </span>

          <div
            className="h-2 flex-1 overflow-hidden rounded-full bg-slate-200"
            title={t("mic.levelTitle")}
          >
            <div
              data-testid="mic-level-bar"
              className={cn(
                "h-full transition-all duration-75",
                isSpeech ? "bg-emerald-500" : "bg-indigo-400"
              )}
              style={{ width: `${isMicActive ? levelPercent : 0}%` }}
            />
          </div>

          <span
            data-testid="ws-ingest-state"
            className="inline-flex items-center gap-1 text-[11px] font-semibold text-muted-foreground"
          >
            {wsState === "CONNECTED" ? (
              <Wifi className="h-3.5 w-3.5 text-emerald-600" />
            ) : (
              <WifiOff className="h-3.5 w-3.5 text-slate-400" />
            )}
            <span>{wsState}</span>
          </span>
        </div>

        <IngestNotices
          roomStatus={roomStatus}
          wsState={wsState}
          compact={true}
          bufferStats={bufferStats}
          pauseBusy={pauseBusy}
          pauseError={pauseError}
          backfillNotice={backfillNotice}
          onRetryNow={retryIngestNow}
          onReconnect={reconnectIngest}
          onPauseRoom={onPauseRoom ? handlePauseRoom : undefined}
        />

        {micError && (
          <span
            role="alert"
            className="rounded-lg border border-destructive/30 bg-destructive/10 px-2.5 py-1 text-[11px] font-medium text-destructive"
          >
            {micError}
          </span>
        )}
      </div>
    );
  }

  return (
    <section
      data-testid="host-mic-panel"
      className="rounded-2xl border border-border bg-card p-6 shadow-sm"
    >
      <div className="flex flex-col gap-3 border-b border-border pb-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-2">
          <Activity className="h-4 w-4 text-indigo-600" />
          <div>
            <h2 className="text-base font-bold text-foreground">
              {t("mic.cardTitle")}
            </h2>
            <p className="text-xs text-muted-foreground">
              {roomStatus === "IDLE"
                ? t("mic.cardSubtitleIdle")
                : roomStatus === "ACTIVE"
                  ? t("mic.cardSubtitleActive")
                  : t("mic.cardSubtitleOther")}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 self-start">
          <div
            role="group"
            aria-label={t("mic.sourceGroupAria")}
            className="inline-flex items-center rounded-xl border border-border bg-muted/40 p-1"
          >
            <button
              type="button"
              disabled={isMicActive || isEnded}
              aria-pressed={inputSource === "mic"}
              onClick={() => setInputSource("mic")}
              className={cn(
                "inline-flex h-8 items-center gap-1.5 rounded-lg px-3 text-xs font-semibold transition-colors disabled:opacity-50",
                inputSource === "mic"
                  ? "bg-indigo-600 text-white"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              <Mic className="h-3.5 w-3.5" />
              <span>{t("mic.sourceMic")}</span>
            </button>
            <button
              type="button"
              disabled={isMicActive || isEnded}
              aria-pressed={inputSource === "tab"}
              onClick={() => setInputSource("tab")}
              className={cn(
                "inline-flex h-8 items-center gap-1.5 rounded-lg px-3 text-xs font-semibold transition-colors disabled:opacity-50",
                inputSource === "tab"
                  ? "bg-indigo-600 text-white"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              <Monitor className="h-3.5 w-3.5" />
              <span>{t("mic.sourceTab")}</span>
            </button>
          </div>

          <button
            type="button"
            disabled={isEnded}
            onClick={() => (isMicActive ? stopMicrophone() : void startMicrophone())}
            className={cn(
              "inline-flex h-10 items-center gap-2 rounded-xl px-4 text-xs font-semibold transition-colors disabled:opacity-50",
              isMicActive
                ? "bg-destructive text-white hover:opacity-90"
                : "bg-indigo-600 text-white hover:bg-indigo-700"
            )}
          >
            {isMicActive ? (
              <>
                <MicOff className="h-4 w-4" />
                <span>{inputSource === "tab" ? t("mic.cardStopTab") : t("mic.cardStopMic")}</span>
              </>
            ) : inputSource === "tab" ? (
              <>
                <Monitor className="h-4 w-4" />
                <span>
                  {roomStatus === "IDLE" ? t("mic.cardCheckTabIdle") : t("mic.cardStartTab")}
                </span>
              </>
            ) : (
              <>
                <Mic className="h-4 w-4" />
                <span>{roomStatus === "IDLE" ? t("mic.cardCheckMicIdle") : t("mic.cardStartMic")}</span>
              </>
            )}
          </button>
        </div>
      </div>

      <IngestNotices
        roomStatus={roomStatus}
        wsState={wsState}
        compact={false}
        bufferStats={bufferStats}
        pauseBusy={pauseBusy}
        pauseError={pauseError}
        backfillNotice={backfillNotice}
        onRetryNow={retryIngestNow}
        onReconnect={reconnectIngest}
        onPauseRoom={onPauseRoom ? handlePauseRoom : undefined}
      />

      {micError && (
        <div
          role="alert"
          className="mt-4 rounded-xl border border-destructive/30 bg-destructive/10 px-4 py-2.5 text-xs font-medium text-destructive"
        >
          {micError}
        </div>
      )}

      <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-3">
        {/* VAD Indicator & Audio Level */}
        <div className="rounded-xl border border-border bg-muted/30 p-4">
          <div className="flex items-center justify-between text-xs font-semibold text-muted-foreground">
            <span>{t("mic.vadStatusLabel")}</span>
            <span
              data-testid="vad-indicator"
              className={cn(
                "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-bold",
                !isMicActive
                  ? "bg-slate-200 text-slate-600"
                  : isSpeech
                    ? "bg-emerald-100 text-emerald-700"
                    : "bg-slate-200 text-slate-700"
              )}
            >
              <span
                className={cn(
                  "h-2 w-2 rounded-full",
                  isMicActive && isSpeech ? "bg-emerald-500 animate-pulse" : "bg-slate-400"
                )}
              />
              {!isMicActive ? t("mic.vadMicOff") : isSpeech ? t("mic.vadSpeaking") : t("mic.vadSilence")}
            </span>
          </div>
          <div className="mt-3 h-2.5 w-full overflow-hidden rounded-full bg-slate-200">
            <div
              data-testid="mic-level-bar"
              className={cn(
                "h-full transition-all duration-75",
                isSpeech ? "bg-emerald-500" : "bg-indigo-400"
              )}
              style={{ width: `${isMicActive ? levelPercent : 0}%` }}
            />
          </div>
        </div>

        {/* WebSocket Ingest Connection */}
        <div className="rounded-xl border border-border bg-muted/30 p-4">
          <div className="flex items-center justify-between text-xs font-semibold text-muted-foreground">
            <span>{t("mic.ingestConnectionLabel")}</span>
            {wsState === "CONNECTED" ? (
              <Wifi className="h-4 w-4 text-emerald-600" />
            ) : (
              <WifiOff className="h-4 w-4 text-slate-400" />
            )}
          </div>
          <p data-testid="ws-ingest-state" className="mt-2 text-sm font-bold text-foreground">
            {wsState}
          </p>
          <p className="mt-0.5 text-[11px] text-muted-foreground">
            PCM 16kHz · 16-byte Big-Endian · ACK 500ms
          </p>
        </div>

        {/* Sequence Watermarks & 5s Ring Buffer */}
        <div className="rounded-xl border border-border bg-muted/30 p-4">
          <p className="text-xs font-semibold text-muted-foreground">
            {t("mic.ackAndBufferLabel")}
          </p>
          <div className="mt-2 flex items-baseline justify-between text-xs">
            <span className="text-muted-foreground">Received / Committed:</span>
            <span data-testid="ack-seq-stats" className="font-mono font-bold text-foreground">
              {ackStats.lastReceivedSeq} / {ackStats.lastCommittedSeq}
            </span>
          </div>
          <div className="mt-1 flex items-baseline justify-between text-xs">
            <span className="text-muted-foreground">Local Ring Buffer:</span>
            <span data-testid="ring-buffer-count" className="font-mono font-semibold text-indigo-700">
              {bufferedFrames} / {DEFAULT_RING_BUFFER_MAX_FRAMES} frames
            </span>
          </div>
        </div>
      </div>
    </section>
  );
}
