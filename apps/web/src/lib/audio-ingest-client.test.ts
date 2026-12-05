import { afterEach, describe, expect, it, vi } from "vitest";
import { resetLocaleStoreForTests, setCurrentLocale } from "./i18n/locale-store";
import { AudioIngestClient } from "./audio-ingest-client";
import { unpackAudioFrame } from "./audio-protocol";

class FakeWebSocket {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSING = 2;
  static readonly CLOSED = 3;

  readonly url: string;
  binaryType = "blob";
  readyState = FakeWebSocket.CONNECTING;
  sent: Array<Uint8Array | string> = [];

  onopen: (() => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: (() => void) | null = null;
  onclose: ((event: CloseEvent) => void) | null = null;

  constructor(url: string) {
    this.url = url;
  }

  send(data: Uint8Array | string): void {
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

  emitClose(code: number, reason = ""): void {
    this.readyState = FakeWebSocket.CLOSED;
    this.onclose?.({ code, reason } as CloseEvent);
  }
}

describe("AudioIngestClient", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("sends packed binary frames, prunes ring buffer on STREAM_ACK, and replays unacked frames on reconnect", () => {
    vi.useFakeTimers();
    const sockets: FakeWebSocket[] = [];
    const onAck = vi.fn();

    const client = new AudioIngestClient({
      roomId: "rm_123",
      token: "jwt_host_token",
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: { onAck },
    });

    client.connect();
    expect(sockets).toHaveLength(1);
    expect(sockets[0].url).toContain("/ws/v1/rooms/rm_123/ingest?token=jwt_host_token");
    sockets[0].emitOpen();
    // Handshake ACK of a brand-new room: numbering starts at 1.
    sockets[0].emitJson({ event: "STREAM_ACK", lastReceivedSeq: 0, lastCommittedSeq: 0 });

    const seq1 = client.sendAudioFrame(new Uint8Array(3200), true);
    const seq2 = client.sendAudioFrame(new Uint8Array(3200), false);
    expect(seq1).toBe(1);
    expect(seq2).toBe(2);
    expect(sockets[0].sent).toHaveLength(2);
    expect(unpackAudioFrame(sockets[0].sent[0] as Uint8Array).isSpeech).toBe(true);
    expect(unpackAudioFrame(sockets[0].sent[1] as Uint8Array).isSpeech).toBe(false);
    expect(client.ringBuffer.size).toBe(2);

    // Server commits seq 1 -> seq 1 pruned, seq 2 remains in ring buffer
    sockets[0].emitJson({
      event: "STREAM_ACK",
      lastReceivedSeq: 2,
      lastCommittedSeq: 1,
    });
    expect(client.ringBuffer.size).toBe(1);
    expect(onAck).toHaveBeenCalledWith({ lastReceivedSeq: 2, lastCommittedSeq: 1 }, 1);

    // Unexpected disconnect triggers reconnect and replays unacknowledged seq 2
    sockets[0].emitClose(1006, "Abnormal closure");
    expect(client.connectionState).toBe("RECONNECTING");
    vi.advanceTimersByTime(100);
    expect(sockets).toHaveLength(2);
    expect(sockets[1].url).toContain("lastCommittedSeq=1");

    sockets[1].emitOpen();
    expect(sockets[1].sent).toHaveLength(1);
    expect(unpackAudioFrame(sockets[1].sent[0] as Uint8Array).seqId).toBe(2);

    client.disconnect();
  });

  it("holds frames captured before the handshake ACK and numbers them after lastReceivedSeq", () => {
    const sockets: FakeWebSocket[] = [];
    const client = new AudioIngestClient({
      roomId: "rm_resume_mic",
      token: "jwt_host_token",
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
    });

    client.connect();
    sockets[0].emitOpen();
    // Mic audio arrives before the server says where the room's seq stands.
    expect(client.sendAudioFrame(new Uint8Array(3200), true, { timestampMs: 10 })).toBeNull();
    expect(client.sendAudioFrame(new Uint8Array(3200), true, { timestampMs: 20 })).toBeNull();
    client.sendEndOfSpeech();
    expect(sockets[0].sent).toHaveLength(0);
    expect(client.ringBuffer.size).toBe(0);

    sockets[0].emitJson({ event: "STREAM_ACK", lastReceivedSeq: 1200, lastCommittedSeq: 1190 });

    const [first, second, eos] = sockets[0].sent;
    expect(unpackAudioFrame(first as Uint8Array)).toMatchObject({ seqId: 1201, timestampMs: 10n });
    expect(unpackAudioFrame(second as Uint8Array)).toMatchObject({ seqId: 1202, timestampMs: 20n });
    expect(eos).toBe(JSON.stringify({ type: "END_OF_SPEECH" }));
    expect(client.ringBuffer.size).toBe(2);
    // Once synced, frames go out immediately with the next seq.
    expect(client.sendAudioFrame(new Uint8Array(3200), false)).toBe(1203);

    client.disconnect();
  });

  it("keeps only the newest frames while waiting for the handshake ACK", () => {
    const sockets: FakeWebSocket[] = [];
    const client = new AudioIngestClient({
      roomId: "rm_slow_handshake",
      token: "jwt_host_token",
      wsBaseUrl: "ws://localhost:8000",
      ringBufferMaxFrames: 3,
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
    });

    client.connect();
    for (let ts = 1; ts <= 5; ts += 1) {
      client.sendAudioFrame(new Uint8Array(3200), true, { timestampMs: ts });
    }
    sockets[0].emitOpen();
    sockets[0].emitJson({ event: "STREAM_ACK", lastReceivedSeq: 7, lastCommittedSeq: 7 });

    const sent = sockets[0].sent.map((packet) => unpackAudioFrame(packet as Uint8Array));
    expect(sent.map((frame) => [frame.seqId, Number(frame.timestampMs)])).toEqual([
      [8, 3],
      [9, 4],
      [10, 5],
    ]);

    client.disconnect();
  });

  it("stops without reconnecting when a newer connection takes over the room (4410)", () => {
    vi.useFakeTimers();
    const sockets: FakeWebSocket[] = [];
    const onError = vi.fn();
    const client = new AudioIngestClient({
      roomId: "rm_two_tabs",
      token: "jwt_host_token",
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: { onError },
    });

    client.connect();
    sockets[0].emitOpen();
    sockets[0].emitClose(4410, "Audio ingest taken over by a newer connection");
    vi.advanceTimersByTime(10_000);

    expect(sockets).toHaveLength(1);
    expect(client.connectionState).toBe("ERROR");
    expect(onError).toHaveBeenCalledWith(expect.stringContaining("kết nối khác"));
  });

  it("stops reconnecting and notifies UI when ROOM_AUTO_PAUSED is received", () => {
    const sockets: FakeWebSocket[] = [];
    const onAutoPaused = vi.fn();

    const client = new AudioIngestClient({
      roomId: "rm_silent",
      token: "jwt_host_token",
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: { onAutoPaused },
    });

    client.connect();
    sockets[0].emitOpen();
    sockets[0].emitJson({
      event: "ROOM_AUTO_PAUSED",
      reason: "SILENCE_TIMEOUT",
      message: "Room auto-paused after 15 minutes of silence.",
    });
    sockets[0].emitClose(4408, "Silence timeout");

    expect(client.connectionState).toBe("AUTO_PAUSED");
    expect(onAutoPaused).toHaveBeenCalledWith(
      "Phòng họp đã tự động tạm dừng do không phát hiện tiếng nói trong 15 phút để bảo vệ số dư ví."
    );
  });

  it("syncs seqCounter from server handshake STREAM_ACK and refreshes token via getToken on reconnect", async () => {
    vi.useFakeTimers();
    const sockets: FakeWebSocket[] = [];
    const getToken = vi
      .fn<() => Promise<string | null>>()
      .mockResolvedValueOnce("tok-1")
      .mockResolvedValueOnce("tok-2");

    const client = new AudioIngestClient({
      roomId: "rm_resume",
      getToken,
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
    });

    client.connect();
    await vi.advanceTimersByTimeAsync(0);
    expect(sockets).toHaveLength(1);
    expect(sockets[0].url).toContain("token=tok-1");
    sockets[0].emitOpen();

    // Server sends initial handshake STREAM_ACK reflecting prior session seq=1200
    sockets[0].emitJson({
      event: "STREAM_ACK",
      lastReceivedSeq: 1200,
      lastCommittedSeq: 1190,
    });

    // Next frame must continue monotonically at 1201 (not 1)
    const nextSeq = client.sendAudioFrame(new Uint8Array(3200), true);
    expect(nextSeq).toBe(1201);
    expect(unpackAudioFrame(sockets[0].sent[0] as Uint8Array).seqId).toBe(1201);

    // Transient 4503 drop refreshes token via getToken() -> tok-2
    sockets[0].emitClose(4503, "Audio buffer unavailable");
    await vi.advanceTimersByTimeAsync(100);
    expect(sockets).toHaveLength(2);
    expect(sockets[1].url).toContain("token=tok-2");

    client.disconnect();
  });

  it("dispatches SOURCE_TRANSCRIPT partial and final events via onSourceTranscript", () => {
    const sockets: FakeWebSocket[] = [];
    const onSourceTranscript = vi.fn();

    const client = new AudioIngestClient({
      roomId: "rm_stt",
      token: "jwt_host_token",
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: { onSourceTranscript },
    });

    client.connect();
    sockets[0].emitOpen();

    sockets[0].emitJson({
      event: "SOURCE_TRANSCRIPT",
      segmentId: "seg-1",
      seqStart: 1,
      seqEnd: 2,
      isFinal: false,
      sourceLang: "vi-VN",
      text: "Xin chào",
      startTimeMs: 140000,
      endTimeMs: 140200,
      ts: 1700000001000,
    });
    sockets[0].emitJson({
      event: "SOURCE_TRANSCRIPT",
      segmentId: "seg-1",
      seqStart: 1,
      seqEnd: 4,
      isFinal: true,
      sourceLang: "vi-VN",
      text: "Xin chào mọi người",
      ts: 1700000002000,
    });

    expect(onSourceTranscript).toHaveBeenCalledTimes(2);
    expect(onSourceTranscript).toHaveBeenNthCalledWith(1, {
      segmentId: "seg-1",
      seqStart: 1,
      seqEnd: 2,
      isFinal: false,
      sourceLang: "vi-VN",
      text: "Xin chào",
      startTimeMs: 140000,
      endTimeMs: 140200,
      ts: 1700000001000,
    });
    expect(onSourceTranscript).toHaveBeenNthCalledWith(2, {
      segmentId: "seg-1",
      seqStart: 1,
      seqEnd: 4,
      isFinal: true,
      sourceLang: "vi-VN",
      text: "Xin chào mọi người",
      startTimeMs: null,
      endTimeMs: null,
      ts: 1700000002000,
    });

    client.disconnect();
  });

  it("dispatches SUBTITLE_SEGMENT events via onSubtitleSegment", () => {
    const sockets: FakeWebSocket[] = [];
    const onSubtitleSegment = vi.fn();

    const client = new AudioIngestClient({
      roomId: "rm_mt",
      token: "jwt_host_token",
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: { onSubtitleSegment },
    });

    client.connect();
    sockets[0].emitOpen();
    sockets[0].emitJson({
      event: "SUBTITLE_SEGMENT",
      roomId: "rm_mt",
      segmentId: "seg-9",
      seqStart: 5,
      seqEnd: 8,
      isFinal: true,
      sourceLang: "vi-VN",
      sourceText: "Xin chào",
      targetLang: "en-US",
      translatedText: "Hello",
      ttsAudioUrl: null,
      startTimeMs: 5000,
      endTimeMs: 8100,
      ts: 1700000003000,
    });

    expect(onSubtitleSegment).toHaveBeenCalledWith({
      roomId: "rm_mt",
      segmentId: "seg-9",
      seqStart: 5,
      seqEnd: 8,
      isFinal: true,
      sourceLang: "vi-VN",
      sourceText: "Xin chào",
      targetLang: "en-US",
      translatedText: "Hello",
      ttsAudioUrl: null,
      startTimeMs: 5000,
      endTimeMs: 8100,
      ts: 1700000003000,
    });

    client.disconnect();
  });

  it("dispatches BILLING_TICK events to onBillingTick callback", () => {
    const sockets: FakeWebSocket[] = [];
    const onBillingTick = vi.fn();

    const client = new AudioIngestClient({
      roomId: "rm_bill",
      token: "jwt_host_token",
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: { onBillingTick },
    });

    client.connect();
    sockets[0].emitOpen();
    sockets[0].emitJson({
      event: "BILLING_TICK",
      totalCredits: 420.5,
      buckets: { promo: 0, plan: 120.5, topup: 300 },
      sessionCreditsUsed: 12.34,
      burnRatePerMinCredits: 15.0,
      estimatedRemainingMinutes: 28.0,
      warningLevel: "LOW_BALANCE_WARNING",
    });

    expect(onBillingTick).toHaveBeenCalledWith({
      totalCredits: 420.5,
      buckets: { promo: 0, plan: 120.5, topup: 300 },
      sessionCreditsUsed: 12.34,
      burnRatePerMinCredits: 15.0,
      estimatedRemainingMinutes: 28.0,
      warningLevel: "LOW_BALANCE_WARNING",
    });

    sockets[0].emitJson({
      event: "BILLING_TICK",
      totalCredits: 420.5,
      buckets: { promo: 0, plan: 120.5, topup: 300 },
      sessionCreditsUsed: 12.34,
      burnRatePerMinCredits: 0,
      estimatedRemainingMinutes: null,
      warningLevel: "NONE",
    });
    expect(onBillingTick).toHaveBeenLastCalledWith(
      expect.objectContaining({
        burnRatePerMinCredits: 0,
        estimatedRemainingMinutes: null,
        warningLevel: "NONE",
      })
    );

    client.disconnect();
  });

  it("handles GRACEFUL_DEGRADATION, QUOTA_EXHAUSTED, and does not reconnect on 4402", () => {
    vi.useFakeTimers();
    const sockets: FakeWebSocket[] = [];
    const onGracefulDegradation = vi.fn();
    const onQuotaExhausted = vi.fn();

    const client = new AudioIngestClient({
      roomId: "rm_qex",
      token: "jwt_host_token",
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: { onGracefulDegradation, onQuotaExhausted },
    });

    client.connect();
    sockets[0].emitOpen();
    sockets[0].emitJson({
      event: "GRACEFUL_DEGRADATION",
      reason: "LOW_BALANCE",
      message: "TTS paused",
    });
    expect(onGracefulDegradation).toHaveBeenCalledWith(
      "Số dư Credit dưới 1 phút. Hệ thống tự động tạm tắt giọng nói TTS và giữ phụ đề văn bản."
    );

    sockets[0].emitJson({
      event: "QUOTA_EXHAUSTED",
      reason: "ZERO_CREDITS",
      message: "Out of credits",
    });
    expect(onQuotaExhausted).toHaveBeenCalledWith({
      reason: "ZERO_CREDITS",
      message: "Số dư Credit đã hết (0.00 Cr). Phòng họp đã được đóng an toàn.",
    });

    sockets[0].emitClose(4402, "Quota exhausted");
    vi.advanceTimersByTime(1000);
    expect(sockets).toHaveLength(1);
    vi.useRealTimers();
  });

  it("translates WebSocket ERROR events by code without leaking raw backend message", () => {
    const sockets: FakeWebSocket[] = [];
    const onError = vi.fn();

    const client = new AudioIngestClient({
      roomId: "rm_err",
      token: "jwt_host_token",
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: { onError },
    });

    client.connect();
    sockets[0].emitOpen();
    sockets[0].emitJson({
      event: "ERROR",
      code: "STT_STREAM_ERROR",
      message: "Speech-to-text temporarily unavailable",
    });
    expect(onError).toHaveBeenCalledWith(
      "Dịch vụ nhận dạng giọng nói tạm thời gián đoạn. Hệ thống đang kết nối lại."
    );

    sockets[0].emitJson({
      event: "ERROR",
      code: "UNKNOWN_WS_CODE",
      message: "Raw English error",
    });
    expect(onError).toHaveBeenLastCalledWith("Lỗi giao thức truyền âm thanh.");

    setCurrentLocale("en");
    sockets[0].emitJson({
      event: "ERROR",
      code: "UNKNOWN_WS_CODE",
      message: "Raw English error",
    });
    expect(onError).toHaveBeenLastCalledWith("Audio streaming protocol error.");
    resetLocaleStoreForTests();
  });

  function makeReconnectingClient(onStateChange = vi.fn(), onError = vi.fn()) {
    const sockets: FakeWebSocket[] = [];
    const client = new AudioIngestClient({
      roomId: "rm_retry",
      token: "jwt_host_token",
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: { onStateChange, onError },
    });
    return { client, sockets, onStateChange, onError };
  }

  it("retries at once, then 4 times 5s apart, then goes OFFLINE and keeps retrying every 15s", () => {
    vi.useFakeTimers();
    const { client, sockets, onStateChange } = makeReconnectingClient();
    client.connect();
    sockets[0].emitOpen();

    sockets[0].emitClose(1006);
    vi.advanceTimersByTime(0);
    expect(sockets).toHaveLength(2); // immediate first retry
    for (let attempt = 2; attempt <= 5; attempt += 1) {
      sockets[sockets.length - 1].emitClose(1006);
      vi.advanceTimersByTime(4_999);
      expect(sockets).toHaveLength(attempt);
      vi.advanceTimersByTime(1);
      expect(sockets).toHaveLength(attempt + 1);
    }
    expect(client.connectionState).toBe("RECONNECTING");

    // The 5th retry fails too: OFFLINE, but retrying continues in the background.
    sockets[5].emitClose(1006);
    expect(client.connectionState).toBe("OFFLINE");
    vi.advanceTimersByTime(14_999);
    expect(sockets).toHaveLength(6);
    vi.advanceTimersByTime(1);
    expect(sockets).toHaveLength(7);
    expect(client.connectionState).toBe("OFFLINE");
    sockets[6].emitClose(1006);
    vi.advanceTimersByTime(15_000);
    expect(sockets).toHaveLength(8);

    sockets[7].emitOpen();
    expect(client.connectionState).toBe("CONNECTED");
    expect(onStateChange).toHaveBeenCalledWith("OFFLINE");

    // A successful connection resets the policy: the next drop retries at once again.
    sockets[7].emitClose(1006);
    vi.advanceTimersByTime(0);
    expect(sockets).toHaveLength(9);
    client.disconnect();
  });

  it("does not raise an error alert for each failed retry", () => {
    vi.useFakeTimers();
    const { client, sockets, onError } = makeReconnectingClient();
    client.connect();
    sockets[0].emitOpen();
    sockets[0].emitClose(1006);
    vi.advanceTimersByTime(0);
    sockets[1].onerror?.();
    sockets[1].emitClose(1006);
    expect(onError).not.toHaveBeenCalled();
    client.disconnect();
  });

  it("retryNow, coming back online and the tab becoming visible skip the wait", () => {
    vi.useFakeTimers();
    const { client, sockets } = makeReconnectingClient();
    client.connect();
    sockets[0].emitOpen();
    sockets[0].emitClose(1006);
    vi.advanceTimersByTime(0);

    sockets[1].emitClose(1006); // next retry is 5s away
    client.retryNow();
    expect(sockets).toHaveLength(3);

    sockets[2].emitClose(1006);
    window.dispatchEvent(new Event("online"));
    expect(sockets).toHaveLength(4);

    sockets[3].emitClose(1006);
    document.dispatchEvent(new Event("visibilitychange"));
    expect(sockets).toHaveLength(5);

    // Nothing pending: retryNow must not open a second socket next to a live one.
    client.retryNow();
    expect(sockets).toHaveLength(5);
    client.disconnect();
  });

  it("ignores network recovery events after disconnect", () => {
    vi.useFakeTimers();
    const { client, sockets } = makeReconnectingClient();
    client.connect();
    sockets[0].emitOpen();
    client.disconnect();

    window.dispatchEvent(new Event("online"));
    client.retryNow();
    vi.advanceTimersByTime(60_000);
    expect(sockets).toHaveLength(1);
    expect(client.connectionState).toBe("DISCONNECTED");
  });

  it("refreshes token once on 4401 even after onopen, stops if 4401 repeats, and resets guard on STREAM_ACK", async () => {
    vi.useFakeTimers();
    const sockets: FakeWebSocket[] = [];
    const getToken = vi
      .fn<(options?: { forceRefresh?: boolean }) => Promise<string | null>>()
      .mockResolvedValueOnce("expired-tok")
      .mockResolvedValueOnce("fresh-tok-1")
      .mockResolvedValueOnce("fresh-tok-2")
      .mockResolvedValueOnce("fresh-tok-3");
    const onError = vi.fn();

    const client = new AudioIngestClient({
      roomId: "rm_4401",
      getToken,
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: { onError },
    });

    client.connect();
    await vi.advanceTimersByTimeAsync(0);
    expect(sockets).toHaveLength(1);

    // Backend calls accept() before close(4401), so onopen fires before onclose(4401)
    sockets[0].emitOpen();
    sockets[0].emitClose(4401, "Unauthorized");
    await vi.advanceTimersByTimeAsync(0);
    expect(getToken).toHaveBeenLastCalledWith({ forceRefresh: true });
    expect(sockets).toHaveLength(2);
    expect(sockets[1].url).toContain("token=fresh-tok-1");

    // Second consecutive 4401 (with onopen!) must NOT loop infinitely
    sockets[1].emitOpen();
    sockets[1].emitClose(4401, "Unauthorized");
    expect(client.connectionState).toBe("ERROR");
    expect(onError).toHaveBeenCalledWith("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
    expect(getToken).toHaveBeenCalledTimes(2);

    // Reconnecting manually and receiving STREAM_ACK resets the 4401 guard for future expiry
    client.connect();
    await vi.advanceTimersByTimeAsync(0);
    expect(sockets).toHaveLength(3);
    sockets[2].emitOpen();
    sockets[2].emitJson({ event: "STREAM_ACK", lastReceivedSeq: 0, lastCommittedSeq: 0 });
    sockets[2].emitClose(4401, "Unauthorized");
    await vi.advanceTimersByTimeAsync(0);
    expect(sockets).toHaveLength(4);
    client.disconnect();
  });

  it("transitions to ERROR on 4401 when only static token is provided", () => {
    const sockets: FakeWebSocket[] = [];
    const onError = vi.fn();
    const client = new AudioIngestClient({
      roomId: "rm_4401_static",
      token: "static-tok",
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
      callbacks: { onError },
    });
    client.connect();
    sockets[0].emitOpen();
    sockets[0].emitClose(4401, "Unauthorized");
    expect(client.connectionState).toBe("ERROR");
    expect(onError).toHaveBeenCalledWith("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
  });

  it("evicts oldest frames from ringBuffer beyond 50 frames while seqSynced is true", () => {
    vi.useFakeTimers();
    const sockets: FakeWebSocket[] = [];
    const client = new AudioIngestClient({
      roomId: "rm_ring_cap",
      token: "jwt_host_token",
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const ws = new FakeWebSocket(url);
        sockets.push(ws);
        return ws as unknown as WebSocket;
      },
    });

    client.connect();
    sockets[0].emitOpen();
    sockets[0].emitJson({ event: "STREAM_ACK", lastReceivedSeq: 0, lastCommittedSeq: 0 });

    for (let i = 1; i <= 60; i += 1) {
      client.sendAudioFrame(new Uint8Array([i]), true);
    }
    expect(sockets[0].sent).toHaveLength(60);

    // Reconnect and receive STREAM_ACK with lastCommittedSeq=1; only the 50 newest frames (11..60) remain
    sockets[0].emitClose(1006, "Drop");
    vi.advanceTimersByTime(0);
    expect(sockets).toHaveLength(2);
    sockets[1].emitOpen();
    sockets[1].emitJson({ event: "STREAM_ACK", lastReceivedSeq: 1, lastCommittedSeq: 1 });

    expect(sockets[1].sent).toHaveLength(50);
    expect(unpackAudioFrame(sockets[1].sent[0] as Uint8Array).seqId).toBe(11);
    expect(unpackAudioFrame(sockets[1].sent[49] as Uint8Array).seqId).toBe(60);
    client.disconnect();
  });

  it("does not trigger retryNow on visibilitychange when hidden, only when visible", () => {
    vi.useFakeTimers();
    const { client, sockets } = makeReconnectingClient();
    try {
      client.connect();
      sockets[0].emitOpen();
      sockets[0].emitClose(1006, "Drop");
      vi.advanceTimersByTime(0);
      // Immediate retry #1 fires right away
      expect(sockets).toHaveLength(2);

      // Retry #2 is scheduled for 5s
      sockets[1].emitClose(1006, "Drop");
      expect(client.connectionState).toBe("RECONNECTING");

      Object.defineProperty(document, "visibilityState", { value: "hidden", configurable: true });
      document.dispatchEvent(new Event("visibilitychange"));
      expect(sockets).toHaveLength(2);

      Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
      document.dispatchEvent(new Event("visibilitychange"));
      expect(sockets).toHaveLength(3);
    } finally {
      Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
      client.disconnect();
    }
  });
});
