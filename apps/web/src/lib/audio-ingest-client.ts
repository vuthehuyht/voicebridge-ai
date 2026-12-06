/**
 * WebSocket binary audio ingest client with 5-second local ring buffer,
 * STREAM_ACK sequence sync & pruning, async token refresh on reconnect,
 * auto-pause handling, and automatic replay on transient drops (FR-301..302).
 */

import { getWsBaseUrl } from "./api-base";
import { AUDIO_CODEC_PCM_16KHZ, packAudioFrame } from "./audio-protocol";
import { ClientAudioRingBuffer } from "./audio-ring-buffer";
import { translateWsControlEvent } from "./errors/error-messages";
import { getCurrentLocale } from "./i18n/locale-store";
import { roomsMessages } from "./i18n/messages/rooms";
import { translateFromDictionary } from "./i18n/translate";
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
const WS_CLOSE_SUPERSEDED = 4410;
const NON_RETRYABLE_CLOSE_CODES = new Set([
  4400,
  4402,
  4403,
  4404,
  4408,
  4409,
  WS_CLOSE_SUPERSEDED,
]);
const SUPERSEDED_MESSAGE =
  "Micro của phòng đã được mở ở một kết nối khác (tab hoặc thiết bị khác). Kết nối này đã dừng.";
const DEFAULT_MAX_AUTO_RETRIES = 5;
const DEFAULT_AUTO_RETRY_INTERVAL_MS = 5_000;
const DEFAULT_BACKGROUND_RETRY_INTERVAL_MS = 15_000;
const WS_READY_STATE_CONNECTING = 0;
const WS_READY_STATE_OPEN = 1;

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

  readonly ringBuffer: ClientAudioRingBuffer;

  private ws: WebSocket | null = null;
  private state: IngestConnectionState = "DISCONNECTED";
  private seqCounter = 0;
  // A fresh instance does not know the room's server-side seq yet; frames captured before
  // the first STREAM_ACK wait here unnumbered so they are never mistaken for duplicates.
  private seqSynced = false;
  private unsyncedFrames: UnsyncedFrame[] = [];
  private lastReceivedSeq = 0;
  private lastCommittedSeq = 0;
  private reconnectAttempts = 0;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private manualDisconnect = false;
  private connectGeneration = 0;
  private authRefreshAttempted = false;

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
    this.webSocketFactory = options.webSocketFactory ?? ((url) => new WebSocket(url));
    this.callbacks = options.callbacks ?? {};
    this.ringBuffer = new ClientAudioRingBuffer(options.ringBufferMaxFrames);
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

  connect(): void {
    if (
      this.ws &&
      (this.ws.readyState === WS_READY_STATE_OPEN ||
        this.ws.readyState === WS_READY_STATE_CONNECTING)
    ) {
      return;
    }
    this.manualDisconnect = false;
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
      this.setState("CONNECTED");
      this.replayUnacknowledgedFrames(socket);
    };

    socket.onmessage = (event: MessageEvent) => {
      if (this.ws !== socket || typeof event.data !== "string") {
        return;
      }
      this.handleServerMessage(event.data);
    };

    socket.onerror = () => {
      // While retrying, the RECONNECTING/OFFLINE state already tells the Host; an error
      // per failed attempt (every 15s once OFFLINE) would only spam the alert.
      if (this.ws !== socket || this.state === "RECONNECTING" || this.state === "OFFLINE") {
        return;
      }
      this.callbacks.onError?.("Lỗi kết nối WebSocket truyền âm thanh.");
    };

    socket.onclose = (event: CloseEvent) => {
      if (this.ws !== socket) {
        return;
      }
      this.ws = null;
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
      if (NON_RETRYABLE_CLOSE_CODES.has(event.code)) {
        this.setState("ERROR");
        this.callbacks.onError?.(
          event.code === WS_CLOSE_SUPERSEDED
            ? SUPERSEDED_MESSAGE
            : event.reason || `Kết nối âm thanh bị đóng (${event.code}).`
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

  disconnect(): void {
    this.manualDisconnect = true;
    this.connectGeneration += 1;
    this.authRefreshAttempted = false;
    this.clearReconnectTimer();
    this.unwatchNetworkRecovery();
    if (this.ws) {
      const socket = this.ws;
      this.ws = null;
      if (
        socket.readyState === WS_READY_STATE_OPEN ||
        socket.readyState === WS_READY_STATE_CONNECTING
      ) {
        socket.close(1000, "Host stopped audio capture");
      }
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

  private replayUnacknowledgedFrames(socket: WebSocket): void {
    const pending = this.ringBuffer.getUnacknowledged(this.lastCommittedSeq);
    for (const frame of pending) {
      if (socket.readyState !== WS_READY_STATE_OPEN) {
        break;
      }
      socket.send(frame.packet);
    }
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
      // Only reset the 4401 retry guard once handshake auth is proven by a post-auth server frame;
      // socket.onopen fires even before a close(4401) because the server accepts to deliver 4xxx.
      this.authRefreshAttempted = false;
      const received = Number(parsed.lastReceivedSeq ?? 0);
      const committed = Number(parsed.lastCommittedSeq ?? 0);
      if (Number.isFinite(received)) {
        this.lastReceivedSeq = Math.max(this.lastReceivedSeq, received);
        // Ensure new client instances (after Pause/Resume, mic toggle, or page reload)
        // never emit seq_id <= server's persisted last_received_seq.
        this.seqCounter = Math.max(this.seqCounter, this.lastReceivedSeq);
      }
      if (!this.seqSynced) {
        this.seqSynced = true;
        this.flushUnsyncedFrames();
      }
      if (Number.isFinite(committed)) {
        this.lastCommittedSeq = Math.max(this.lastCommittedSeq, committed);
        this.ringBuffer.acknowledge(this.lastCommittedSeq);
      }
      this.callbacks.onAck?.(
        {
          lastReceivedSeq: this.lastReceivedSeq,
          lastCommittedSeq: this.lastCommittedSeq,
        },
        this.ringBuffer.size
      );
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

    if (eventType === "ERROR") {
      const code = typeof parsed.code === "string" ? parsed.code : undefined;
      const fallback =
        getCurrentLocale() === "en"
          ? "Audio streaming protocol error."
          : "Lỗi giao thức truyền âm thanh.";
      this.callbacks.onError?.(
        translateWsControlEvent(eventType, undefined, code, fallback)
      );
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

  private setState(next: IngestConnectionState): void {
    if (this.state !== next) {
      this.state = next;
      this.callbacks.onStateChange?.(next);
    }
  }
}
