/**
 * WebSocket binary audio ingest client with 5-second local ring buffer,
 * STREAM_ACK sequence sync & pruning, async token refresh on reconnect,
 * auto-pause handling, and automatic replay on transient drops (FR-301..302).
 */

import { getWsBaseUrl } from "./api-base";
import { AUDIO_CODEC_PCM_16KHZ, packAudioFrame, unpackAudioFrame } from "./audio-protocol";
import {
  ClientAudioRingBuffer,
  DEFAULT_RING_BUFFER_MAX_FRAMES,
  type LostAudioRange,
} from "./audio-ring-buffer";
import { translateWsControlEvent } from "./errors/error-messages";
import { getCurrentLocale } from "./i18n/locale-store";
import { type RoomsMessageKey, roomsMessages } from "./i18n/messages/rooms";
import { translateFromDictionary } from "./i18n/translate";
import type { TranslationParams } from "./i18n/types";
import { parseOptionalMs } from "./transcript-time";

export type IngestConnectionState =
  | "DISCONNECTED"
  | "CONNECTING"
  | "CONNECTED"
  | "RECONNECTING"
  // All quick retries failed; still retrying in the background (spec 04 §3.1 popup).
  | "OFFLINE"
  | "AUTO_PAUSED"
  | "ERROR";

export interface StreamAckPayload {
  lastReceivedSeq: number;
  lastCommittedSeq: number;
}

export interface SourceTranscriptPayload {
  segmentId: string;
  seqStart: number;
  seqEnd: number;
  isFinal: boolean;
  sourceLang: string;
  text: string;
  /** Milliseconds since the session started (server-computed, spec 04 §3.2). */
  startTimeMs: number | null;
  endTimeMs: number | null;
  ts: number;
}

export interface SubtitleSegmentPayload {
  roomId: string;
  segmentId: string;
  seqStart: number;
  seqEnd: number;
  isFinal: boolean;
  replay?: boolean;
  /** Recovered from audio spoken while the speaker was offline (spec 03 §2.6.5). */
  backfill?: boolean;
  sourceLang: string;
  sourceText: string;
  targetLang: string;
  translatedText: string;
  ttsAudioUrl: string | null;
  /** Milliseconds since the session started (server-computed, spec 04 §3.2). */
  startTimeMs: number | null;
  endTimeMs: number | null;
  ts: number;
}

export type BillingWarningLevel =
  | "NONE"
  | "LOW_BALANCE_WARNING"
  | "GRACEFUL_DEGRADATION"
  | "QUOTA_EXHAUSTED";

export interface BillingTickPayload {
  totalCredits: number;
  buckets: {
    promo: number;
    plan: number;
    topup: number;
  };
  sessionCreditsUsed: number;
  burnRatePerMinCredits: number;
  estimatedRemainingMinutes: number | null;
  warningLevel: BillingWarningLevel;
}

export interface QuotaExhaustedPayload {
  reason: string;
  message: string;
}

export interface BackfillProgressPayload {
  backfillId: string;
  fromSeq: number;
  toSeq: number;
  sentFrames: number;
  totalFrames: number;
  committedSeq: number;
  active: boolean;
}

export interface IngestBufferStats {
  bufferedFrames: number;
  bufferedSeconds: number;
  maxSeconds: number;
  lostAudioRange: LostAudioRange | null;
}

export interface AudioIngestClientCallbacks {
  onStateChange?: (state: IngestConnectionState) => void;
  onAck?: (ack: StreamAckPayload, bufferedFrames: number) => void;
  onSourceTranscript?: (payload: SourceTranscriptPayload) => void;
  onSubtitleSegment?: (payload: SubtitleSegmentPayload) => void;
  onBillingTick?: (payload: BillingTickPayload) => void;
  onGracefulDegradation?: (message: string) => void;
  onQuotaExhausted?: (payload: QuotaExhaustedPayload) => void;
  onAutoPaused?: (message: string) => void;
  onError?: (message: string) => void;
  onBackfillStart?: (payload: BackfillProgressPayload) => void;
  onBackfillProgress?: (payload: BackfillProgressPayload) => void;
  onBackfillDone?: (payload: BackfillProgressPayload) => void;
  onBufferStatusChange?: (stats: IngestBufferStats) => void;
  /**
   * The server closed with 4409 (room not ACTIVE). The backlog is kept: the owner decides
   * from the real room status whether to keep it for RESUME (PAUSED) or drop it (ENDED).
   */
  onRoomNotActive?: () => void;
  onHandover?: (info: { resumeFromSeq: number; reason: string }) => void;
}

export interface AudioIngestClientOptions {
  roomId: string;
  token?: string;
  getToken?: (options?: { forceRefresh?: boolean }) => Promise<string | null>;
  wsBaseUrl?: string;
  /** Quick retries before going OFFLINE: the first is immediate, the rest `autoRetryIntervalMs` apart. */
  maxAutoRetries?: number;
  autoRetryIntervalMs?: number;
  /** Retry interval once OFFLINE; retrying never stops on its own. */
  backgroundRetryIntervalMs?: number;
  ringBufferMaxFrames?: number;
  speechGatedBuffer?: boolean;
  backfillSendRate?: number;
  ackTimeoutMs?: number;
  handoverTimeoutMs?: number;
  webSocketFactory?: (url: string) => WebSocket;
  callbacks?: AudioIngestClientCallbacks;
}

interface UnsyncedFrame {
  pcmPayload: Uint8Array;
  isSpeech: boolean;
  timestampMs: number;
  endOfTurn: boolean;
  codec: number;
  endOfSpeechAfter: boolean;
}

