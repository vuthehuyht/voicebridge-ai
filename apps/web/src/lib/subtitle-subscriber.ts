/**
 * WebSocket subscriber for Listener/Host live `SUBTITLE_SEGMENT` fan-out (FR-401 / FR-403).
 * Connects to `/ws/v1/rooms/{roomId}/subscribe` and supports instant language switching
 * (`SWITCH_LANG`) without tearing down the underlying WebSocket connection.
 */

import { getWsBaseUrl } from "./api-base";
import { translateWsControlEvent } from "./errors/error-messages";
import { getCurrentLocale } from "./i18n/locale-store";
import { parseOptionalMs } from "./transcript-time";
import type { SubtitleSegmentPayload } from "./audio-ingest-client";

export type SubscriberConnectionState =
  | "DISCONNECTED"
  | "CONNECTING"
  | "CONNECTED"
  | "RECONNECTING"
  | "ERROR";

export interface SubtitleSubscriberCallbacks {
  onStateChange?: (state: SubscriberConnectionState) => void;
  onSubscribed?: (lang: string) => void;
  onSubtitleSegment?: (payload: SubtitleSegmentPayload) => void;
  onGracefulDegradation?: (message: string) => void;
  onQuotaExhausted?: (message: string) => void;
  onError?: (message: string) => void;
}

export interface SubtitleSubscriberOptions {
  roomId: string;
  token: string;
  lang: string;
  wsBaseUrl?: string;
  maxReconnectAttempts?: number;
  reconnectBaseDelayMs?: number;
  webSocketFactory?: (url: string) => WebSocket;
  callbacks?: SubtitleSubscriberCallbacks;
}

const NON_RETRYABLE_CLOSE_CODES = new Set([4400, 4401, 4402, 4403, 4404, 4409]);
const WS_READY_STATE_OPEN = 1;

export class SubtitleSubscriber {
  private readonly roomId: string;
  private readonly token: string;
  private readonly wsBaseUrl: string;
  private readonly maxReconnectAttempts: number;
  private readonly reconnectBaseDelayMs: number;
  private readonly webSocketFactory: (url: string) => WebSocket;
  private readonly callbacks: SubtitleSubscriberCallbacks;

  private currentLang: string;
  private ws: WebSocket | null = null;
  private state: SubscriberConnectionState = "DISCONNECTED";
  private reconnectAttempts = 0;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private manualDisconnect = false;

  constructor(options: SubtitleSubscriberOptions) {
    this.roomId = options.roomId;
    this.token = options.token;
    this.currentLang = options.lang;
    this.wsBaseUrl = (options.wsBaseUrl ?? getWsBaseUrl()).replace(/\/+$/, "");
    this.maxReconnectAttempts = options.maxReconnectAttempts ?? 5;
    this.reconnectBaseDelayMs = options.reconnectBaseDelayMs ?? 300;
    this.webSocketFactory = options.webSocketFactory ?? ((url) => new WebSocket(url));
    this.callbacks = options.callbacks ?? {};
  }

  get connectionState(): SubscriberConnectionState {
    return this.state;
  }

  connect(): void {
    if (this.ws && this.ws.readyState <= WS_READY_STATE_OPEN) {
      return;
    }
    this.manualDisconnect = false;
    this.clearReconnectTimer();
    this.setState(this.reconnectAttempts > 0 ? "RECONNECTING" : "CONNECTING");

    const wsUrl = `${this.wsBaseUrl}/ws/v1/rooms/${encodeURIComponent(
      this.roomId
    )}/subscribe?token=${encodeURIComponent(this.token)}&lang=${encodeURIComponent(
      this.currentLang
    )}`;
    const socket = this.webSocketFactory(wsUrl);
    this.ws = socket;

    socket.onopen = () => {
      if (this.ws !== socket) {
        return;
      }
      this.reconnectAttempts = 0;
      this.setState("CONNECTED");
    };

    socket.onmessage = (event: MessageEvent) => {
      if (this.ws !== socket) {
        return;
      }
      if (typeof event.data === "string") {
        this.handleMessage(event.data);
      }
    };

    socket.onerror = () => {
      if (this.ws !== socket) {
        return;
      }
      this.callbacks.onError?.("Kết nối phụ đề trực tiếp gặp sự cố tạm thời.");
    };

    socket.onclose = (event: CloseEvent) => {
      if (this.ws !== socket) {
        return;
      }
      this.ws = null;
      if (this.manualDisconnect) {
        this.setState("DISCONNECTED");
        return;
      }
      if (NON_RETRYABLE_CLOSE_CODES.has(event.code)) {
        this.setState("ERROR");
        return;
      }
      this.scheduleReconnect();
    };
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
    this.clearReconnectTimer();
    if (this.ws) {
      this.ws.close(1000, "Listener left");
      this.ws = null;
    }
    this.setState("DISCONNECTED");
  }

  private handleMessage(raw: string): void {
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(raw) as Record<string, unknown>;
    } catch {
      return;
    }

    const eventType = String(parsed.event ?? "");
    if (eventType === "SUBSCRIBED") {
      const serverLang = String(parsed.lang ?? this.currentLang);
      if (
        serverLang !== this.currentLang &&
        this.ws &&
        this.ws.readyState === WS_READY_STATE_OPEN
      ) {
        this.ws.send(JSON.stringify({ type: "SWITCH_LANG", lang: this.currentLang }));
        return;
      }
      this.callbacks.onSubscribed?.(serverLang);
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
      this.setState("DISCONNECTED");
      this.callbacks.onQuotaExhausted?.(message);
      return;
    }

    if (eventType === "ERROR") {
      const code = typeof parsed.code === "string" ? parsed.code : undefined;
      const fallback =
        getCurrentLocale() === "en"
          ? "Live subtitle connection error."
          : "Lỗi kết nối phụ đề trực tiếp.";
      this.callbacks.onError?.(
        translateWsControlEvent(eventType, undefined, code, fallback)
      );
    }
  }

  private scheduleReconnect(): void {
    if (this.reconnectAttempts >= this.maxReconnectAttempts) {
      this.setState("ERROR");
      return;
    }
    this.reconnectAttempts += 1;
    const delayMs = this.reconnectBaseDelayMs * Math.pow(2, this.reconnectAttempts - 1);
    this.setState("RECONNECTING");
    this.clearReconnectTimer();
    this.reconnectTimer = setTimeout(() => {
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
    if (this.state !== next) {
      this.state = next;
      this.callbacks.onStateChange?.(next);
    }
  }
}
