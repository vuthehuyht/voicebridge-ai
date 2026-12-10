/**
 * WebSocket subscriber for Listener/Host live `SUBTITLE_SEGMENT` fan-out (FR-401 / FR-403).
 * Connects to `/ws/v1/rooms/{roomId}/subscribe` and supports instant language switching
 * (`SWITCH_LANG`), 20s PING + 45s watchdog, Final-only afterSeq resync, and OFFLINE retry.
 */

import { getWsBaseUrl } from "./api-base";
import { translateWsControlEvent } from "./errors/error-messages";
import { getCurrentLocale } from "./i18n/locale-store";
import { roomsMessages, type RoomsMessageKey } from "./i18n/messages/rooms";
import { translateFromDictionary } from "./i18n/translate";
import { parseOptionalMs } from "./transcript-time";
import type { SubtitleSegmentPayload } from "./audio-ingest-client";

export type SubscriberConnectionState =
  | "DISCONNECTED"
  | "CONNECTING"
  | "CONNECTED"
  | "RECONNECTING"
  | "OFFLINE"
  | "ERROR";

/** Whether the room's speaker ingest socket is connected (spec 03 §2.6.5). */
export type SpeakerStatus = "ONLINE" | "RECONNECTING";

export interface SubscribedInfo {
  isReconnect: boolean;
  afterSeq: number;
  serverCatchUp: boolean;
  /** Absent when the server could not read it; keep the previous banner state then. */
  speakerStatus?: SpeakerStatus;
  /** Bumped after each offline backfill; a higher value than known means rehydrate. */
  backfillVersion?: number;
  /** Live room status, restated because ROOM_STATE_CHANGED may be missed while offline. */
  roomStatus?: string;
}

export interface SubtitleSubscriberCallbacks {
  onStateChange?: (state: SubscriberConnectionState) => void;
  onSubscribed?: (lang: string, info?: SubscribedInfo) => void;
  onCatchUpTruncated?: (nextAfterSeq: number) => void;
  onSubtitleSegment?: (payload: SubtitleSegmentPayload) => void;
  onGracefulDegradation?: (message: string) => void;
  onQuotaExhausted?: (message: string) => void;
  onRoomEnded?: (message: string) => void;
  onSpeakerStatus?: (status: SpeakerStatus) => void;
  onBackfillCompleted?: (backfillVersion: number) => void;
  onRoomStateChanged?: (status: string, reason?: string) => void;
  onError?: (message: string) => void;
}

function parseSpeakerStatus(raw: unknown): SpeakerStatus | undefined {
  return raw === "ONLINE" || raw === "RECONNECTING" ? raw : undefined;
}

function parseNonNegativeInt(raw: unknown): number | undefined {
  return typeof raw === "number" && Number.isInteger(raw) && raw >= 0 ? raw : undefined;
}

export interface SubtitleSubscriberOptions {
  roomId: string;
  token?: string;
  getToken?: (options?: { forceRefresh?: boolean }) => Promise<string | null>;
  lang: string;
  wsBaseUrl?: string;
  maxReconnectAttempts?: number;
  reconnectBaseDelayMs?: number;
  reconnectMaxDelayMs?: number;
  random?: () => number;
  pingIntervalMs?: number;
  watchdogTimeoutMs?: number;
  webSocketFactory?: (url: string) => WebSocket;
  callbacks?: SubtitleSubscriberCallbacks;
}

const WS_CLOSE_TRY_AGAIN_LATER = 1013;
const WS_CLOSE_UNAUTHORIZED = 4401;
const WS_CLOSE_CONFLICT = 4409;
const NON_RETRYABLE_CLOSE_CODES = new Set([4400, 4402, 4403, 4404, WS_CLOSE_CONFLICT]);
const WS_READY_STATE_CONNECTING = 0;
const WS_READY_STATE_OPEN = 1;
const DEFAULT_PING_INTERVAL_MS = 20_000;
const DEFAULT_WATCHDOG_TIMEOUT_MS = 45_000;
const DEFAULT_RECONNECT_MAX_DELAY_MS = 10_000;

function tRooms(key: RoomsMessageKey, params?: Record<string, string | number>): string {
  return translateFromDictionary(roomsMessages, getCurrentLocale(), key, params);
}

function isTooManyConnectionsReason(reason: string): boolean {
  return reason.toLowerCase().includes("too many");
}

function closeCodeMessage(code: number, reason: string): string {
  if (code === 4403) {
    return tRooms("guest.wsForbidden");
  }
  if (code === 4404) {
    return tRooms("guest.wsRoomNotFound");
  }
  if (code === WS_CLOSE_CONFLICT) {
    return isTooManyConnectionsReason(reason)
      ? tRooms("guest.wsTooManyConnections")
      : tRooms("guest.wsRoomEnded");
  }
  return tRooms("guest.wsClosedGeneric", { code });
}