// 4410: a newer ingest connection for this room took over. Retrying would steal the lock
// back and the two connections would keep kicking each other out.
const WS_CLOSE_UNAUTHORIZED = 4401;
const WS_CLOSE_ENDED_CONFLICT = 4409;
const WS_CLOSE_SUPERSEDED = 4410;
const NON_RETRYABLE_CLOSE_CODES = new Set([
  4400,
  4402,
  4403,
  4404,
  4408,
  WS_CLOSE_ENDED_CONFLICT,
  WS_CLOSE_SUPERSEDED,
]);
const DEFAULT_MAX_AUTO_RETRIES = 5;
const DEFAULT_AUTO_RETRY_INTERVAL_MS = 5_000;
const DEFAULT_BACKGROUND_RETRY_INTERVAL_MS = 15_000;
const BACKFILL_DIRECT_REPLAY_MAX_FRAMES = 20;
const BACKFILL_BUFFER_HIGH_WATER_BYTES = 65_536;
// Transient: keep the job and retry it later (UNKNOWN_CONTROL_TYPE = server not upgraded yet
// during a rolling deploy).
const BACKFILL_RETRY_ERROR_CODES = new Set([
  "STT_STREAM_ERROR",
  "BACKFILL_ALREADY_ACTIVE",
  "UNKNOWN_CONTROL_TYPE",
]);
// The server will never accept this job: drop it and report its audio as lost.
const BACKFILL_DROP_ERROR_CODES = new Set([
  "INVALID_BACKFILL_START",
  "BACKFILL_OUT_OF_RANGE",
  "BACKFILL_BUDGET_EXHAUSTED",
  "BACKFILL_FRAME_LIMIT",
  "BACKFILL_ID_MISMATCH",
  "BACKFILL_NOT_ACTIVE",
]);
const BACKFILL_RETRY_DELAY_MS = 5_000;
const BACKFILL_MAX_ATTEMPTS = 3;
const DEFAULT_BACKFILL_SEND_RATE = 1.0;
const DEFAULT_ACK_TIMEOUT_MS = 2_000;
const DEFAULT_HANDOVER_TIMEOUT_MS = 5_000;
const WS_CLOSE_ACK_TIMEOUT = 4000;
const WS_READY_STATE_CONNECTING = 0;
const WS_READY_STATE_OPEN = 1;

interface BackfillJob {
  backfillId: string;
  fromSeq: number;
  toSeq: number;
  frames: ReturnType<ClientAudioRingBuffer["getRange"]>;
  sentFrames: number;
  committedSeq: number;
  attempts: number;
}

function micMessage(key: RoomsMessageKey, params?: TranslationParams): string {
  return translateFromDictionary(roomsMessages, getCurrentLocale(), key, params);
}

export class AudioIngestClient {
  private readonly roomId: string;
  private readonly staticToken: string | undefined;
  private readonly getToken?: (options?: { forceRefresh?: boolean }) => Promise<string | null>;
  private readonly wsBaseUrl: string;
  private readonly maxAutoRetries: number;
  private readonly autoRetryIntervalMs: number;
  private readonly backgroundRetryIntervalMs: number;
  private readonly webSocketFactory: (url: string) => WebSocket;
  private readonly callbacks: AudioIngestClientCallbacks;
  private readonly backfillSendRate: number;
  private readonly ackTimeoutMs: number;
  private readonly handoverTimeoutMs: number;

  readonly ringBuffer: ClientAudioRingBuffer;

  private ws: WebSocket | null = null;
  private retiringWs: WebSocket | null = null;
  private state: IngestConnectionState = "DISCONNECTED";
  private seqCounter = 0;
  // A fresh instance does not know the room's server-side seq yet; frames captured before
  // the first STREAM_ACK wait here unnumbered so they are never mistaken for duplicates.
  private seqSynced = false;
  // Set when a socket opens after a drop: new live frames wait (unnumbered) until the first
  // STREAM_ACK has queued the backlog, so the backlog always goes out before them.
  private resyncOnAck = false;
  // PAUSED: the room is not metered, so nothing captured now may reach the server later.
  private capturePaused = false;
  private unsyncedFrames: UnsyncedFrame[] = [];
  private lastReceivedSeq = 0;
  private lastCommittedSeq = 0;
  private reconnectAttempts = 0;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private manualDisconnect = false;
  private connectGeneration = 0;
  private authRefreshAttempted = false;
  private needsReconnectSync = false;
  private handingOver = false;
  private handoverTimer: ReturnType<typeof setTimeout> | null = null;
  private ackWatchdogTimer: ReturnType<typeof setTimeout> | null = null;
  private backfillSeq = 0;
  private backfillQueue: BackfillJob[] = [];
  private activeBackfill: BackfillJob | null = null;
  private backfillTimer: ReturnType<typeof setTimeout> | null = null;
  private backfillRetryTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(options: AudioIngestClientOptions) {
    if (!options.token && !options.getToken) {
      throw new Error("AudioIngestClient requires either `token` or `getToken`");
    }
    this.roomId = options.roomId;
    this.staticToken = options.token;
    this.getToken = options.getToken;
    this.wsBaseUrl = (options.wsBaseUrl ?? getWsBaseUrl()).replace(/\/+$/, "");
    this.maxAutoRetries = options.maxAutoRetries ?? DEFAULT_MAX_AUTO_RETRIES;
    this.autoRetryIntervalMs = options.autoRetryIntervalMs ?? DEFAULT_AUTO_RETRY_INTERVAL_MS;
    this.backgroundRetryIntervalMs =
      options.backgroundRetryIntervalMs ?? DEFAULT_BACKGROUND_RETRY_INTERVAL_MS;
    this.backfillSendRate = Math.max(0.1, options.backfillSendRate ?? DEFAULT_BACKFILL_SEND_RATE);
    this.ackTimeoutMs = options.ackTimeoutMs ?? DEFAULT_ACK_TIMEOUT_MS;
    this.handoverTimeoutMs = Math.max(100, options.handoverTimeoutMs ?? DEFAULT_HANDOVER_TIMEOUT_MS);
    this.webSocketFactory = options.webSocketFactory ?? ((url) => new WebSocket(url));
    this.callbacks = options.callbacks ?? {};
    this.ringBuffer = new ClientAudioRingBuffer({
      maxFrames: options.ringBufferMaxFrames ?? DEFAULT_RING_BUFFER_MAX_FRAMES,
      speechGated: options.speechGatedBuffer ?? true,
    });
  }

