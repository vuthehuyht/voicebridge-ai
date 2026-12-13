import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppSyncEventsTransport } from "./appsync-events-transport";
import type { SubtitleSegmentPayload } from "./audio-ingest-client";

class FakeAppSyncWebSocket {
  static instances: FakeAppSyncWebSocket[] = [];
  readyState = 0; // CONNECTING
  onopen: (() => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: (() => void) | null = null;
  onclose: ((event: CloseEvent) => void) | null = null;
  sent: Array<Record<string, unknown>> = [];
  closedWith: { code?: number; reason?: string } | null = null;

  constructor(
    public readonly url: string,
    public readonly protocols: string[]
  ) {
    FakeAppSyncWebSocket.instances.push(this);
  }

  send(raw: string): void {
    this.sent.push(JSON.parse(raw) as Record<string, unknown>);
  }

  close(code?: number, reason?: string): void {
    this.readyState = 3; // CLOSED
    this.closedWith = { code, reason };
    this.onclose?.({ code: code ?? 1000, reason: reason ?? "" } as CloseEvent);
  }

  emitOpen(): void {
    this.readyState = 1; // OPEN
    this.onopen?.();
  }

  emitFrame(frame: Record<string, unknown>): void {
    this.onmessage?.({ data: JSON.stringify(frame) } as MessageEvent);
  }
}

describe("AppSyncEventsTransport", () => {
  beforeEach(() => {
    FakeAppSyncWebSocket.instances = [];
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("performs AppSync Events handshake, subscribes to lang + control, and switches language", () => {
    const onSubscribed = vi.fn();
    const onSubtitleSegment = vi.fn<(seg: SubtitleSegmentPayload) => void>();
    const onRoomStateChanged = vi.fn();
    const transport = new AppSyncEventsTransport({
      roomId: "rm-1",
      realtimeUrl: "wss://abc.appsync-realtime-api.ap-southeast-1.amazonaws.com/event/realtime",
      apiKey: "da2-key",
      channelPrefix: "/rooms/rm-1/sec123",
      lang: "vi-VN",
      webSocketFactory: (url, protocols) =>
        new FakeAppSyncWebSocket(url, protocols) as unknown as WebSocket,
      callbacks: {
        onSubscribed,
        onSubtitleSegment,
        onRoomStateChanged,
      },
    });

    transport.connect();
    const ws = FakeAppSyncWebSocket.instances[0];
    expect(ws.protocols[0]).toBe("aws-appsync-event-ws");
    expect(ws.protocols[1]).toMatch(/^header-/);
    const decodedHeader = JSON.parse(
      atob(ws.protocols[1].slice("header-".length).replace(/-/g, "+").replace(/_/g, "/"))
    ) as Record<string, string>;
    expect(decodedHeader.host).toBe("abc.appsync-api.ap-southeast-1.amazonaws.com");
    expect(decodedHeader["x-api-key"]).toBe("da2-key");

    ws.emitOpen();
    expect(ws.sent[0]).toEqual({ type: "connection_init" });

    ws.emitFrame({ type: "connection_ack", connectionTimeoutMs: 30_000 });
    expect(ws.sent[1]).toMatchObject({
      type: "subscribe",
      channel: "/rooms/rm-1/sec123/lang/vi-VN",
    });
    expect(ws.sent[2]).toMatchObject({
      type: "subscribe",
      channel: "/rooms/rm-1/sec123/control",
    });

    const langSubId = String(ws.sent[1].id);
    const ctrlSubId = String(ws.sent[2].id);
    ws.emitFrame({ type: "subscribe_success", id: langSubId });
    expect(onSubscribed).not.toHaveBeenCalled();
    ws.emitFrame({ type: "subscribe_success", id: ctrlSubId });
    expect(onSubscribed).toHaveBeenCalledWith("vi-VN", {
      isReconnect: false,
      afterSeq: 0,
      serverCatchUp: false,
    });
    expect(transport.connectionState).toBe("CONNECTED");

    ws.emitFrame({
      type: "data",
      event: JSON.stringify({
        eventType: "SUBTITLE_SEGMENT",
        payload: {
          event: "SUBTITLE_SEGMENT",
          roomId: "rm-1",
          segmentId: "seg-1",
          seqStart: 12,
          seqEnd: 14,
          isFinal: true,
          sourceLang: "en-US",
          sourceText: "Hello",
          targetLang: "vi-VN",
          translatedText: "Xin chào",
          ts: 1000,
        },
      }),
    });
    expect(onSubtitleSegment).toHaveBeenCalledTimes(1);
    expect(transport.lastReceivedSeq).toBe(12);

    ws.emitFrame({
      type: "data",
      event: JSON.stringify({
        eventType: "ROOM_STATE_CHANGED",
        payload: { event: "ROOM_STATE_CHANGED", status: "PAUSED", reason: "SPEAKER_OFFLINE" },
      }),
    });
    expect(onRoomStateChanged).toHaveBeenCalledWith("PAUSED", "SPEAKER_OFFLINE");

    transport.switchLanguage("ja-JP");
    expect(ws.sent[3]).toEqual({ type: "unsubscribe", id: langSubId });
    expect(ws.sent[4]).toMatchObject({
      type: "subscribe",
      channel: "/rooms/rm-1/sec123/lang/ja-JP",
    });
  });

  it("closes without retrying on ROOM_ENDED and resets watchdog on keep-alive", () => {
    const onRoomEnded = vi.fn();
    const transport = new AppSyncEventsTransport({
      roomId: "rm-2",
      realtimeUrl: "wss://abc.appsync-realtime-api.ap-southeast-1.amazonaws.com/event/realtime",
      apiKey: "da2-key",
      channelPrefix: "/rooms/rm-2/sec456",
      lang: "en-US",
      watchdogTimeoutMs: 5_000,
      webSocketFactory: (url, protocols) =>
        new FakeAppSyncWebSocket(url, protocols) as unknown as WebSocket,
      callbacks: { onRoomEnded },
    });

    transport.connect();
    const ws = FakeAppSyncWebSocket.instances[0];
    ws.emitOpen();
    ws.emitFrame({ type: "connection_ack", connectionTimeoutMs: 5_000 });
    vi.advanceTimersByTime(4_000);
    ws.emitFrame({ type: "ka" });
    vi.advanceTimersByTime(4_000);
    expect(ws.closedWith).toBeNull();

    ws.emitFrame({
      type: "data",
      event: JSON.stringify({
        eventType: "ROOM_ENDED",
        payload: { event: "ROOM_ENDED", roomId: "rm-2" },
      }),
    });
    expect(onRoomEnded).toHaveBeenCalledTimes(1);
    expect(transport.connectionState).toBe("DISCONNECTED");
    vi.advanceTimersByTime(15_000);
    expect(FakeAppSyncWebSocket.instances).toHaveLength(1);
  });

  it("triggers onInitialFailure on connection_error before connection_ack", () => {
    const onInitialFailure = vi.fn();
    const transport = new AppSyncEventsTransport({
      roomId: "rm-3",
      realtimeUrl: "wss://abc.appsync-realtime-api.ap-southeast-1.amazonaws.com/event/realtime",
      apiKey: "bad-key",
      channelPrefix: "/rooms/rm-3/sec",
      lang: "vi-VN",
      onInitialFailure,
      webSocketFactory: (url, protocols) =>
        new FakeAppSyncWebSocket(url, protocols) as unknown as WebSocket,
    });

    transport.connect();
    const ws = FakeAppSyncWebSocket.instances[0];
    ws.emitOpen();
    ws.emitFrame({ type: "connection_error", errors: [{ message: "Unauthorized" }] });
    expect(onInitialFailure).toHaveBeenCalledTimes(1);
  });

  it("falls back cleanly on invalid realtimeUrl without throwing in constructor", () => {
    const onInitialFailure = vi.fn();
    const states: string[] = [];
    const transport = new AppSyncEventsTransport({
      roomId: "rm-bad-url",
      realtimeUrl: "not-a-valid-url",
      apiKey: "da2-key",
      channelPrefix: "/rooms/rm-bad-url/sec",
      lang: "vi-VN",
      onInitialFailure,
      callbacks: { onStateChange: (s) => states.push(s) },
    });

    transport.connect();
    expect(onInitialFailure).toHaveBeenCalledTimes(1);
    expect(states).not.toContain("DISCONNECTED");
  });

  it("triggers handshake watchdog timeout before connection_ack and falls back", () => {
    const onInitialFailure = vi.fn();
    const transport = new AppSyncEventsTransport({
      roomId: "rm-hs-timeout",
      realtimeUrl: "wss://abc.appsync-realtime-api.ap-southeast-1.amazonaws.com/event/realtime",
      apiKey: "da2-key",
      channelPrefix: "/rooms/rm-hs-timeout/sec",
      lang: "vi-VN",
      watchdogTimeoutMs: 2_000,
      onInitialFailure,
      webSocketFactory: (url, protocols) =>
        new FakeAppSyncWebSocket(url, protocols) as unknown as WebSocket,
    });

    transport.connect();
    const ws = FakeAppSyncWebSocket.instances[0];
    ws.emitOpen();
    vi.advanceTimersByTime(2_000);
    expect(ws.closedWith).toEqual({ code: 4000, reason: "AppSync keep-alive timeout" });
    expect(onInitialFailure).toHaveBeenCalledTimes(1);
  });

  it("closes idle socket with 4000 on watchdog expiry and reconnects with afterSeq", () => {
    const onSubscribed = vi.fn();
    const transport = new AppSyncEventsTransport({
      roomId: "rm-reconn",
      realtimeUrl: "wss://abc.appsync-realtime-api.ap-southeast-1.amazonaws.com/event/realtime",
      apiKey: "da2-key",
      channelPrefix: "/rooms/rm-reconn/sec",
      lang: "vi-VN",
      watchdogTimeoutMs: 3_000,
      reconnectBaseDelayMs: 500,
      random: () => 1,
      webSocketFactory: (url, protocols) =>
        new FakeAppSyncWebSocket(url, protocols) as unknown as WebSocket,
      callbacks: { onSubscribed },
    });

    transport.connect();
    const ws0 = FakeAppSyncWebSocket.instances[0];
    ws0.emitOpen();
    ws0.emitFrame({ type: "connection_ack", connectionTimeoutMs: 3_000 });
    const langId0 = String(ws0.sent[1].id);
    const ctrlId0 = String(ws0.sent[2].id);
    ws0.emitFrame({ type: "subscribe_success", id: langId0 });
    ws0.emitFrame({ type: "subscribe_success", id: ctrlId0 });
    ws0.emitFrame({
      type: "data",
      event: JSON.stringify({
        eventType: "SUBTITLE_SEGMENT",
        payload: {
          event: "SUBTITLE_SEGMENT",
          seqStart: 7,
          seqEnd: 8,
          isFinal: true,
          sourceText: "Hi",
          translatedText: "Chào",
          targetLang: "vi-VN",
        },
      }),
    });

    // Idle timeout fires 4000 and schedules reconnect.
    vi.advanceTimersByTime(3_000);
    expect(ws0.closedWith).toEqual({ code: 4000, reason: "AppSync keep-alive timeout" });

    vi.advanceTimersByTime(500);
    expect(FakeAppSyncWebSocket.instances).toHaveLength(2);
    const ws1 = FakeAppSyncWebSocket.instances[1];
    ws1.emitOpen();

    // switchLanguage before connection_ack on ws1 must NOT send unsubscribe/subscribe early.
    transport.switchLanguage("en-US");
    expect(ws1.sent).toHaveLength(1); // Only connection_init

    ws1.emitFrame({ type: "connection_ack" });
    expect(ws1.sent[1]).toMatchObject({
      type: "subscribe",
      channel: "/rooms/rm-reconn/sec/lang/en-US",
    });
    const langId1 = String(ws1.sent[1].id);
    const ctrlId1 = String(ws1.sent[2].id);
    ws1.emitFrame({ type: "subscribe_success", id: langId1 });
    ws1.emitFrame({ type: "subscribe_success", id: ctrlId1 });

    expect(onSubscribed).toHaveBeenLastCalledWith("en-US", {
      isReconnect: true,
      afterSeq: 7,
      serverCatchUp: false,
    });
  });

  it("dispatches QUOTA_EXHAUSTED, SPEAKER_STATUS, BACKFILL_COMPLETED, and GRACEFUL_DEGRADATION", () => {
    const onQuotaExhausted = vi.fn();
    const onSpeakerStatus = vi.fn();
    const onBackfillCompleted = vi.fn();
    const onGracefulDegradation = vi.fn();
    const transport = new AppSyncEventsTransport({
      roomId: "rm-events",
      realtimeUrl: "wss://abc.appsync-realtime-api.ap-southeast-1.amazonaws.com/event/realtime",
      apiKey: "da2-key",
      channelPrefix: "/rooms/rm-events/sec",
      lang: "vi-VN",
      webSocketFactory: (url, protocols) =>
        new FakeAppSyncWebSocket(url, protocols) as unknown as WebSocket,
      callbacks: {
        onQuotaExhausted,
        onSpeakerStatus,
        onBackfillCompleted,
        onGracefulDegradation,
      },
    });

    transport.connect();
    const ws = FakeAppSyncWebSocket.instances[0];
    ws.emitOpen();
    ws.emitFrame({ type: "connection_ack" });
    ws.emitFrame({
      type: "data",
      event: JSON.stringify({
        eventType: "SPEAKER_STATUS",
        payload: { event: "SPEAKER_STATUS", status: "RECONNECTING" },
      }),
    });
    ws.emitFrame({
      type: "data",
      event: JSON.stringify({
        eventType: "BACKFILL_COMPLETED",
        payload: { event: "BACKFILL_COMPLETED", backfillVersion: 3 },
      }),
    });
    ws.emitFrame({
      type: "data",
      event: JSON.stringify({
        eventType: "GRACEFUL_DEGRADATION",
        payload: { event: "GRACEFUL_DEGRADATION", reason: "TTS_FALLBACK" },
      }),
    });
    ws.emitFrame({
      type: "data",
      event: JSON.stringify({
        eventType: "QUOTA_EXHAUSTED",
        payload: { event: "QUOTA_EXHAUSTED", reason: "WALLET_EMPTY" },
      }),
    });

    expect(onSpeakerStatus).toHaveBeenCalledWith("RECONNECTING");
    expect(onBackfillCompleted).toHaveBeenCalledWith(3);
    expect(onGracefulDegradation).toHaveBeenCalledTimes(1);
    expect(onQuotaExhausted).toHaveBeenCalledTimes(1);
    expect(transport.connectionState).toBe("DISCONNECTED");
  });

  it("falls back without DISCONNECTED flicker on subscribe_error and post-reconnect connection_error", () => {
    const onInitialFailure = vi.fn();
    const states: string[] = [];
    const t1 = new AppSyncEventsTransport({
      roomId: "rm-sub-err",
      realtimeUrl: "wss://abc.appsync-realtime-api.ap-southeast-1.amazonaws.com/event/realtime",
      apiKey: "da2-key",
      channelPrefix: "/rooms/rm-sub-err/sec",
      lang: "vi-VN",
      onInitialFailure,
      callbacks: { onStateChange: (s) => states.push(s) },
      webSocketFactory: (url, protocols) =>
        new FakeAppSyncWebSocket(url, protocols) as unknown as WebSocket,
    });

    t1.connect();
    const wsSub = FakeAppSyncWebSocket.instances[0];
    wsSub.emitOpen();
    wsSub.emitFrame({ type: "connection_ack" });
    wsSub.emitFrame({ type: "subscribe_error", id: "sub-1" });
    expect(onInitialFailure).toHaveBeenCalledTimes(1);
    expect(states).not.toContain("DISCONNECTED");

    // Post-reconnect connection_error with no fallback transitions to ERROR without infinite retry.
    const onError = vi.fn();
    const t2 = new AppSyncEventsTransport({
      roomId: "rm-reconn-err",
      realtimeUrl: "wss://abc.appsync-realtime-api.ap-southeast-1.amazonaws.com/event/realtime",
      apiKey: "da2-key",
      channelPrefix: "/rooms/rm-reconn-err/sec",
      lang: "vi-VN",
      webSocketFactory: (url, protocols) =>
        new FakeAppSyncWebSocket(url, protocols) as unknown as WebSocket,
      callbacks: { onError },
    });
    t2.connect();
    const wsErr = FakeAppSyncWebSocket.instances[1];
    wsErr.emitOpen();
    wsErr.emitFrame({ type: "connection_ack" });
    wsErr.emitFrame({ type: "connection_error" });
    expect(t2.connectionState).toBe("ERROR");
    expect(onError).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(15_000);
    expect(FakeAppSyncWebSocket.instances).toHaveLength(2);
  });

  it("honors AppSync 300s connectionTimeoutMs without 45s false-positive disconnects and drops stale switchLanguage frames", () => {
    const onSubtitleSegment = vi.fn();
    const transport = new AppSyncEventsTransport({
      roomId: "rm-idle",
      realtimeUrl: "wss://abc.appsync-realtime-api.ap-southeast-1.amazonaws.com/event/realtime",
      apiKey: "da2-key",
      channelPrefix: "/rooms/rm-idle/sec",
      lang: "vi-VN",
      webSocketFactory: (url, protocols) =>
        new FakeAppSyncWebSocket(url, protocols) as unknown as WebSocket,
      callbacks: { onSubtitleSegment },
    });

    transport.connect();
    const ws = FakeAppSyncWebSocket.instances[0];
    ws.emitOpen();
    ws.emitFrame({ type: "connection_ack", connectionTimeoutMs: 300_000 });
    const oldLangSubId = String(ws.sent[1].id);
    const controlSubId = String(ws.sent[2].id);
    ws.emitFrame({ type: "subscribe_success", id: oldLangSubId });
    ws.emitFrame({ type: "subscribe_success", id: controlSubId });

    // Idle for 60s before first `ka` must NOT close the socket.
    vi.advanceTimersByTime(60_000);
    expect(ws.closedWith).toBeNull();
    ws.emitFrame({ type: "ka" });
    vi.advanceTimersByTime(60_000);
    expect(ws.closedWith).toBeNull();

    // Switch language and emit an in-flight frame from the previous subscription ID.
    transport.switchLanguage("ja-JP");
    const newLangSubId = String(ws.sent[4].id);
    ws.emitFrame({
      type: "data",
      id: oldLangSubId,
      event: JSON.stringify({
        eventType: "SUBTITLE_SEGMENT",
        payload: {
          event: "SUBTITLE_SEGMENT",
          seqStart: 99,
          seqEnd: 99,
          isFinal: true,
          sourceText: "Stale",
          translatedText: "Cũ",
          targetLang: "vi-VN",
        },
      }),
    });
    expect(onSubtitleSegment).not.toHaveBeenCalled();
    expect(transport.lastReceivedSeq).toBe(0);

    // Frame on the new subscription ID is accepted.
    ws.emitFrame({
      type: "data",
      id: newLangSubId,
      event: JSON.stringify({
        eventType: "SUBTITLE_SEGMENT",
        payload: {
          event: "SUBTITLE_SEGMENT",
          seqStart: 12,
          seqEnd: 12,
          isFinal: true,
          sourceText: "Fresh",
          translatedText: "Mới",
          targetLang: "ja-JP",
        },
      }),
    });
    expect(onSubtitleSegment).toHaveBeenCalledTimes(1);
    expect(transport.lastReceivedSeq).toBe(12);
  });
});