export class SubtitleSubscriber {
  private readonly roomId: string;
  private readonly staticToken: string | undefined;
  private readonly getToken?: (options?: { forceRefresh?: boolean }) => Promise<string | null>;
  private readonly wsBaseUrl: string;
  private readonly maxReconnectAttempts: number;
  private readonly reconnectBaseDelayMs: number;
  private readonly reconnectMaxDelayMs: number;
  private readonly random: () => number;
  private readonly pingIntervalMs: number;
  private readonly watchdogTimeoutMs: number;
  private readonly webSocketFactory: (url: string) => WebSocket;
  private readonly callbacks: SubtitleSubscriberCallbacks;

  private currentLang: string;
  private ws: WebSocket | null = null;
  private state: SubscriberConnectionState = "DISCONNECTED";
  private reconnectAttempts = 0;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private pingTimer: ReturnType<typeof setInterval> | null = null;
  private watchdogTimer: ReturnType<typeof setTimeout> | null = null;
  private manualDisconnect = false;
  private connectGeneration = 0;
  private authRefreshAttempted = false;
  private hasConnectedOnce = false;
  private pendingReconnect = false;
  private lastFinalSeqStart = 0;

  constructor(options: SubtitleSubscriberOptions) {
    if (!options.token && !options.getToken) {
      throw new Error("SubtitleSubscriber requires either `token` or `getToken`");
    }
    this.roomId = options.roomId;
    this.staticToken = options.token;
    this.getToken = options.getToken;
    this.currentLang = options.lang;
    this.wsBaseUrl = (options.wsBaseUrl ?? getWsBaseUrl()).replace(/\/+$/, "");
    this.maxReconnectAttempts = options.maxReconnectAttempts ?? 5;
    this.reconnectBaseDelayMs = options.reconnectBaseDelayMs ?? 300;
    this.reconnectMaxDelayMs = options.reconnectMaxDelayMs ?? DEFAULT_RECONNECT_MAX_DELAY_MS;
    this.random = options.random ?? Math.random;
    this.pingIntervalMs = options.pingIntervalMs ?? DEFAULT_PING_INTERVAL_MS;
    this.watchdogTimeoutMs = options.watchdogTimeoutMs ?? DEFAULT_WATCHDOG_TIMEOUT_MS;
    this.webSocketFactory = options.webSocketFactory ?? ((url) => new WebSocket(url));
    this.callbacks = options.callbacks ?? {};
  }

  get connectionState(): SubscriberConnectionState {
    return this.state;
  }