  get connectionState(): IngestConnectionState {
    return this.state;
  }

  get stats(): {
    seqSent: number;
    lastReceivedSeq: number;
    lastCommittedSeq: number;
    bufferedFrames: number;
  } {
    return {
      seqSent: this.seqCounter,
      lastReceivedSeq: this.lastReceivedSeq,
      lastCommittedSeq: this.lastCommittedSeq,
      bufferedFrames: this.ringBuffer.size,
    };
  }

  getBufferStats(): IngestBufferStats {
    return {
      bufferedFrames: this.ringBuffer.size,
      bufferedSeconds: Math.round(this.ringBuffer.bufferedDurationMs / 1000),
      maxSeconds: Math.round(this.ringBuffer.capacityDurationMs / 1000),
      lostAudioRange: this.ringBuffer.lostAudioRange,
    };
  }

  /** True when leaving the page would lose audio the server has not received yet. */
  hasPendingBacklog(): boolean {
    return (
      this.unsyncedFrames.length > 0 ||
      this.activeBackfill !== null ||
      this.backfillQueue.length > 0 ||
      // While connected, buffered frames were already sent; only offline audio is at risk.
      (this.ringBuffer.size > 0 && this.state !== "CONNECTED")
    );
  }

  clearBacklog(): void {
    this.stopBackfillTimer();
    this.clearBackfillRetryTimer();
    this.activeBackfill = null;
    this.backfillQueue = [];
    this.unsyncedFrames = [];
    this.ringBuffer.clear();
    this.callbacks.onBufferStatusChange?.(this.getBufferStats());
  }

  connect(): void {
    if (
      this.ws &&
      (this.ws.readyState === WS_READY_STATE_OPEN ||
        this.ws.readyState === WS_READY_STATE_CONNECTING)
    ) {
      return;
    }
    this.manualDisconnect = false;
    this.capturePaused = false;
    this.clearReconnectTimer();
    this.watchNetworkRecovery();
    if (this.state !== "OFFLINE") {
      if (this.state === "DISCONNECTED" || this.state === "ERROR") {
        this.authRefreshAttempted = false;
      }
      this.setState(this.reconnectAttempts > 0 ? "RECONNECTING" : "CONNECTING");
    }

    const generation = ++this.connectGeneration;
    if (this.getToken) {
      void this.resolveTokenAndOpen(generation);
      return;
    }
    if (this.staticToken) {
      this.openSocket(this.staticToken, generation);
    }
  }

  private async resolveTokenAndOpen(
    generation: number,
    options?: { forceRefresh?: boolean }
  ): Promise<void> {
    let resolvedToken: string | null = null;
    try {
      resolvedToken = this.getToken
        ? await this.getToken(options)
        : (this.staticToken ?? null);
    } catch {
      resolvedToken = null;
    }
    if (this.manualDisconnect || generation !== this.connectGeneration) {
      return;
    }
    if (!resolvedToken) {
      if (this.handingOver) {
        this.fallbackFromHandover();
        return;
      }
      this.setState("ERROR");
      this.callbacks.onError?.(
        translateFromDictionary(roomsMessages, getCurrentLocale(), "mic.sessionExpired")
      );
      return;
    }
    this.openSocket(resolvedToken, generation);
  }

