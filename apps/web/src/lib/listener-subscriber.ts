/**
 * Dual-mode Listener Subscriber Factory (Spec 03 §2.4 Phase 5).
 *
 * Uses AWS AppSync Events (`AppSyncEventsTransport`) when `JoinRoomResponse.realtime`
 * is present, and transparently falls back to backend `/ws/v1/rooms/{roomId}/subscribe`
 * (`SubtitleSubscriber`) when AppSync is unconfigured (`local`/`test`) or fails initial
 * handshake/auth.
 */

import { AppSyncEventsTransport } from "./appsync-events-transport";
import type { RealtimeTransportConfig } from "./room-api";
import {
  type SubscriberConnectionState,
  SubtitleSubscriber,
  type SubtitleSubscriberCallbacks,
  type SubtitleSubscriberOptions,
} from "./subtitle-subscriber";

export interface ListenerSubscriber {
  readonly connectionState: SubscriberConnectionState;
  readonly lastReceivedSeq: number;
  noteFinalSeq(seq: number): void;
  connect(): void;
  retryNow(): void;
  switchLanguage(nextLang: string): void;
  disconnect(): void;
}

export interface CreateListenerSubscriberOptions
  extends Omit<SubtitleSubscriberOptions, "webSocketFactory"> {
  realtime?: RealtimeTransportConfig | null;
  webSocketFactory?: (url: string) => WebSocket;
  appSyncWebSocketFactory?: (url: string, protocols: string[]) => WebSocket;
}

class DualModeListenerSubscriber implements ListenerSubscriber {
  private active: ListenerSubscriber;
  private currentLang: string;
  private disconnected = false;

  constructor(private readonly options: CreateListenerSubscriberOptions) {
    this.currentLang = options.lang;
    const rt = options.realtime;
    if (rt && rt.transport === "appsync") {
      this.active = new AppSyncEventsTransport({
        roomId: options.roomId,
        realtimeUrl: rt.realtimeUrl,
        apiKey: rt.apiKey,
        channelPrefix: rt.channelPrefix,
        lang: options.lang,
        maxReconnectAttempts: options.maxReconnectAttempts,
        reconnectBaseDelayMs: options.reconnectBaseDelayMs,
        reconnectMaxDelayMs: options.reconnectMaxDelayMs,
        random: options.random,
        watchdogTimeoutMs: options.watchdogTimeoutMs,
        webSocketFactory: options.appSyncWebSocketFactory,
        callbacks: options.callbacks,
        onInitialFailure: () => {
          this.fallbackToBackendSubscribe();
        },
      });
    } else {
      this.active = this.createBackendSubscriber(options.lang, options.callbacks);
    }
  }

  get connectionState(): SubscriberConnectionState {
    return this.active.connectionState;
  }

  get lastReceivedSeq(): number {
    return this.active.lastReceivedSeq;
  }

  noteFinalSeq(seq: number): void {
    this.active.noteFinalSeq(seq);
  }

  connect(): void {
    this.disconnected = false;
    this.active.connect();
  }

  retryNow(): void {
    this.active.retryNow();
  }

  switchLanguage(nextLang: string): void {
    const cleaned = nextLang.trim();
    if (cleaned) {
      this.currentLang = cleaned;
    }
    this.active.switchLanguage(nextLang);
  }

  disconnect(): void {
    this.disconnected = true;
    this.active.disconnect();
  }

  private fallbackToBackendSubscribe(): void {
    if (this.disconnected) {
      return;
    }
    const lastSeq = this.active.lastReceivedSeq;
    const fallback = this.createBackendSubscriber(
      this.currentLang,
      this.options.callbacks
    );
    if (lastSeq > 0) {
      fallback.noteFinalSeq(lastSeq);
    }
    this.active = fallback;
    fallback.connect();
  }

  private createBackendSubscriber(
    lang: string,
    callbacks?: SubtitleSubscriberCallbacks
  ): SubtitleSubscriber {
    return new SubtitleSubscriber({
      ...this.options,
      lang,
      callbacks,
    });
  }
}

export function createListenerSubscriber(
  options: CreateListenerSubscriberOptions
): ListenerSubscriber {
  return new DualModeListenerSubscriber(options);
}
