/**
 * AWS AppSync Events WebSocket subscriber for Listener live `SUBTITLE_SEGMENT` and
 * room control fan-out (Spec 03 §2.4 Phase 5).
 *
 * Implements the `aws-appsync-event-ws` subprotocol with per-room `channelPrefix`
 * authorization, dual channel subscription (`/lang/{lang}` + `/control`), instant
 * `switchLanguage`, `ka` keep-alive watchdog, and full-jitter reconnect backoff.
 */

import { translateWsControlEvent } from "./errors/error-messages";
import { getCurrentLocale } from "./i18n/locale-store";
import { roomsMessages, type RoomsMessageKey } from "./i18n/messages/rooms";
import { translateFromDictionary } from "./i18n/translate";
import {
  parseNonNegativeInt,
  parseSpeakerStatus,
  parseSubtitleSegmentPayload,
} from "./subtitle-message-parsers";
import {
  type SubscriberConnectionState,
  type SubtitleSubscriberCallbacks,
} from "./subtitle-subscriber";

export interface AppSyncEventsTransportOptions {
  roomId: string;
  realtimeUrl: string;
  apiKey: string;
  channelPrefix: string;
  lang: string;
  initialLastFinalSeq?: number;
  maxReconnectAttempts?: number;
  reconnectBaseDelayMs?: number;
  reconnectMaxDelayMs?: number;
  random?: () => number;
  watchdogTimeoutMs?: number;
  webSocketFactory?: (url: string, protocols: string[]) => WebSocket;
  onInitialFailure?: () => void;
  callbacks?: SubtitleSubscriberCallbacks;
}

const WS_READY_STATE_CONNECTING = 0;
const WS_READY_STATE_OPEN = 1;
const DEFAULT_RECONNECT_MAX_DELAY_MS = 10_000;
const DEFAULT_HANDSHAKE_TIMEOUT_MS = 10_000;
const DEFAULT_KEEPALIVE_TIMEOUT_MS = 300_000;

function tRooms(key: RoomsMessageKey): string {
  return translateFromDictionary(roomsMessages, getCurrentLocale(), key);
}