  private openSocket(token: string, generation: number): void {
    if (this.manualDisconnect || generation !== this.connectGeneration) {
      return;
    }
    const params = new URLSearchParams({
      token,
      lastCommittedSeq: String(this.lastCommittedSeq),
    });
    const url = `${this.wsBaseUrl}/ws/v1/rooms/${encodeURIComponent(this.roomId)}/ingest?${params.toString()}`;
    const socket = this.webSocketFactory(url);
    socket.binaryType = "arraybuffer";
    this.ws = socket;

    socket.onopen = () => {
      if (this.ws !== socket) {
        return;
      }
      this.reconnectAttempts = 0;
      this.needsReconnectSync = true;
      if (this.seqSynced) {
        this.seqSynced = false;
        this.resyncOnAck = true;
      }
      this.setState("CONNECTED");
      this.resetAckWatchdog();
    };

    socket.onmessage = (event: MessageEvent) => {
      if (this.ws !== socket || typeof event.data !== "string") {
        return;
      }
      this.resetAckWatchdog();
      this.handleServerMessage(event.data);
    };

    socket.onerror = () => {
      // While retrying, the RECONNECTING/OFFLINE state already tells the Host; an error
      // per failed attempt (every 15s once OFFLINE) would only spam the alert.
      if (
        this.ws !== socket ||
        this.handingOver ||
        this.state === "RECONNECTING" ||
        this.state === "OFFLINE"
      ) {
        return;
      }
      this.callbacks.onError?.(micMessage("mic.wsConnectionError"));
    };

    socket.onclose = (event: CloseEvent) => {
      if (this.ws !== socket) {
        return;
      }
      this.ws = null;
      this.clearAckWatchdog();
      if (this.handingOver) {
        // Clean up the retiring socket, then let the standard close-code handling below run (4401, 4409, 4410, reconnect).
        this.clearHandoverTimer();
        this.handingOver = false;
        this.closeSocketSafely(this.retiringWs, 1000, "handover fallback");
        this.retiringWs = null;
      }
      if (this.manualDisconnect || this.state === "AUTO_PAUSED") {
        if (this.state !== "AUTO_PAUSED") {
          this.setState("DISCONNECTED");
        }
        return;
      }
      if (event.code === WS_CLOSE_UNAUTHORIZED) {
        if (this.getToken && !this.authRefreshAttempted) {
          this.authRefreshAttempted = true;
          this.setState("RECONNECTING");
          const generation = ++this.connectGeneration;
          void this.resolveTokenAndOpen(generation, { forceRefresh: true });
          return;
        }
        this.setState("ERROR");
        this.callbacks.onError?.(
          translateFromDictionary(roomsMessages, getCurrentLocale(), "mic.sessionExpired")
        );
        return;
      }
      this.stopBackfillTimer();
      this.clearBackfillRetryTimer();
      this.requeueActiveBackfill();
      if (NON_RETRYABLE_CLOSE_CODES.has(event.code)) {
        this.setState("ERROR");
        if (event.code === WS_CLOSE_ENDED_CONFLICT) {
          this.callbacks.onError?.(micMessage("mic.roomNotActiveClosed"));
          this.callbacks.onRoomNotActive?.();
          return;
        }
        this.callbacks.onError?.(
          event.code === WS_CLOSE_SUPERSEDED
            ? micMessage("mic.ingestSuperseded")
            : micMessage("mic.wsClosed", { code: event.code })
        );
        return;
      }
      this.scheduleReconnect();
    };
  }

  /** Retry right away (popup button, `online`, tab back to `visible`) instead of waiting. */
  retryNow(): void {
    if (this.manualDisconnect || this.reconnectTimer === null) {
      return;
    }
    this.clearReconnectTimer();
    this.connect();
  }

  disconnect(options?: { preserveBacklog?: boolean }): void {
    this.manualDisconnect = true;
    this.connectGeneration += 1;
    this.authRefreshAttempted = false;
    this.handingOver = false;
    this.clearHandoverTimer();
    this.clearAckWatchdog();
    this.clearReconnectTimer();
    this.stopBackfillTimer();
    this.clearBackfillRetryTimer();
    if (options?.preserveBacklog) {
      this.requeueActiveBackfill();
      this.capturePaused = true;
    } else {
      this.activeBackfill = null;
      this.backfillQueue = [];
    }
    this.unwatchNetworkRecovery();
    this.closeSocketSafely(this.retiringWs, 1000, "Host stopped audio capture");
    this.retiringWs = null;
    if (this.ws) {
      const socket = this.ws;
      this.ws = null;
      this.closeSocketSafely(socket, 1000, "Host stopped audio capture");
    }
    this.setState("DISCONNECTED");
  }

  /**
   * Pack one 100ms PCM frame with 16-byte header, store in the 5s ring buffer,
   * and transmit immediately if WebSocket is open.
   *
   * Until the first STREAM_ACK tells this instance the server's `lastReceivedSeq`, the
   * frame is held unnumbered and `null` is returned; it is numbered and sent on that ACK.
   */
  sendAudioFrame(
    pcmPayload: Uint8Array,
    isSpeech: boolean,
    options?: { timestampMs?: number; endOfTurn?: boolean; codec?: number }
  ): number | null {
    if (this.capturePaused) {
      return null;
    }
    const frame: UnsyncedFrame = {
      pcmPayload,
      isSpeech,
      timestampMs: options?.timestampMs ?? Date.now(),
      endOfTurn: options?.endOfTurn ?? false,
      codec: options?.codec ?? AUDIO_CODEC_PCM_16KHZ,
      endOfSpeechAfter: false,
    };
    if (!this.seqSynced) {
      this.unsyncedFrames.push(frame);
      // Bounded like the ring buffer: a client that never connects keeps the newest audio.
      if (this.unsyncedFrames.length > this.ringBuffer.capacity) {
        this.unsyncedFrames.shift();
      }
      return null;
    }
    return this.numberAndSend(frame);
  }

  sendEndOfSpeech(): void {
    if (this.capturePaused) {
      return;
    }
    if (!this.seqSynced) {
      // Keep END_OF_SPEECH behind the held frames it closes.
      const last = this.unsyncedFrames[this.unsyncedFrames.length - 1];
      if (last) {
        last.endOfSpeechAfter = true;
      }
      return;
    }
    if (this.ws && this.ws.readyState === WS_READY_STATE_OPEN) {
      this.ws.send(JSON.stringify({ type: "END_OF_SPEECH" }));
    }
  }

  private numberAndSend(frame: UnsyncedFrame): number {
    this.seqCounter += 1;
    const seqId = this.seqCounter;
    const packet = packAudioFrame({
      seqId,
      timestampMs: frame.timestampMs,
      codec: frame.codec,
      isSpeech: frame.isSpeech,
      endOfTurn: frame.endOfTurn,
      audioPayload: frame.pcmPayload,
    });

    this.ringBuffer.push({
      seqId,
      timestampMs: frame.timestampMs,
      isSpeech: frame.isSpeech,
      packet,
    });
    this.callbacks.onBufferStatusChange?.(this.getBufferStats());

    if (this.ws && this.ws.readyState === WS_READY_STATE_OPEN) {
      this.ws.send(packet);
    }
    return seqId;
  }