  get lastReceivedSeq(): number {
    return this.lastFinalSeqStart;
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
      this.enterTerminalError(tRooms("guest.wsSessionExpired"));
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
      lang: this.currentLang,
    });
    if (this.lastFinalSeqStart > 0) {
      params.set("afterSeq", String(this.lastFinalSeqStart));
    }
    const wsUrl = `${this.wsBaseUrl}/ws/v1/rooms/${encodeURIComponent(
      this.roomId
    )}/subscribe?${params.toString()}`;
    const socket = this.webSocketFactory(wsUrl);
    this.ws = socket;

    socket.onopen = () => {
      if (this.ws !== socket) {
        return;
      }
      this.setState("CONNECTED");
      this.startHeartbeatAndWatchdog();
    };

    socket.onmessage = (event: MessageEvent) => {
      if (this.ws !== socket) {
        return;
      }
      this.resetWatchdog();
      if (typeof event.data === "string") {
        this.handleMessage(event.data);
      }
    };

    socket.onerror = () => {
      if (
        this.ws !== socket ||
        this.state === "CONNECTING" ||
        this.state === "RECONNECTING" ||
        this.state === "OFFLINE"
      ) {
        return;
      }
      this.callbacks.onError?.(tRooms("guest.wsTempError"));
    };

    socket.onclose = (event: CloseEvent) => {
      if (this.ws !== socket) {
        return;
      }
      this.ws = null;
      this.stopHeartbeatAndWatchdog();
      if (this.manualDisconnect) {
        this.setState("DISCONNECTED");
        return;
      }
      if (event.code === WS_CLOSE_UNAUTHORIZED) {
        if (this.getToken && !this.authRefreshAttempted) {
          this.authRefreshAttempted = true;
          if (this.hasConnectedOnce) {
            this.pendingReconnect = true;
          }
          this.setState("RECONNECTING");
          const nextGen = ++this.connectGeneration;
          void this.resolveTokenAndOpen(nextGen, { forceRefresh: true });
          return;
        }
        this.enterTerminalError(tRooms("guest.wsSessionExpired"));
        return;
      }
      if (event.code === WS_CLOSE_CONFLICT && !isTooManyConnectionsReason(event.reason)) {
        this.manualDisconnect = true;
        this.clearReconnectTimer();
        this.unwatchNetworkRecovery();
        this.setState("DISCONNECTED");
        const endedMessage = tRooms("guest.wsRoomEnded");
        if (this.callbacks.onRoomEnded) {
          this.callbacks.onRoomEnded(endedMessage);
        } else {
          this.callbacks.onError?.(endedMessage);
        }
        return;
      }
      if (NON_RETRYABLE_CLOSE_CODES.has(event.code)) {
        this.enterTerminalError(closeCodeMessage(event.code, event.reason));
        return;
      }
      if (this.hasConnectedOnce) {
        this.pendingReconnect = true;
      }
      this.scheduleReconnect(event.code);
    };
  }

  noteFinalSeq(seq: number): void {
    if (Number.isFinite(seq) && seq > this.lastFinalSeqStart) {
      this.lastFinalSeqStart = seq;
    }
  }

  retryNow(): void {
    if (this.manualDisconnect || this.reconnectTimer === null) {
      return;
    }
    this.clearReconnectTimer();
    this.connect();
  }

  switchLanguage(nextLang: string): void {
    const trimmed = nextLang.trim();
    if (!trimmed || trimmed === this.currentLang) {
      return;
    }
    this.currentLang = trimmed;
    if (this.ws && this.ws.readyState === WS_READY_STATE_OPEN) {
      this.ws.send(JSON.stringify({ type: "SWITCH_LANG", lang: trimmed }));
    }
  }

  disconnect(): void {
    this.manualDisconnect = true;
    this.connectGeneration += 1;
    this.authRefreshAttempted = false;
    this.clearReconnectTimer();
    this.stopHeartbeatAndWatchdog();
    this.unwatchNetworkRecovery();
    if (this.ws) {
      const socket = this.ws;
      this.ws = null;
      if (
        socket.readyState === WS_READY_STATE_OPEN ||
        socket.readyState === WS_READY_STATE_CONNECTING
      ) {
        socket.close(1000, "Listener left");
      }
    }
    this.setState("DISCONNECTED");
  }

  private enterTerminalError(message: string): void {
    this.clearReconnectTimer();
    this.stopHeartbeatAndWatchdog();
    this.unwatchNetworkRecovery();
    this.setState("ERROR");
    this.callbacks.onError?.(message);
  }

  private handleMessage(raw: string): void {
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(raw) as Record<string, unknown>;
    } catch {
      return;
    }

    const eventType = String(parsed.event ?? "");
    if (eventType === "PONG") {
      return;
    }

    if (eventType === "SUBSCRIBED") {
      // Only reset auth & reconnect guards once handshake succeeds (SUBSCRIBED arrives);
      // socket.onopen fires before close(4401/1013) because the server accepts first.
      this.authRefreshAttempted = false;
      this.reconnectAttempts = 0;
      const serverLang = String(parsed.lang ?? this.currentLang);
      if (
        serverLang !== this.currentLang &&
        this.ws &&
        this.ws.readyState === WS_READY_STATE_OPEN
      ) {
        this.ws.send(JSON.stringify({ type: "SWITCH_LANG", lang: this.currentLang }));
        return;
      }
      const isReconnect = this.pendingReconnect;
      this.pendingReconnect = false;
      this.hasConnectedOnce = true;
      const serverCatchUp = typeof parsed.catchUpCount === "number";
      this.callbacks.onSubscribed?.(serverLang, {
        isReconnect,
        afterSeq: this.lastFinalSeqStart,
        serverCatchUp,
        speakerStatus: parseSpeakerStatus(parsed.speakerStatus),
        backfillVersion: parseNonNegativeInt(parsed.backfillVersion),
        roomStatus:
          typeof parsed.roomStatus === "string" && parsed.roomStatus
            ? parsed.roomStatus
            : undefined,
      });
      return;
    }

    if (eventType === "SPEAKER_STATUS") {
      const status = parseSpeakerStatus(parsed.status);
      if (status) {
        this.callbacks.onSpeakerStatus?.(status);
      }
      return;
    }

    if (eventType === "BACKFILL_COMPLETED") {
      const version = parseNonNegativeInt(parsed.backfillVersion);
      if (version !== undefined) {
        this.callbacks.onBackfillCompleted?.(version);
      }
      return;
    }

    if (eventType === "ROOM_STATE_CHANGED") {
      if (typeof parsed.status === "string") {
        this.callbacks.onRoomStateChanged?.(
          parsed.status,
          typeof parsed.reason === "string" ? parsed.reason : undefined
        );
      }
      return;
    }

    if (eventType === "CATCHUP_TRUNCATED") {
      const nextAfterSeq = Number(parsed.nextAfterSeq);
      if (Number.isFinite(nextAfterSeq)) {
        this.callbacks.onCatchUpTruncated?.(nextAfterSeq);
      }
      return;
    }

    if (eventType === "SUBTITLE_SEGMENT") {
      const sourceText = String(parsed.sourceText ?? "").trim();
      const isFinal = Boolean(parsed.isFinal);
      const rawTranslated =
        typeof parsed.translatedText === "string" ? parsed.translatedText.trim() : "";
      const translatedText = rawTranslated || (isFinal ? sourceText : "");
      const targetLang = String(parsed.targetLang ?? "").trim();
      if (!sourceText || !translatedText || !targetLang) {
        return;
      }
      const seqStart = Number(parsed.seqStart ?? 0);
      const seqEnd = Number(parsed.seqEnd ?? seqStart);
      const safeSeqStart = Number.isFinite(seqStart) ? seqStart : 0;
      const safeSeqEnd = Number.isFinite(seqEnd) ? seqEnd : safeSeqStart;
      // Cursor afterSeq tracks only Final seqStart so a dropped Partial never skips its Final.
      if (isFinal && safeSeqStart > this.lastFinalSeqStart) {
        this.lastFinalSeqStart = safeSeqStart;
      }
      const ts = Number(parsed.ts ?? Date.now());
      this.callbacks.onSubtitleSegment?.({
        roomId: String(parsed.roomId ?? this.roomId),
        segmentId: String(parsed.segmentId ?? `seg-${safeSeqStart}`),
        seqStart: safeSeqStart,
        seqEnd: safeSeqEnd,
        isFinal,
        replay: parsed.replay === true ? true : undefined,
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

    if (eventType === "GRACEFUL_DEGRADATION") {
      const reason = typeof parsed.reason === "string" ? parsed.reason : undefined;
      this.callbacks.onGracefulDegradation?.(
        translateWsControlEvent(eventType, reason)
      );
      return;
    }

    if (eventType === "QUOTA_EXHAUSTED") {
      const reason = typeof parsed.reason === "string" ? parsed.reason : undefined;
      const message = translateWsControlEvent(eventType, reason);
      this.manualDisconnect = true;
      this.clearReconnectTimer();
      this.stopHeartbeatAndWatchdog();
      this.unwatchNetworkRecovery();
      this.setState("DISCONNECTED");
      this.callbacks.onQuotaExhausted?.(message);
      return;
    }

    if (eventType === "ERROR") {
      const code = typeof parsed.code === "string" ? parsed.code : undefined;
      this.callbacks.onError?.(
        translateWsControlEvent(eventType, undefined, code, tRooms("guest.wsErrorFallback"))
      );
    }
  }

  private startHeartbeatAndWatchdog(): void {
    this.stopHeartbeatAndWatchdog();
    if (this.pingIntervalMs > 0) {
      this.pingTimer = setInterval(() => {
        if (this.ws && this.ws.readyState === WS_READY_STATE_OPEN) {
          this.ws.send(JSON.stringify({ type: "PING" }));
        }
      }, this.pingIntervalMs);
    }
    this.resetWatchdog();
  }

  private resetWatchdog(): void {
    if (this.watchdogTimer !== null) {
      clearTimeout(this.watchdogTimer);
      this.watchdogTimer = null;
    }
    if (this.watchdogTimeoutMs <= 0) {
      return;
    }
    this.watchdogTimer = setTimeout(() => {
      this.watchdogTimer = null;
      const socket = this.ws;
      if (socket && socket.readyState === WS_READY_STATE_OPEN) {
        socket.close(4000, "Heartbeat timeout");
      }
    }, this.watchdogTimeoutMs);
  }

  private stopHeartbeatAndWatchdog(): void {
    if (this.pingTimer !== null) {
      clearInterval(this.pingTimer);
      this.pingTimer = null;
    }
    if (this.watchdogTimer !== null) {
      clearTimeout(this.watchdogTimer);
      this.watchdogTimer = null;
    }
  }

  private scheduleReconnect(closeCode?: number): void {
    const immediateOnSlowClose =
      closeCode === WS_CLOSE_TRY_AGAIN_LATER && this.reconnectAttempts === 0;
    this.reconnectAttempts += 1;
    let delayMs: number;
    if (immediateOnSlowClose) {
      delayMs = 0;
    } else {
      const cap = Math.min(
        this.reconnectMaxDelayMs,
        this.reconnectBaseDelayMs * Math.pow(2, this.reconnectAttempts - 1)
      );
      delayMs = this.random() * cap;
    }
    if (this.reconnectAttempts <= this.maxReconnectAttempts) {
      this.setState("RECONNECTING");
    } else {
      this.setState("OFFLINE");
    }
    this.clearReconnectTimer();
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

  private setState(next: SubscriberConnectionState): void {
    if (this.state !== next) {
      this.state = next;
      this.callbacks.onStateChange?.(next);
    }
  }
}