function toBase64Url(input: string): string {
  const utf8Bytes = new TextEncoder().encode(input);
  let binary = "";
  for (const byte of utf8Bytes) {
    binary += String.fromCharCode(byte);
  }
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function resolveAppSyncHttpHost(realtimeUrl: string): string | null {
  try {
    const parsed = new URL(realtimeUrl);
    if (parsed.protocol !== "wss:" && parsed.protocol !== "ws:") {
      return null;
    }
    // AWS AppSync Events requires the HTTP API host in header/authorization payloads.
    return parsed.host ? parsed.host.replace("-realtime-api.", "-api.") : null;
  } catch {
    return null;
  }
}

export class AppSyncEventsTransport {
  private readonly roomId: string;
  private readonly realtimeUrl: string;
  private readonly apiKey: string;
  private readonly httpHost: string | null;
  private readonly channelPrefix: string;
  private readonly maxReconnectAttempts: number;
  private readonly reconnectBaseDelayMs: number;
  private readonly reconnectMaxDelayMs: number;
  private readonly random: () => number;
  private readonly explicitWatchdogTimeoutMs: number | undefined;
  private readonly webSocketFactory: (url: string, protocols: string[]) => WebSocket;
  private readonly onInitialFailure?: () => void;
  private readonly callbacks: SubtitleSubscriberCallbacks;

  private currentLang: string;
  private ws: WebSocket | null = null;
  private state: SubscriberConnectionState = "DISCONNECTED";
  private reconnectAttempts = 0;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private watchdogTimer: ReturnType<typeof setTimeout> | null = null;
  private watchdogTimeoutMs: number;
  private manualDisconnect = false;
  private socketAcked = false;
  private hasAckedOnce = false;
  private hasSubscribedOnce = false;
  private pendingReconnect = false;
  private lastFinalSeqStart: number;
  private subCounter = 0;
  private langSubId: string | null = null;
  private controlSubId: string | null = null;
  private langSubConfirmed = false;
  private controlSubConfirmed = false;
  private networkListenersBound = false;

  constructor(options: AppSyncEventsTransportOptions) {
    this.roomId = options.roomId;
    this.realtimeUrl = options.realtimeUrl;
    this.apiKey = options.apiKey;
    this.httpHost = resolveAppSyncHttpHost(options.realtimeUrl);
    this.channelPrefix = options.channelPrefix.replace(/\/+$/, "");
    this.currentLang = options.lang;
    this.lastFinalSeqStart = options.initialLastFinalSeq ?? 0;
    this.maxReconnectAttempts = options.maxReconnectAttempts ?? 5;
    this.reconnectBaseDelayMs = options.reconnectBaseDelayMs ?? 300;
    this.reconnectMaxDelayMs = options.reconnectMaxDelayMs ?? DEFAULT_RECONNECT_MAX_DELAY_MS;
    this.random = options.random ?? Math.random;
    this.explicitWatchdogTimeoutMs = options.watchdogTimeoutMs;
    this.watchdogTimeoutMs = this.explicitWatchdogTimeoutMs ?? DEFAULT_HANDSHAKE_TIMEOUT_MS;
    this.webSocketFactory =
      options.webSocketFactory ?? ((url, protocols) => new WebSocket(url, protocols));
    this.onInitialFailure = options.onInitialFailure;
    this.callbacks = options.callbacks ?? {};
  }

  get connectionState(): SubscriberConnectionState {
    return this.state;
  }

  get lastReceivedSeq(): number {
    return this.lastFinalSeqStart;
  }

  noteFinalSeq(seq: number): void {
    if (Number.isFinite(seq) && seq > this.lastFinalSeqStart) {
      this.lastFinalSeqStart = seq;
    }
  }

  connect(): void {
    if (
      this.ws &&
      (this.ws.readyState === WS_READY_STATE_OPEN ||
        this.ws.readyState === WS_READY_STATE_CONNECTING)
    ) {
      return;
    }
    if (!this.httpHost) {
      if (this.onInitialFailure) {
        this.triggerFallback();
      } else {
        this.setState("ERROR");
        this.callbacks.onError?.(tRooms("guest.wsErrorFallback"));
      }
      return;
    }
    this.manualDisconnect = false;
    this.clearReconnectTimer();
    this.watchNetworkRecovery();
    if (this.state !== "OFFLINE") {
      this.setState(this.reconnectAttempts > 0 ? "RECONNECTING" : "CONNECTING");
    }
    this.openSocket();
  }

  retryNow(): void {
    if (this.manualDisconnect) {
      return;
    }
    this.reconnectAttempts = 0;
    this.clearReconnectTimer();
    this.connect();
  }

  switchLanguage(nextLang: string): void {
    const cleaned = nextLang.trim();
    if (!cleaned || cleaned === this.currentLang) {
      return;
    }
    const previousSubId = this.langSubId;
    this.currentLang = cleaned;
    if (this.ws && this.ws.readyState === WS_READY_STATE_OPEN && this.socketAcked) {
      if (previousSubId) {
        this.ws.send(JSON.stringify({ type: "unsubscribe", id: previousSubId }));
      }
      this.langSubConfirmed = false;
      this.langSubId = this.sendSubscribe(`${this.channelPrefix}/lang/${cleaned}`);
    }
  }

  disconnect(): void {
    this.teardownSocket(1000, "Client disconnect");
    this.setState("DISCONNECTED");
  }

  private teardownSocket(closeCode?: number, closeReason?: string): void {
    this.manualDisconnect = true;
    this.socketAcked = false;
    this.langSubId = null;
    this.controlSubId = null;
    this.clearReconnectTimer();
    this.stopWatchdog();
    this.unwatchNetworkRecovery();
    const socket = this.ws;
    this.ws = null;
    if (socket) {
      socket.onopen = null;
      socket.onmessage = null;
      socket.onerror = null;
      socket.onclose = null;
      if (
        socket.readyState === WS_READY_STATE_OPEN ||
        socket.readyState === WS_READY_STATE_CONNECTING
      ) {
        if (closeCode !== undefined) {
          socket.close(closeCode, closeReason);
        } else {
          socket.close();
        }
      }
    }
  }

  private triggerFallback(): void {
    this.teardownSocket(1000, "Fallback to WebSocket subscriber");
    this.onInitialFailure?.();
  }

  private openSocket(): void {
    if (!this.httpHost) {
      this.triggerFallback();
      return;
    }
    this.socketAcked = false;
    this.langSubId = null;
    this.controlSubId = null;
    this.langSubConfirmed = false;
    this.controlSubConfirmed = false;

    const authHeader = toBase64Url(
      JSON.stringify({
        host: this.httpHost,
        "x-api-key": this.apiKey,
      })
    );
    let socket: WebSocket;
    try {
      socket = this.webSocketFactory(this.realtimeUrl, [
        "aws-appsync-event-ws",
        `header-${authHeader}`,
      ]);
    } catch {
      if (!this.hasAckedOnce && this.onInitialFailure) {
        this.triggerFallback();
        return;
      }
      this.scheduleReconnect();
      return;
    }
    this.ws = socket;
    this.watchdogTimeoutMs = this.explicitWatchdogTimeoutMs ?? DEFAULT_HANDSHAKE_TIMEOUT_MS;
    this.resetWatchdog();

    socket.onopen = () => {
      if (this.ws !== socket || this.manualDisconnect) {
        return;
      }
      socket.send(JSON.stringify({ type: "connection_init" }));
    };

    socket.onmessage = (event) => {
      if (this.ws !== socket || this.manualDisconnect) {
        return;
      }
      this.resetWatchdog();
      if (typeof event.data === "string") {
        this.handleFrame(socket, event.data);
      }
    };

    socket.onerror = () => {
      // Close handler manages initial fallback or backoff reconnect.
    };

    socket.onclose = () => {
      if (this.ws === socket) {
        this.ws = null;
      }
      this.socketAcked = false;
      this.stopWatchdog();
      if (this.manualDisconnect) {
        return;
      }
      if (!this.hasAckedOnce && this.onInitialFailure) {
        this.triggerFallback();
        return;
      }
      this.pendingReconnect = this.hasSubscribedOnce;
      this.scheduleReconnect();
    };
  }

  private handleFrame(socket: WebSocket, raw: string): void {
    let frame: Record<string, unknown>;
    try {
      frame = JSON.parse(raw) as Record<string, unknown>;
    } catch {
      return;
    }

    const msgType = frame.type;
    if (msgType === "ka") {
      return;
    }

    if (msgType === "connection_ack") {
      this.socketAcked = true;
      this.hasAckedOnce = true;
      const serverTimeout = Number(frame.connectionTimeoutMs);
      if (this.explicitWatchdogTimeoutMs !== undefined) {
        this.watchdogTimeoutMs = this.explicitWatchdogTimeoutMs;
      } else if (Number.isFinite(serverTimeout) && serverTimeout > 0) {
        this.watchdogTimeoutMs = serverTimeout;
      } else {
        this.watchdogTimeoutMs = DEFAULT_KEEPALIVE_TIMEOUT_MS;
      }
      this.resetWatchdog();
      this.langSubConfirmed = false;
      this.controlSubConfirmed = false;
      this.langSubId = this.sendSubscribe(`${this.channelPrefix}/lang/${this.currentLang}`);
      this.controlSubId = this.sendSubscribe(`${this.channelPrefix}/control`);
      return;
    }

    if (msgType === "connection_error") {
      if (this.onInitialFailure) {
        this.triggerFallback();
        return;
      }
      this.teardownSocket(1000, "AppSync connection error");
      this.setState("ERROR");
      this.callbacks.onError?.(tRooms("guest.wsErrorFallback"));
      return;
    }

    if (msgType === "subscribe_success") {
      const subId = typeof frame.id === "string" ? frame.id : "";
      if (subId === this.langSubId) {
        this.langSubConfirmed = true;
      } else if (subId === this.controlSubId) {
        this.controlSubConfirmed = true;
      }
      if (this.langSubConfirmed && this.controlSubConfirmed) {
        const isReconnect = this.pendingReconnect;
        this.pendingReconnect = false;
        this.hasSubscribedOnce = true;
        this.reconnectAttempts = 0;
        this.setState("CONNECTED");
        this.callbacks.onSubscribed?.(this.currentLang, {
          isReconnect,
          afterSeq: this.lastFinalSeqStart,
          serverCatchUp: false,
        });
      }
      return;
    }

    if (msgType === "subscribe_error") {
      if (!this.hasSubscribedOnce && this.onInitialFailure) {
        this.triggerFallback();
        return;
      }
      this.callbacks.onError?.(tRooms("guest.wsErrorFallback"));
      return;
    }

    if (msgType === "data" && typeof frame.event === "string") {
      if (
        typeof frame.id === "string" &&
        frame.id !== this.langSubId &&
        frame.id !== this.controlSubId
      ) {
        return;
      }
      this.handleDataEvent(frame.event);
    }
  }

  private sendSubscribe(channel: string): string {
    const id = `sub-${++this.subCounter}`;
    this.ws?.send(
      JSON.stringify({
        type: "subscribe",
        id,
        channel,
        authorization: {
          host: this.httpHost,
          "x-api-key": this.apiKey,
        },
      })
    );
    return id;
  }

  private handleDataEvent(rawEventJson: string): void {
    let envelope: Record<string, unknown>;
    try {
      envelope = JSON.parse(rawEventJson) as Record<string, unknown>;
    } catch {
      return;
    }

    const payload =
      typeof envelope.payload === "object" && envelope.payload !== null
        ? (envelope.payload as Record<string, unknown>)
        : envelope;
    const eventType = String(payload.event ?? envelope.eventType ?? "");

    if (eventType === "SUBTITLE_SEGMENT") {
      this.dispatchSubtitleSegment(payload);
      return;
    }

    if (eventType === "SPEAKER_STATUS") {
      const status = parseSpeakerStatus(payload.status);
      if (status) {
        this.callbacks.onSpeakerStatus?.(status);
      }
      return;
    }

    if (eventType === "BACKFILL_COMPLETED") {
      const backfillVersion = parseNonNegativeInt(payload.backfillVersion);
      if (backfillVersion !== undefined) {
        this.callbacks.onBackfillCompleted?.(backfillVersion);
      }
      return;
    }

    if (eventType === "ROOM_STATE_CHANGED") {
      if (typeof payload.status === "string") {
        this.callbacks.onRoomStateChanged?.(
          payload.status,
          typeof payload.reason === "string" ? payload.reason : undefined
        );
      }
      return;
    }

    if (eventType === "GRACEFUL_DEGRADATION") {
      const reason = typeof payload.reason === "string" ? payload.reason : undefined;
      this.callbacks.onGracefulDegradation?.(translateWsControlEvent(eventType, reason));
      return;
    }

    if (eventType === "QUOTA_EXHAUSTED") {
      const reason = typeof payload.reason === "string" ? payload.reason : undefined;
      const message = translateWsControlEvent(eventType, reason);
      this.disconnect();
      this.callbacks.onQuotaExhausted?.(message);
      return;
    }

    if (eventType === "ROOM_ENDED") {
      this.disconnect();
      this.callbacks.onRoomEnded?.(tRooms("guest.roomEndedByHost"));
    }
  }

  private dispatchSubtitleSegment(parsed: Record<string, unknown>): void {
    const segment = parseSubtitleSegmentPayload(parsed, this.roomId);
    if (!segment) {
      return;
    }
    if (segment.isFinal && segment.seqStart > this.lastFinalSeqStart) {
      this.lastFinalSeqStart = segment.seqStart;
    }
    this.callbacks.onSubtitleSegment?.(segment);
  }

  private resetWatchdog(): void {
    this.stopWatchdog();
    if (this.watchdogTimeoutMs <= 0) {
      return;
    }
    this.watchdogTimer = setTimeout(() => {
      this.watchdogTimer = null;
      const socket = this.ws;
      if (
        socket &&
        (socket.readyState === WS_READY_STATE_OPEN ||
          socket.readyState === WS_READY_STATE_CONNECTING)
      ) {
        socket.close(4000, "AppSync keep-alive timeout");
      }
    }, this.watchdogTimeoutMs);
  }

  private stopWatchdog(): void {
    if (this.watchdogTimer !== null) {
      clearTimeout(this.watchdogTimer);
      this.watchdogTimer = null;
    }
  }

  private scheduleReconnect(): void {
    this.clearReconnectTimer();
    const attempt = this.reconnectAttempts;
    this.reconnectAttempts += 1;
    this.setState(attempt >= this.maxReconnectAttempts ? "OFFLINE" : "RECONNECTING");
    const capMs = Math.min(this.reconnectMaxDelayMs, this.reconnectBaseDelayMs * 2 ** attempt);
    const delayMs = Math.max(0, Math.round(this.random() * capMs));
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this.connect();
    }, delayMs);
  }

  private clearReconnectTimer(): void {
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }

  private setState(next: SubscriberConnectionState): void {
    if (this.state === next) {
      return;
    }
    this.state = next;
    this.callbacks.onStateChange?.(next);
  }

  private readonly handleOnlineOrVisible = () => {
    if (this.manualDisconnect) {
      return;
    }
    if (typeof document !== "undefined" && document.visibilityState === "hidden") {
      return;
    }
    if (this.state === "RECONNECTING" || this.state === "OFFLINE") {
      this.retryNow();
    }
  };

  private watchNetworkRecovery(): void {
    if (this.networkListenersBound || typeof window === "undefined") {
      return;
    }
    window.addEventListener("online", this.handleOnlineOrVisible);
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", this.handleOnlineOrVisible);
    }
    this.networkListenersBound = true;
  }

  private unwatchNetworkRecovery(): void {
    if (!this.networkListenersBound || typeof window === "undefined") {
      return;
    }
    window.removeEventListener("online", this.handleOnlineOrVisible);
    if (typeof document !== "undefined") {
      document.removeEventListener("visibilitychange", this.handleOnlineOrVisible);
    }
    this.networkListenersBound = false;
  }
}