  private flushUnsyncedFrames(): void {
    const held = this.unsyncedFrames;
    this.unsyncedFrames = [];
    for (const frame of held) {
      this.numberAndSend(frame);
      if (frame.endOfSpeechAfter) {
        this.sendEndOfSpeech();
      }
    }
  }

  sendPing(): void {
    if (this.ws && this.ws.readyState === WS_READY_STATE_OPEN) {
      this.ws.send(JSON.stringify({ type: "PING" }));
    }
  }

  /** Put the unfinished part of the active job back at the head of the queue. */
  private requeueActiveBackfill(options?: { countAttempt?: boolean }): BackfillJob | null {
    const job = this.activeBackfill;
    this.activeBackfill = null;
    if (!job) {
      return null;
    }
    const remaining = this.ringBuffer.getRange(job.committedSeq + 1, job.toSeq);
    if (remaining.length === 0) {
      return null;
    }
    const requeued = this.createBackfillJob(
      remaining,
      job.attempts + (options?.countAttempt ? 1 : 0)
    );
    this.backfillQueue.unshift(requeued);
    return requeued;
  }

  private createBackfillJob(
    frames: ReturnType<ClientAudioRingBuffer["getRange"]>,
    attempts = 0
  ): BackfillJob {
    this.backfillSeq += 1;
    return {
      backfillId: `bf-${this.backfillSeq}`,
      fromSeq: frames[0].seqId,
      toSeq: frames[frames.length - 1].seqId,
      frames,
      sentFrames: 0,
      committedSeq: frames[0].seqId - 1,
      attempts,
    };
  }

  /** Give up on the active job: its unfinalized audio is reported as lost. */
  private dropActiveBackfill(): void {
    const job = this.activeBackfill;
    this.activeBackfill = null;
    if (job) {
      this.ringBuffer.discardRange(job.committedSeq + 1, job.toSeq);
      this.callbacks.onBufferStatusChange?.(this.getBufferStats());
    }
  }

  private highestPendingBackfillToSeq(): number {
    let maxSeq = this.activeBackfill ? this.activeBackfill.toSeq : 0;
    for (const job of this.backfillQueue) {
      if (job.toSeq > maxSeq) {
        maxSeq = job.toSeq;
      }
    }
    return maxSeq;
  }

  private handleReconnectBacklog(socket: WebSocket | null, serverLastReceivedSeq: number): void {
    if (!socket || socket.readyState !== WS_READY_STATE_OPEN) {
      return;
    }
    const startAfter = Math.max(serverLastReceivedSeq, this.highestPendingBackfillToSeq());
    const pending = this.ringBuffer.getUnacknowledged(startAfter);
    if (pending.length > 0) {
      if (
        pending.length <= BACKFILL_DIRECT_REPLAY_MAX_FRAMES &&
        this.backfillQueue.length === 0 &&
        this.activeBackfill === null
      ) {
        for (const frame of pending) {
          if (socket.readyState !== WS_READY_STATE_OPEN) {
            break;
          }
          socket.send(frame.packet);
        }
      } else {
        this.backfillQueue.push(this.createBackfillJob(pending));
      }
    }
    this.startNextBackfill(socket);
  }

  private startNextBackfill(socket: WebSocket | null): void {
    if (
      !socket ||
      this.ws !== socket ||
      socket.readyState !== WS_READY_STATE_OPEN ||
      this.activeBackfill !== null
    ) {
      return;
    }
    const nextJob = this.backfillQueue.shift();
    if (!nextJob) {
      return;
    }
    this.activeBackfill = nextJob;
    socket.send(
      JSON.stringify({
        type: "BACKFILL_START",
        backfillId: nextJob.backfillId,
        fromSeq: nextJob.fromSeq,
        toSeq: nextJob.toSeq,
        frameCount: nextJob.frames.length,
      })
    );
    const payload = this.toBackfillProgress(nextJob, true);
    this.callbacks.onBackfillStart?.(payload);
    this.scheduleNextBackfillFrame(socket, nextJob);
  }

  private scheduleNextBackfillFrame(socket: WebSocket, job: BackfillJob): void {
    const intervalMs = Math.max(10, Math.round(100 / this.backfillSendRate));
    this.backfillTimer = setTimeout(() => {
      this.backfillTimer = null;
      if (this.ws !== socket || socket.readyState !== WS_READY_STATE_OPEN || this.activeBackfill !== job) {
        return;
      }
      if (socket.bufferedAmount > BACKFILL_BUFFER_HIGH_WATER_BYTES) {
        this.scheduleNextBackfillFrame(socket, job);
        return;
      }
      if (job.sentFrames < job.frames.length) {
        const frame = job.frames[job.sentFrames];
        const decoded = unpackAudioFrame(frame.packet);
        const backfillPacket = packAudioFrame({
          seqId: decoded.seqId,
          timestampMs: decoded.timestampMs,
          codec: decoded.codec,
          isSpeech: decoded.isSpeech,
          endOfTurn: decoded.endOfTurn,
          isBackfill: true,
          reserved: decoded.reserved,
          audioPayload: decoded.audioPayload,
        });
        socket.send(backfillPacket);
        job.sentFrames += 1;
        this.callbacks.onBackfillProgress?.(this.toBackfillProgress(job, true));
        this.scheduleNextBackfillFrame(socket, job);
        return;
      }
      socket.send(
        JSON.stringify({
          type: "BACKFILL_END",
          backfillId: job.backfillId,
        })
      );
    }, intervalMs);
  }

