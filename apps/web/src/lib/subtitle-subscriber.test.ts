import { afterEach, describe, expect, it, vi } from "vitest";
import { resetLocaleStoreForTests, setCurrentLocale } from "./i18n/locale-store";
import { SubtitleSubscriber } from "./subtitle-subscriber";

class FakeWebSocket {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSED = 3;

  readonly url: string;
  readyState = FakeWebSocket.CONNECTING;
  sent: string[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: (() => void) | null = null;
  onclose: ((event: CloseEvent) => void) | null = null;

  constructor(url: string) {
    this.url = url;
  }

  send(data: string): void {
    this.sent.push(data);
  }

  close(code = 1000, reason = ""): void {
    this.readyState = FakeWebSocket.CLOSED;
    this.onclose?.({ code, reason } as CloseEvent);
  }

  emitOpen(): void {
    this.readyState = FakeWebSocket.OPEN;
    this.onopen?.();
  }

  emitJson(payload: Record<string, unknown>): void {
    this.onmessage?.({ data: JSON.stringify(payload) } as MessageEvent);
  }
}

describe("SubtitleSubscriber", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("subscribes to room subtitles, receives SUBTITLE_SEGMENT, and switches language without reconnecting", () => {
    const sockets: FakeWebSocket[] = [];
    const onSubscribed = vi.fn();
    const onSubtitleSegment = vi.fn();

    const subscriber = new SubtitleSubscriber({
      roomId: "rm_sub_1",
      token: "eph_tok_1",
      lang: "en-US",
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: { onSubscribed, onSubtitleSegment },
    });

    subscriber.connect();
    expect(sockets).toHaveLength(1);
    expect(sockets[0].url).toContain("/ws/v1/rooms/rm_sub_1/subscribe?token=eph_tok_1&lang=en-US");
    sockets[0].emitOpen();
    sockets[0].emitJson({ event: "SUBSCRIBED", roomId: "rm_sub_1", lang: "en-US" });
    expect(onSubscribed).toHaveBeenCalledWith("en-US", {
      isReconnect: false,
      afterSeq: 0,
      serverCatchUp: false,
    });

    sockets[0].emitJson({
      event: "SUBTITLE_SEGMENT",
      roomId: "rm_sub_1",
      segmentId: "seg-1",
      seqStart: 1,
      seqEnd: 2,
      isFinal: true,
      sourceLang: "vi-VN",
      sourceText: "Xin chào",
      targetLang: "en-US",
      translatedText: "Hello",
      ttsAudioUrl: null,
      startTimeMs: 140000,
      endTimeMs: 143500,
      ts: 1700000000000,
    });
    expect(onSubtitleSegment).toHaveBeenCalledWith(
      expect.objectContaining({
        segmentId: "seg-1",
        targetLang: "en-US",
        translatedText: "Hello",
        startTimeMs: 140000,
        endTimeMs: 143500,
      })
    );

    subscriber.switchLanguage("ja-JP");
    expect(sockets).toHaveLength(1);
    expect(sockets[0].sent).toEqual([JSON.stringify({ type: "SWITCH_LANG", lang: "ja-JP" })]);

    subscriber.disconnect();
  });

  it("syncs pending switchLanguage on SUBSCRIBED, reconnects on 1006, and distinguishes 4409 reasons", () => {
    vi.useFakeTimers();
    const sockets: FakeWebSocket[] = [];
    const states: string[] = [];
    const onError = vi.fn();
    const onRoomEnded = vi.fn();

    const subscriber = new SubtitleSubscriber({
      roomId: "rm_sub_2",
      token: "eph_tok_2",
      lang: "en-US",
      wsBaseUrl: "ws://localhost:8000",
      reconnectBaseDelayMs: 100,
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: {
        onStateChange: (s) => states.push(s),
        onRoomEnded,
        onError,
      },
    });

    subscriber.connect();
    // Language switched while CONNECTING before socket opens
    subscriber.switchLanguage("ja-JP");
    sockets[0].emitOpen();
    sockets[0].emitJson({ event: "SUBSCRIBED", roomId: "rm_sub_2", lang: "en-US" });
    expect(sockets[0].sent).toEqual([JSON.stringify({ type: "SWITCH_LANG", lang: "ja-JP" })]);

    // Transient 1006 -> reconnects
    sockets[0].close(1006, "Drop");
    expect(subscriber.connectionState).toBe("RECONNECTING");
    vi.advanceTimersByTime(100);
    expect(sockets).toHaveLength(2);

    // Non-retryable 4409 (room ENDED) -> DISCONNECTED + onRoomEnded without reconnect
    sockets[1].emitOpen();
    sockets[1].close(4409, "Room has already ended");
    expect(subscriber.connectionState).toBe("DISCONNECTED");
    expect(onRoomEnded).toHaveBeenCalledWith("Phòng dịch đã kết thúc.");
    vi.advanceTimersByTime(500);
    expect(sockets).toHaveLength(2);
    expect(states).toContain("DISCONNECTED");

    vi.useRealTimers();
  });

  it("handles GRACEFUL_DEGRADATION and QUOTA_EXHAUSTED events without reconnecting on 4402", () => {
    vi.useFakeTimers();
    const sockets: FakeWebSocket[] = [];
    const onGracefulDegradation = vi.fn();
    const onQuotaExhausted = vi.fn();

    const subscriber = new SubtitleSubscriber({
      roomId: "rm_sub_qex",
      token: "eph_tok_2",
      lang: "en-US",
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: { onGracefulDegradation, onQuotaExhausted },
    });

    subscriber.connect();
    sockets[0].emitOpen();
    sockets[0].emitJson({
      event: "GRACEFUL_DEGRADATION",
      reason: "LOW_BALANCE",
      message: "Text-only mode",
    });
    expect(onGracefulDegradation).toHaveBeenCalledWith(
      "Số dư Credit dưới 1 phút. Hệ thống tự động tạm tắt giọng nói TTS và giữ phụ đề văn bản."
    );

    sockets[0].emitJson({
      event: "QUOTA_EXHAUSTED",
      reason: "DURATION_LIMIT",
      message: "Room closed",
    });
    expect(onQuotaExhausted).toHaveBeenCalledWith(
      "Phiên dịch gói FREE đã đạt giới hạn 15 phút và được đóng an toàn."
    );
    expect(subscriber.connectionState).toBe("DISCONNECTED");

    sockets[0].close(4402, "Quota exhausted");
    vi.advanceTimersByTime(1000);
    expect(sockets).toHaveLength(1);
    vi.useRealTimers();
  });

  it("translates ERROR events by code and falls back without leaking raw server message", () => {
    const sockets: FakeWebSocket[] = [];
    const onError = vi.fn();

    const subscriber = new SubtitleSubscriber({
      roomId: "rm_sub_err",
      token: "eph_tok_err",
      lang: "en-US",
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: { onError },
    });

    subscriber.connect();
    sockets[0].emitOpen();
    sockets[0].emitJson({
      event: "ERROR",
      code: "UNSUPPORTED_LANGUAGE",
      message: "Unsupported target language: fr-FR",
    });
    expect(onError).toHaveBeenCalledWith("Ngôn ngữ được chọn chưa được hỗ trợ.");

    sockets[0].emitJson({
      event: "ERROR",
      code: "UNKNOWN_SUB_ERROR",
      message: "Internal debug error",
    });
    expect(onError).toHaveBeenLastCalledWith("Lỗi kết nối phụ đề trực tiếp.");

    setCurrentLocale("en");
    sockets[0].emitJson({
      event: "ERROR",
      code: "UNKNOWN_SUB_ERROR",
      message: "Internal debug error",
    });
    expect(onError).toHaveBeenLastCalledWith("Live subtitle connection error.");
    resetLocaleStoreForTests();
  });

  it("sends 20s PING, closes silent socket on 45s watchdog, and tracks Final-only seqStart for afterSeq", () => {
    vi.useFakeTimers();
    const sockets: FakeWebSocket[] = [];
    const onSubscribed = vi.fn();

    const subscriber = new SubtitleSubscriber({
      roomId: "rm_wd",
      token: "eph_wd",
      lang: "en-US",
      wsBaseUrl: "ws://localhost:8000",
      reconnectBaseDelayMs: 100,
      random: () => 1,
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: { onSubscribed },
    });

    subscriber.connect();
    sockets[0].emitOpen();
    sockets[0].emitJson({ event: "SUBSCRIBED", roomId: "rm_wd", lang: "en-US" });
    expect(onSubscribed).toHaveBeenLastCalledWith("en-US", {
      isReconnect: false,
      afterSeq: 0,
      serverCatchUp: false,
    });

    // Partial segment (seqStart=20, seqEnd=25) must NOT advance the afterSeq cursor
    sockets[0].emitJson({
      event: "SUBTITLE_SEGMENT",
      roomId: "rm_wd",
      segmentId: "seg-partial",
      seqStart: 20,
      seqEnd: 25,
      isFinal: false,
      sourceLang: "vi-VN",
      sourceText: "Đang nói",
      targetLang: "en-US",
      translatedText: "Speaking",
    });
    expect(subscriber.lastReceivedSeq).toBe(0);

    // Final segment (seqStart=10, seqEnd=15) sets afterSeq to seqStart (10)
    sockets[0].emitJson({
      event: "SUBTITLE_SEGMENT",
      roomId: "rm_wd",
      segmentId: "seg-1",
      seqStart: 10,
      seqEnd: 15,
      isFinal: true,
      sourceLang: "vi-VN",
      sourceText: "Xin chào",
      targetLang: "en-US",
      translatedText: "Hello",
    });
    expect(subscriber.lastReceivedSeq).toBe(10);

    // At 20s, PING is sent; PONG resets the 45s watchdog
    vi.advanceTimersByTime(20_000);
    expect(sockets[0].sent).toContain(JSON.stringify({ type: "PING" }));
    sockets[0].emitJson({ event: "PONG", ts: Date.now() });

    // 44s after PONG: still open; 1s later (45s silence): watchdog closes with 4000 -> reconnects
    vi.advanceTimersByTime(44_000);
    expect(sockets).toHaveLength(1);
    vi.advanceTimersByTime(1_000);
    expect(subscriber.connectionState).toBe("RECONNECTING");

    vi.advanceTimersByTime(100);
    expect(sockets).toHaveLength(2);
    expect(sockets[1].url).toContain("afterSeq=10");
    sockets[1].emitOpen();
    sockets[1].emitJson({ event: "SUBSCRIBED", roomId: "rm_wd", lang: "en-US" });
    expect(onSubscribed).toHaveBeenLastCalledWith("en-US", {
      isReconnect: true,
      afterSeq: 10,
      serverCatchUp: false,
    });

    subscriber.disconnect();
    vi.useRealTimers();
  });

  it("transitions to OFFLINE after maxReconnectAttempts, keeps retrying forever with jitter cap, and handles online/visibilitychange", () => {
    vi.useFakeTimers();
    const sockets: FakeWebSocket[] = [];

    const subscriber = new SubtitleSubscriber({
      roomId: "rm_off",
      token: "eph_off",
      lang: "en-US",
      wsBaseUrl: "ws://localhost:8000",
      maxReconnectAttempts: 5,
      reconnectBaseDelayMs: 100,
      reconnectMaxDelayMs: 1_000,
      random: () => 1,
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
    });

    subscriber.connect();
    for (let i = 0; i < 5; i += 1) {
      sockets[i].close(1006, "Drop");
      expect(subscriber.connectionState).toBe("RECONNECTING");
      vi.advanceTimersByTime(Math.min(1_000, 100 * Math.pow(2, i)));
    }
    expect(sockets).toHaveLength(6);

    // 6th close moves to OFFLINE and keeps retrying capped at reconnectMaxDelayMs
    sockets[5].close(1006, "Drop");
    expect(subscriber.connectionState).toBe("OFFLINE");
    vi.advanceTimersByTime(999);
    expect(sockets).toHaveLength(6);
    vi.advanceTimersByTime(1);
    expect(sockets).toHaveLength(7);

    // online & visibilitychange skip the remaining wait
    sockets[6].close(1006, "Drop");
    window.dispatchEvent(new Event("online"));
    expect(sockets).toHaveLength(8);

    sockets[7].close(1006, "Drop");
    document.dispatchEvent(new Event("visibilitychange"));
    expect(sockets).toHaveLength(9);

    subscriber.disconnect();
    vi.useRealTimers();
  });

  it("refreshes listener token once on 4401 even after onopen, stops if 4401 repeats, and resets on SUBSCRIBED", async () => {
    vi.useFakeTimers();
    const sockets: FakeWebSocket[] = [];
    const onError = vi.fn();
    const getToken = vi
      .fn<(options?: { forceRefresh?: boolean }) => Promise<string | null>>()
      .mockResolvedValueOnce("eph-1")
      .mockResolvedValueOnce("eph-2")
      .mockResolvedValueOnce("eph-3")
      .mockResolvedValueOnce("eph-4");

    const subscriber = new SubtitleSubscriber({
      roomId: "rm_4401",
      getToken,
      lang: "en-US",
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: { onError },
    });

    subscriber.connect();
    await vi.advanceTimersByTimeAsync(0);
    expect(sockets).toHaveLength(1);

    // Real backend calls accept() before close(4401), so onopen fires before onclose(4401)
    sockets[0].emitOpen();
    sockets[0].close(4401, "Expired");
    await vi.advanceTimersByTimeAsync(0);
    expect(getToken).toHaveBeenLastCalledWith({ forceRefresh: true });
    expect(sockets).toHaveLength(2);
    expect(sockets[1].url).toContain("token=eph-2");

    // Second consecutive 4401 (with onopen!) stops cleanly in ERROR instead of looping
    sockets[1].emitOpen();
    sockets[1].close(4401, "Expired");
    expect(subscriber.connectionState).toBe("ERROR");
    expect(onError).toHaveBeenCalledWith("Phiên nghe đã hết hạn. Vui lòng tham gia lại phòng.");
    expect(getToken).toHaveBeenCalledTimes(2);

    // Reconnecting and receiving SUBSCRIBED resets the 4401 guard
    subscriber.connect();
    await vi.advanceTimersByTimeAsync(0);
    sockets[2].emitOpen();
    sockets[2].emitJson({ event: "SUBSCRIBED", roomId: "rm_4401", lang: "en-US" });
    sockets[2].close(4401, "Expired later");
    await vi.advanceTimersByTimeAsync(0);
    expect(sockets).toHaveLength(4);

    subscriber.disconnect();
    vi.useRealTimers();
  });

  it("localizes 4403, 4404, and 4409 too-many-connections errors in vi and en", () => {
    const sockets: FakeWebSocket[] = [];
    const onError = vi.fn();
    const subscriber = new SubtitleSubscriber({
      roomId: "rm_codes",
      token: "tok",
      lang: "en-US",
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: { onError },
    });

    subscriber.connect();
    sockets[0].emitOpen();
    sockets[0].close(4403, "Listener session expired");
    expect(onError).toHaveBeenLastCalledWith("Phiên nghe đã hết hạn hoặc không hợp lệ.");

    setCurrentLocale("en");
    subscriber.connect();
    sockets[1].emitOpen();
    sockets[1].close(4404, "Not found");
    expect(onError).toHaveBeenLastCalledWith("Translation room not found.");

    subscriber.connect();
    sockets[2].emitOpen();
    sockets[2].close(4409, "Too many connections for listener");
    expect(onError).toHaveBeenLastCalledWith(
      "Too many open listener tabs. Please close another tab and try again."
    );
    resetLocaleStoreForTests();
  });

  it("updates target language during RECONNECTING so the next reconnect uses the new lang", async () => {
    vi.useFakeTimers();
    const sockets: FakeWebSocket[] = [];
    const subscriber = new SubtitleSubscriber({
      roomId: "rm_switch_reconn",
      token: "tok",
      lang: "en-US",
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
    });

    subscriber.connect();
    await vi.advanceTimersByTimeAsync(0);
    sockets[0].emitOpen();
    sockets[0].close(1006, "Drop");
    expect(subscriber.connectionState).toBe("RECONNECTING");

    subscriber.switchLanguage("ja-JP");
    await vi.advanceTimersByTimeAsync(2_000);
    expect(sockets).toHaveLength(2);
    expect(sockets[1].url).toContain("lang=ja-JP");

    subscriber.disconnect();
    vi.useRealTimers();
  });

  it("enters ERROR on 4401 when static token is used or getToken returns null", async () => {
    vi.useFakeTimers();
    const sockets: FakeWebSocket[] = [];
    const onError = vi.fn();

    const staticSubscriber = new SubtitleSubscriber({
      roomId: "rm_4401_static",
      token: "static-tok",
      lang: "en-US",
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: { onError },
    });
    staticSubscriber.connect();
    sockets[0].emitOpen();
    sockets[0].close(4401, "Expired");
    expect(staticSubscriber.connectionState).toBe("ERROR");
    expect(onError).toHaveBeenLastCalledWith("Phiên nghe đã hết hạn. Vui lòng tham gia lại phòng.");

    const getToken = vi
      .fn<(options?: { forceRefresh?: boolean }) => Promise<string | null>>()
      .mockResolvedValueOnce("eph-1")
      .mockResolvedValueOnce(null);
    const nullRefreshSubscriber = new SubtitleSubscriber({
      roomId: "rm_4401_null",
      getToken,
      lang: "en-US",
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: { onError },
    });
    nullRefreshSubscriber.connect();
    await vi.advanceTimersByTimeAsync(0);
    sockets[1].emitOpen();
    sockets[1].close(4401, "Expired");
    await vi.advanceTimersByTimeAsync(0);

    expect(nullRefreshSubscriber.connectionState).toBe("ERROR");
    expect(onError).toHaveBeenLastCalledWith("Phiên nghe đã hết hạn. Vui lòng tham gia lại phòng.");
    vi.useRealTimers();
  });

  it("reconnect delay uses full jitter capped at reconnectMaxDelayMs", () => {
    vi.useFakeTimers();
    const sockets: FakeWebSocket[] = [];
    const subscriber = new SubtitleSubscriber({
      roomId: "rm_jitter",
      token: "tok",
      lang: "en-US",
      wsBaseUrl: "ws://localhost:8000",
      reconnectBaseDelayMs: 300,
      reconnectMaxDelayMs: 1_000,
      random: () => 0.5,
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
    });

    subscriber.connect();
    for (const expectedDelay of [150, 300, 500, 500]) {
      const before = sockets.length;
      sockets[sockets.length - 1].close(1006, "Drop");
      vi.advanceTimersByTime(expectedDelay - 1);
      expect(sockets).toHaveLength(before);
      vi.advanceTimersByTime(1);
      expect(sockets).toHaveLength(before + 1);
    }
    subscriber.disconnect();
  });

  it("close 1013 reconnects immediately on first attempt and resets attempts only on SUBSCRIBED", () => {
    vi.useFakeTimers();
    const sockets: FakeWebSocket[] = [];
    const subscriber = new SubtitleSubscriber({
      roomId: "rm_1013",
      token: "tok",
      lang: "en-US",
      wsBaseUrl: "ws://localhost:8000",
      reconnectBaseDelayMs: 300,
      reconnectMaxDelayMs: 1_000,
      random: () => 1,
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
    });

    subscriber.connect();
    sockets[0].emitOpen();
    sockets[0].emitJson({ event: "SUBSCRIBED", roomId: "rm_1013", lang: "en-US", lastSeq: 0 });
    sockets[0].close(1013, "Subscriber too slow");
    vi.advanceTimersByTime(0);
    expect(sockets).toHaveLength(2);

    // Repeated 1013 after onopen (before SUBSCRIBED) must back off (attempt #2 -> 600ms)
    sockets[1].emitOpen();
    sockets[1].close(1013, "Subscriber too slow");
    vi.advanceTimersByTime(599);
    expect(sockets).toHaveLength(2);
    vi.advanceTimersByTime(1);
    expect(sockets).toHaveLength(3);

    // Receiving SUBSCRIBED resets attempts so a later 1013 retries immediately again
    sockets[2].emitOpen();
    sockets[2].emitJson({ event: "SUBSCRIBED", roomId: "rm_1013", lang: "en-US", lastSeq: 0 });
    sockets[2].close(1013, "Subscriber too slow");
    vi.advanceTimersByTime(0);
    expect(sockets).toHaveLength(4);
    subscriber.disconnect();
  });

  it("reports serverCatchUp, keeps SWITCH_LANG isReconnect false, and handles CATCHUP_TRUNCATED", () => {
    vi.useFakeTimers();
    const sockets: FakeWebSocket[] = [];
    const onSubscribed = vi.fn();
    const onCatchUpTruncated = vi.fn();
    const subscriber = new SubtitleSubscriber({
      roomId: "rm_catchup",
      token: "tok",
      lang: "en-US",
      wsBaseUrl: "ws://localhost:8000",
      random: () => 1,
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: { onSubscribed, onCatchUpTruncated },
    });

    subscriber.connect();
    sockets[0].emitOpen();
    sockets[0].emitJson({ event: "SUBSCRIBED", roomId: "rm_catchup", lang: "en-US" });
    expect(onSubscribed).toHaveBeenLastCalledWith("en-US", {
      isReconnect: false,
      afterSeq: 0,
      serverCatchUp: false,
    });

    // SWITCH_LANG SUBSCRIBED must NOT be treated as a reconnect
    subscriber.switchLanguage("ja-JP");
    sockets[0].emitJson({ event: "SUBSCRIBED", roomId: "rm_catchup", lang: "ja-JP" });
    expect(onSubscribed).toHaveBeenLastCalledWith("ja-JP", {
      isReconnect: false,
      afterSeq: 0,
      serverCatchUp: false,
    });

    // Reconnect with catchUpCount + CATCHUP_TRUNCATED
    sockets[0].close(1006, "Drop");
    vi.advanceTimersByTime(500);
    sockets[1].emitOpen();
    sockets[1].emitJson({ event: "CATCHUP_TRUNCATED", nextAfterSeq: 500 });
    sockets[1].emitJson({
      event: "SUBSCRIBED",
      roomId: "rm_catchup",
      lang: "ja-JP",
      lastSeq: 500,
      catchUpCount: 500,
    });
    expect(onCatchUpTruncated).toHaveBeenCalledWith(500);
    expect(onSubscribed).toHaveBeenLastCalledWith("ja-JP", {
      isReconnect: true,
      afterSeq: 0,
      serverCatchUp: true,
    });
    subscriber.disconnect();
  });

  it("handles replay flag, empty Final translation fallback, and noteFinalSeq cursor", () => {
    vi.useFakeTimers();
    const sockets: FakeWebSocket[] = [];
    const onSubtitleSegment = vi.fn();
    const subscriber = new SubtitleSubscriber({
      roomId: "rm_fallback",
      token: "tok",
      lang: "en-US",
      wsBaseUrl: "ws://localhost:8000",
      random: () => 1,
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: { onSubtitleSegment },
    });

    subscriber.connect();
    sockets[0].emitOpen();
    sockets[0].emitJson({
      event: "SUBTITLE_SEGMENT",
      roomId: "rm_fallback",
      segmentId: "seg-1",
      seqStart: 7,
      seqEnd: 8,
      isFinal: true,
      replay: true,
      sourceLang: "vi-VN",
      sourceText: "Xin chào",
      targetLang: "en-US",
      translatedText: null,
      ttsAudioUrl: null,
      ts: 1000,
    });

    expect(onSubtitleSegment).toHaveBeenCalledWith(
      expect.objectContaining({
        segmentId: "seg-1",
        seqStart: 7,
        replay: true,
        translatedText: "Xin chào",
      })
    );

    subscriber.noteFinalSeq(42);
    subscriber.noteFinalSeq(10); // monotonic: never moves backward
    sockets[0].close(1006, "Drop");
    vi.advanceTimersByTime(500);
    expect(sockets[1].url).toContain("afterSeq=42");
    subscriber.disconnect();
  });

  it("surfaces speaker status, backfill version, room state changes, and the backfill flag", () => {
    const sockets: FakeWebSocket[] = [];
    const onSubscribed = vi.fn();
    const onSpeakerStatus = vi.fn();
    const onBackfillCompleted = vi.fn();
    const onRoomStateChanged = vi.fn();
    const onSubtitleSegment = vi.fn();
    const subscriber = new SubtitleSubscriber({
      roomId: "rm_speaker",
      token: "tok",
      lang: "en-US",
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: {
        onSubscribed,
        onSpeakerStatus,
        onBackfillCompleted,
        onRoomStateChanged,
        onSubtitleSegment,
      },
    });

    subscriber.connect();
    sockets[0].emitOpen();
    sockets[0].emitJson({
      event: "SUBSCRIBED",
      roomId: "rm_speaker",
      lang: "en-US",
      speakerStatus: "RECONNECTING",
      backfillVersion: 2,
      roomStatus: "ACTIVE",
    });
    expect(onSubscribed).toHaveBeenLastCalledWith("en-US", {
      isReconnect: false,
      afterSeq: 0,
      serverCatchUp: false,
      speakerStatus: "RECONNECTING",
      backfillVersion: 2,
      roomStatus: "ACTIVE",
    });

    sockets[0].emitJson({ event: "SPEAKER_STATUS", roomId: "rm_speaker", status: "ONLINE" });
    sockets[0].emitJson({ event: "SPEAKER_STATUS", roomId: "rm_speaker", status: "BOGUS" });
    expect(onSpeakerStatus.mock.calls).toEqual([["ONLINE"]]);

    sockets[0].emitJson({ event: "BACKFILL_COMPLETED", backfillVersion: 3 });
    sockets[0].emitJson({ event: "BACKFILL_COMPLETED", backfillVersion: -1 });
    expect(onBackfillCompleted.mock.calls).toEqual([[3]]);

    sockets[0].emitJson({ event: "ROOM_STATE_CHANGED", status: "PAUSED", reason: "SPEAKER_OFFLINE" });
    sockets[0].emitJson({ event: "ROOM_STATE_CHANGED", status: "ACTIVE" });
    sockets[0].emitJson({ event: "ROOM_STATE_CHANGED" });
    expect(onRoomStateChanged.mock.calls).toEqual([
      ["PAUSED", "SPEAKER_OFFLINE"],
      ["ACTIVE", undefined],
    ]);

    sockets[0].emitJson({
      event: "SUBTITLE_SEGMENT",
      segmentId: "bf-1",
      seqStart: 5,
      isFinal: true,
      sourceText: "late",
      translatedText: "late en",
      targetLang: "en-US",
      backfill: true,
    });
    expect(onSubtitleSegment.mock.calls[0][0].backfill).toBe(true);
    subscriber.disconnect();
  });
});
