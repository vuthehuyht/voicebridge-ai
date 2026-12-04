import { describe, expect, it, vi } from "vitest";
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
    expect(onSubscribed).toHaveBeenCalledWith("en-US");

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

  it("syncs pending switchLanguage on SUBSCRIBED, reconnects on 1006, and stops on 4409", () => {
    vi.useFakeTimers();
    const sockets: FakeWebSocket[] = [];
    const states: string[] = [];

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

    // Non-retryable 4409 (room ENDED) -> ERROR without reconnect
    sockets[1].emitOpen();
    sockets[1].close(4409, "Room ended");
    expect(subscriber.connectionState).toBe("ERROR");
    vi.advanceTimersByTime(500);
    expect(sockets).toHaveLength(2);
    expect(states).toContain("ERROR");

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
});