  private stopBackfillTimer(): void {
    if (this.backfillTimer !== null) {
      clearTimeout(this.backfillTimer);
      this.backfillTimer = null;
    }
  }

  private toBackfillProgress(job: BackfillJob, active: boolean): BackfillProgressPayload {
    return {
      backfillId: job.backfillId,
      fromSeq: job.fromSeq,
      toSeq: job.toSeq,
      sentFrames: job.sentFrames,
      totalFrames: job.frames.length,
      committedSeq: job.committedSeq,
      active,
    };
  }

  private handleServerMessage(raw: string): void {
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(raw) as Record<string, unknown>;
    } catch {
      return;
    }

    const eventType = String(parsed.event ?? "");
    if (eventType === "STREAM_ACK") {
      if (this.handingOver) {
        this.completeHandover();
      }
      this.resetAckWatchdog();
      // Only reset the 4401 retry guard once handshake auth is proven by a post-auth server frame;
      // socket.onopen fires even before a close(4401) because the server accepts to deliver 4xxx.
      this.authRefreshAttempted = false;
      const received = Number(parsed.lastReceivedSeq ?? 0);
      const committed = Number(parsed.lastCommittedSeq ?? 0);
      const wasReconnect = this.needsReconnectSync;
      this.needsReconnectSync = false;
      if (Number.isFinite(received)) {
        this.lastReceivedSeq = Math.max(this.lastReceivedSeq, received);
        // Ensure new client instances (after Pause/Resume, mic toggle, or page reload)
        // never emit seq_id <= server's persisted last_received_seq.
        this.seqCounter = Math.max(this.seqCounter, this.lastReceivedSeq);
      }
      if (wasReconnect && this.resyncOnAck) {
        this.resyncOnAck = false;
        this.handleReconnectBacklog(this.ws, Number.isFinite(received) ? received : 0);
      }
      if (!this.seqSynced) {
        this.seqSynced = true;
        this.flushUnsyncedFrames();
      }
      if (Number.isFinite(committed)) {
        this.lastCommittedSeq = Math.max(this.lastCommittedSeq, committed);
        const protectedThrough = this.highestPendingBackfillToSeq();
        if (protectedThrough === 0) {
          this.ringBuffer.acknowledge(this.lastCommittedSeq);
        } else if (this.lastCommittedSeq > protectedThrough) {
          this.ringBuffer.acknowledgeRange(protectedThrough + 1, this.lastCommittedSeq);
        }
      }
      this.callbacks.onBufferStatusChange?.(this.getBufferStats());
      this.callbacks.onAck?.(
        {
          lastReceivedSeq: this.lastReceivedSeq,
          lastCommittedSeq: this.lastCommittedSeq,
        },
        this.ringBuffer.size
      );
      return;
    }

    if (eventType === "BACKFILL_ACK") {
      const bid = String(parsed.backfillId ?? "");
      const committed = Number(parsed.committedSeq ?? 0);
      const job = this.activeBackfill;
      if (job && job.backfillId === bid && Number.isFinite(committed)) {
        job.committedSeq = Math.max(job.committedSeq, committed);
        this.ringBuffer.acknowledgeRange(job.fromSeq, job.committedSeq);
        this.callbacks.onBackfillProgress?.(this.toBackfillProgress(job, true));
        this.callbacks.onBufferStatusChange?.(this.getBufferStats());
      }
      return;
    }

    if (eventType === "BACKFILL_DONE") {
      const bid = String(parsed.backfillId ?? "");
      const job = this.activeBackfill;
      if (job && job.backfillId === bid) {
        this.ringBuffer.acknowledgeRange(job.fromSeq, job.toSeq);
        this.activeBackfill = null;
        this.callbacks.onBackfillDone?.(this.toBackfillProgress(job, false));
        this.callbacks.onBufferStatusChange?.(this.getBufferStats());
        this.startNextBackfill(this.ws);
      }
      return;
    }

    if (eventType === "SOURCE_TRANSCRIPT") {
      const text = String(parsed.text ?? "").trim();
      if (!text) {
        return;
      }
      const seqStart = Number(parsed.seqStart ?? 0);
      const seqEnd = Number(parsed.seqEnd ?? seqStart);
      const ts = Number(parsed.ts ?? Date.now());
      this.callbacks.onSourceTranscript?.({
        segmentId: String(parsed.segmentId ?? `seg-${seqStart}`),
        seqStart: Number.isFinite(seqStart) ? seqStart : 0,
        seqEnd: Number.isFinite(seqEnd) ? seqEnd : 0,
        isFinal: Boolean(parsed.isFinal),
        sourceLang: String(parsed.sourceLang ?? ""),
        text,
        startTimeMs: parseOptionalMs(parsed.startTimeMs),
        endTimeMs: parseOptionalMs(parsed.endTimeMs),
        ts: Number.isFinite(ts) ? ts : Date.now(),
      });
      return;
    }

    if (eventType === "SUBTITLE_SEGMENT") {
      const sourceText = String(parsed.sourceText ?? "").trim();
      const translatedText = String(parsed.translatedText ?? "").trim();
      const targetLang = String(parsed.targetLang ?? "").trim();
      if (!sourceText || !translatedText || !targetLang) {
        return;
      }
      const seqStart = Number(parsed.seqStart ?? 0);
      const seqEnd = Number(parsed.seqEnd ?? seqStart);
      const ts = Number(parsed.ts ?? Date.now());
      this.callbacks.onSubtitleSegment?.({
        roomId: String(parsed.roomId ?? this.roomId),
        segmentId: String(parsed.segmentId ?? `seg-${seqStart}`),
        seqStart: Number.isFinite(seqStart) ? seqStart : 0,
        seqEnd: Number.isFinite(seqEnd) ? seqEnd : 0,
        isFinal: Boolean(parsed.isFinal),
        backfill: parsed.backfill === true ? true : undefined,
        sourceLang: String(parsed.sourceLang ?? ""),
        sourceText,
        targetLang,
        translatedText,
        ttsAudioUrl: parsed.ttsAudioUrl ? String(parsed.ttsAudioUrl) : null,
        startTimeMs: parseOptionalMs(parsed.startTimeMs),
        endTimeMs: parseOptionalMs(parsed.endTimeMs),
        ts: Number.isFinite(ts) ? ts : Date.now(),
      });
      return;
    }

    if (eventType === "BILLING_TICK") {
      const bucketsRaw = (parsed.buckets as Record<string, unknown> | undefined) ?? {};
      const warningRaw = String(parsed.warningLevel ?? "NONE");
      const warningLevel: BillingWarningLevel =
        warningRaw === "LOW_BALANCE_WARNING" ||
        warningRaw === "GRACEFUL_DEGRADATION" ||
        warningRaw === "QUOTA_EXHAUSTED"
          ? warningRaw
          : "NONE";
      const toNum = (value: unknown): number => {
        const n = Number(value ?? 0);
        return Number.isFinite(n) ? n : 0;
      };
      this.callbacks.onBillingTick?.({
        totalCredits: toNum(parsed.totalCredits),
        buckets: {
          promo: toNum(bucketsRaw.promo),
          plan: toNum(bucketsRaw.plan),
          topup: toNum(bucketsRaw.topup),
        },
        sessionCreditsUsed: toNum(parsed.sessionCreditsUsed),
        burnRatePerMinCredits: toNum(parsed.burnRatePerMinCredits),
        estimatedRemainingMinutes:
          parsed.estimatedRemainingMinutes == null
            ? null
            : toNum(parsed.estimatedRemainingMinutes),
        warningLevel,
      });
      return;
    }

    if (eventType === "GRACEFUL_DEGRADATION") {
      const reason = typeof parsed.reason === "string" ? parsed.reason : undefined;
      this.callbacks.onGracefulDegradation?.(
        translateWsControlEvent(eventType, reason)
      );
      return;
    }

    if (eventType === "QUOTA_EXHAUSTED") {
      const reason = String(parsed.reason ?? "ZERO_CREDITS");
      const message = translateWsControlEvent(eventType, reason);
      this.manualDisconnect = true;
      this.clearReconnectTimer();
      this.setState("DISCONNECTED");
      this.callbacks.onQuotaExhausted?.({ reason, message });
      return;
    }

    if (eventType === "ROOM_AUTO_PAUSED") {
      const reason = typeof parsed.reason === "string" ? parsed.reason : undefined;
      const message = translateWsControlEvent(eventType, reason);
      this.manualDisconnect = true;
      this.clearReconnectTimer();
      this.setState("AUTO_PAUSED");
      this.callbacks.onAutoPaused?.(message);
      return;
    }

    if (eventType === "PREPARE_HANDOVER") {
      const resumeFromSeq = Number(parsed.resumeFromSeq ?? this.lastCommittedSeq + 1);
      const reason = typeof parsed.reason === "string" ? parsed.reason : "TASK_DRAINING";
      this.callbacks.onHandover?.({
        resumeFromSeq: Number.isFinite(resumeFromSeq) ? resumeFromSeq : this.lastCommittedSeq + 1,
        reason,
      });
      this.beginHandover();
      return;
    }

    if (eventType === "ERROR") {
      const code = typeof parsed.code === "string" ? parsed.code : undefined;
      if (this.handleBackfillError(code, parsed)) {
        return;
      }
      this.callbacks.onError?.(
        translateWsControlEvent(eventType, undefined, code, micMessage("mic.protocolError"))
      );
    }
  }

  /**
   * Handle a backfill-related ERROR internally; return true when it must not reach the UI.
   * Errors for frames still in flight after the job ended are expected and ignored.
   */
  private handleBackfillError(code: string | undefined, parsed: Record<string, unknown>): boolean {
    const isRetry = code !== undefined && BACKFILL_RETRY_ERROR_CODES.has(code);
    const isDrop = code !== undefined && BACKFILL_DROP_ERROR_CODES.has(code);
    if (code === "ROOM_NOT_ACTIVE") {
      // Paused: keep the job; the next connection after RESUME starts it again.
      if (this.activeBackfill !== null) {
        this.stopBackfillTimer();
        this.requeueActiveBackfill();
      }
      return true;
    }
    if (!isRetry && !isDrop) {
      return false;
    }
    const job = this.activeBackfill;
    if (job === null) {
      // Stray errors for frames still in flight after the job ended carry no new information.
      return isDrop;
    }
    if (typeof parsed.backfillId === "string" && parsed.backfillId !== job.backfillId) {
      return true;
    }
    const committed = Number(parsed.committedSeq);
    if (Number.isFinite(committed) && committed > job.committedSeq) {
      job.committedSeq = committed;
      this.ringBuffer.acknowledgeRange(job.fromSeq, committed);
    }
    this.stopBackfillTimer();
    if (isRetry && job.attempts + 1 < BACKFILL_MAX_ATTEMPTS) {
      this.requeueActiveBackfill({ countAttempt: true });
      this.scheduleBackfillRetry();
    } else {
      this.dropActiveBackfill();
      this.startNextBackfill(this.ws);
    }
    return true;
  }

  private scheduleBackfillRetry(): void {
    this.clearBackfillRetryTimer();
    const socket = this.ws;
    this.backfillRetryTimer = setTimeout(() => {
      this.backfillRetryTimer = null;
      this.startNextBackfill(socket);
    }, BACKFILL_RETRY_DELAY_MS);
  }

  private clearBackfillRetryTimer(): void {
    if (this.backfillRetryTimer !== null) {
      clearTimeout(this.backfillRetryTimer);
      this.backfillRetryTimer = null;
    }
  }

  private scheduleReconnect(): void {
    this.reconnectAttempts += 1;
    let delayMs: number;
    if (this.reconnectAttempts <= this.maxAutoRetries) {
      delayMs = this.reconnectAttempts === 1 ? 0 : this.autoRetryIntervalMs;
      this.setState("RECONNECTING");
    } else {
      delayMs = this.backgroundRetryIntervalMs;
      this.setState("OFFLINE");
    }
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this.connect();
    }, delayMs);
  }

  private readonly handleNetworkRecovery = (): void => {
    if (typeof document !== "undefined" && document.visibilityState === "hidden") {
      return;
    }
    this.retryNow();
  };

  private watchNetworkRecovery(): void {
    if (typeof window === "undefined") {
      return;
    }
    // add/removeEventListener dedupe the same handler, so repeated connect() calls are safe.
    window.addEventListener("online", this.handleNetworkRecovery);
    document.addEventListener("visibilitychange", this.handleNetworkRecovery);
  }

  private unwatchNetworkRecovery(): void {
    if (typeof window === "undefined") {
      return;
    }
    window.removeEventListener("online", this.handleNetworkRecovery);
    document.removeEventListener("visibilitychange", this.handleNetworkRecovery);
  }

  private clearReconnectTimer(): void {
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }

  /** Make-Before-Break: keep the retiring socket open until Conn B receives its first STREAM_ACK. */
  private beginHandover(): void {
    if (this.manualDisconnect || this.handingOver || this.capturePaused) {
      return;
    }
    this.handingOver = true;
    this.clearAckWatchdog();
    this.stopBackfillTimer();
    this.clearBackfillRetryTimer();
    this.requeueActiveBackfill();

    const oldSocket = this.ws;
    if (oldSocket) {
      oldSocket.onopen = null;
      oldSocket.onmessage = null;
      oldSocket.onerror = null;
      oldSocket.onclose = null;
      this.retiringWs = oldSocket;
      this.ws = null;
    }
    this.needsReconnectSync = true;
    if (this.seqSynced) {
      this.seqSynced = false;
      this.resyncOnAck = true;
    }

    this.clearHandoverTimer();
    this.handoverTimer = setTimeout(() => {
      this.handoverTimer = null;
      if (this.handingOver) {
        this.fallbackFromHandover();
      }
    }, this.handoverTimeoutMs);

    const generation = ++this.connectGeneration;
    if (this.getToken) {
      void this.resolveTokenAndOpen(generation);
      return;
    }
    if (this.staticToken) {
      this.openSocket(this.staticToken, generation);
    }
  }

  private completeHandover(): void {
    this.clearHandoverTimer();
    this.handingOver = false;
    this.closeSocketSafely(this.retiringWs, 1000, "handover complete");
    this.retiringWs = null;
  }

  private fallbackFromHandover(): void {
    this.clearHandoverTimer();
    this.handingOver = false;
    this.closeSocketSafely(this.retiringWs, 1000, "handover fallback");
    this.retiringWs = null;
    if (this.ws) {
      const current = this.ws;
      this.ws = null;
      current.onopen = null;
      current.onmessage = null;
      current.onerror = null;
      current.onclose = null;
      this.closeSocketSafely(current, 1000, "handover fallback");
    }
    if (!this.manualDisconnect && this.state !== "AUTO_PAUSED") {
      this.scheduleReconnect();
    }
  }

  private clearHandoverTimer(): void {
    if (this.handoverTimer !== null) {
      clearTimeout(this.handoverTimer);
      this.handoverTimer = null;
    }
  }

  private resetAckWatchdog(): void {
    this.clearAckWatchdog();
    if (
      this.ackTimeoutMs <= 0 ||
      !this.ws ||
      this.ws.readyState !== WS_READY_STATE_OPEN ||
      this.manualDisconnect ||
      this.capturePaused ||
      this.handingOver
    ) {
      return;
    }
    const targetSocket = this.ws;
    this.ackWatchdogTimer = setTimeout(() => {
      this.ackWatchdogTimer = null;
      if (this.ws === targetSocket && targetSocket.readyState === WS_READY_STATE_OPEN) {
        this.closeSocketSafely(targetSocket, WS_CLOSE_ACK_TIMEOUT, "ack timeout");
      }
    }, this.ackTimeoutMs);
  }

  private clearAckWatchdog(): void {
    if (this.ackWatchdogTimer !== null) {
      clearTimeout(this.ackWatchdogTimer);
      this.ackWatchdogTimer = null;
    }
  }

  private closeSocketSafely(socket: WebSocket | null, code: number, reason: string): void {
    if (!socket) {
      return;
    }
    if (
      socket.readyState === WS_READY_STATE_OPEN ||
      socket.readyState === WS_READY_STATE_CONNECTING
    ) {
      try {
        socket.close(code, reason);
      } catch {
        // Ignore close errors on mocked or already-closing sockets.
      }
    }
  }

  private setState(next: IngestConnectionState): void {
    if (this.state !== next) {
      this.state = next;
      this.callbacks.onStateChange?.(next);
    }
  }
}
