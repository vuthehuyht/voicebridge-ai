import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { resetLocaleStoreForTests } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import GuestRoomJoinPage from "./page";

vi.mock("next/navigation", () => ({
  usePathname: () => "/r/849-201/",
}));

describe("GuestRoomJoinPage (/r/[roomCode])", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    resetLocaleStoreForTests();
  });

  it("checks room code, shows AI consent banner, joins with passcode, and toggles TTS heartbeat", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/rooms/check/")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              roomId: "rm_guest_1",
              roomCode: "849-201",
              title: "AI Townhall",
              mode: "BROADCAST",
              status: "ACTIVE",
              sourceLang: "vi-VN",
              targetLangs: [
                { code: "en-US", ttsSupported: true },
                { code: "th-TH", ttsSupported: false },
              ],
              requiresPasscode: true,
              activeListeners: 3,
              maxListeners: 100,
              isFull: false,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      if (url.endsWith("/api/v1/rooms/join")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              roomId: "rm_guest_1",
              roomCode: "849-201",
              listenerId: "lst_1",
              displayName: "Minh",
              preferredLang: "en-US",
              ephemeralToken: "eph-jwt-1",
              expiresIn: 14400,
              appSyncEndpoint: "wss://mock/appsync",
              channelPrefix: "rooms/rm_guest_1/lang/",
              room: {
                roomId: "rm_guest_1",
                roomCode: "849-201",
                title: "AI Townhall",
                mode: "BROADCAST",
                status: "ACTIVE",
                sourceLang: "vi-VN",
                targetLangs: [
                  { code: "en-US", ttsSupported: true },
                  { code: "th-TH", ttsSupported: false },
                ],
                requiresPasscode: true,
                activeListeners: 4,
                maxListeners: 100,
                isFull: false,
              },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      if (url.includes("/api/v1/rooms/rm_guest_1/transcripts")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              roomId: "rm_guest_1",
              lang: "en-US",
              segments: [
                {
                  segmentId: "seg-hist-1",
                  seqStart: 1,
                  seqEnd: 2,
                  isFinal: true,
                  sourceLang: "vi-VN",
                  sourceText: "Chào mừng hội thảo",
                  targetLang: "en-US",
                  translatedText: "Welcome to the seminar",
                  ttsAudioUrl: null,
                  startTimeMs: 140000,
                  endTimeMs: 143500,
                  ts: 1700000000000,
                },
              ],
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      if (url.endsWith("/api/v1/rooms/rm_guest_1/heartbeat")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              roomId: "rm_guest_1",
              listenerId: "lst_1",
              activeListeners: 4,
              ttlSeconds: 45,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      return Promise.reject(new Error(`Unexpected fetch ${url}`));
    });

    render(<GuestRoomJoinPage />);

    expect(await screen.findByText("AI Townhall")).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent(/phiên dịch/i);

    fireEvent.change(screen.getByLabelText("Tên hiển thị của bạn"), {
      target: { value: "Minh" },
    });
    fireEvent.change(screen.getByLabelText("Mật khẩu phòng"), {
      target: { value: "4321" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Tham gia phòng ngay" }));

    expect(await screen.findByRole("status")).toHaveTextContent(/Đang kết nối vào phòng #849-201/i);
    expect(screen.getByTestId("live-transcript-feed")).toBeInTheDocument();
    expect(await screen.findByText("Welcome to the seminar")).toBeInTheDocument();
    // History rows show time since the session started, not the wall clock.
    expect(screen.getAllByText(/02:20/).length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: /đang tắt loa/i }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /đang bật loa/i })).toBeInTheDocument();
    });
    expect(fetchSpy).toHaveBeenCalledWith(
      expect.stringContaining("/api/v1/rooms/rm_guest_1/heartbeat"),
      expect.objectContaining({ method: "POST" })
    );

    // Switching to a text-only language auto-disables TTS and syncs heartbeat immediately
    fireEvent.click(screen.getByRole("button", { name: "th-TH" }));
    await waitFor(() => {
      const ttsButton = screen.getByRole("button", { name: /đang tắt loa/i });
      expect(ttsButton).toBeDisabled();
    });
    expect(fetchSpy).toHaveBeenLastCalledWith(
      expect.stringContaining("/api/v1/rooms/rm_guest_1/heartbeat"),
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ preferredLang: "th-TH", ttsEnabled: false }),
      })
    );
  });

  it("handles GRACEFUL_DEGRADATION and QUOTA_EXHAUSTED events on listener WebSocket", async () => {
    const originalWebSocket = globalThis.WebSocket;
    let latestOnMessage: ((e: MessageEvent) => void) | null = null;
    class MockWS {
      readyState = 1;
      close = vi.fn();
      send = vi.fn();
      onopen: (() => void) | null = null;
      private _onmessage: ((e: MessageEvent) => void) | null = null;
      get onmessage() {
        return this._onmessage;
      }
      set onmessage(fn: ((e: MessageEvent) => void) | null) {
        this._onmessage = fn;
        latestOnMessage = fn;
      }
      onerror: ((e: Event) => void) | null = null;
      onclose: ((e: CloseEvent) => void) | null = null;
    }
    globalThis.WebSocket = MockWS as unknown as typeof WebSocket;

    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/rooms/check/")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              roomId: "rm_guest_2",
              roomCode: "849-201",
              title: "Quota Listener Room",
              mode: "BROADCAST",
              status: "ACTIVE",
              sourceLang: "vi-VN",
              targetLangs: [{ code: "en-US", ttsSupported: true }],
              requiresPasscode: false,
              activeListeners: 1,
              maxListeners: 100,
              isFull: false,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      if (url.endsWith("/api/v1/rooms/rm_guest_2")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              roomId: "rm_guest_2",
              sourceLang: "vi-VN",
              targetLangs: ["en-US"],
              allowListenerDownload: true,
              transcriptStatus: "READY",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      if (url.endsWith("/api/v1/rooms/join")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              roomId: "rm_guest_2",
              roomCode: "849-201",
              listenerId: "lst_2",
              displayName: "Lan",
              preferredLang: "en-US",
              ephemeralToken: "eph-jwt-2",
              expiresIn: 14400,
              appSyncEndpoint: "wss://mock/appsync",
              channelPrefix: "rooms/rm_guest_2/lang/",
              room: {
                roomId: "rm_guest_2",
                roomCode: "849-201",
                title: "Quota Listener Room",
                mode: "BROADCAST",
                status: "ACTIVE",
                sourceLang: "vi-VN",
                targetLangs: [{ code: "en-US", ttsSupported: true }],
                requiresPasscode: false,
                activeListeners: 1,
                maxListeners: 100,
                isFull: false,
              },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      return Promise.resolve(
        new Response(JSON.stringify({ roomId: "rm_guest_2", lang: "en-US", segments: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );
    });

    try {
      render(<GuestRoomJoinPage />);
      expect(await screen.findByText("Quota Listener Room")).toBeInTheDocument();
      fireEvent.change(screen.getByLabelText("Tên hiển thị của bạn"), {
        target: { value: "Lan" },
      });
      fireEvent.click(screen.getByRole("button", { name: "Tham gia phòng ngay" }));

      expect(await screen.findByTestId("live-transcript-feed")).toBeInTheDocument();
      await waitFor(() => {
        expect(latestOnMessage).not.toBeNull();
      });

      act(() => {
        latestOnMessage?.({
          data: JSON.stringify({
            event: "GRACEFUL_DEGRADATION",
            reason: "LOW_BALANCE",
            message: "Credit balance below 1 minute. TTS audio paused.",
          }),
        } as MessageEvent);
      });
      expect(
        await screen.findByText(
          "Số dư Credit dưới 1 phút. Hệ thống tự động tạm tắt giọng nói TTS và giữ phụ đề văn bản."
        )
      ).toBeInTheDocument();

      act(() => {
        latestOnMessage?.({
          data: JSON.stringify({
            event: "QUOTA_EXHAUSTED",
            reason: "ZERO_CREDITS",
            message: "Credit balance exhausted.",
          }),
        } as MessageEvent);
      });
      expect(await screen.findByRole("alert")).toHaveTextContent(
        "Số dư Credit đã hết (0.00 Cr). Phòng họp đã được đóng an toàn."
      );
      // The ended room offers the transcript download the Host allowed (FR-406).
      expect(
        await screen.findByRole("button", { name: "Tải biên bản định dạng TXT" })
      ).toBeInTheDocument();
    } finally {
      globalThis.WebSocket = originalWebSocket;
    }
  });

  it("renders English copy when locale switches to en", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          roomId: "rm_guest_en",
          roomCode: "849-201",
          title: "English Townhall",
          mode: "BROADCAST",
          status: "ACTIVE",
          sourceLang: "vi-VN",
          targetLangs: [{ code: "en-US", ttsSupported: true }],
          requiresPasscode: false,
          activeListeners: 1,
          maxListeners: 100,
          isFull: false,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    render(
      <I18nProvider>
        <GuestRoomJoinPage />
      </I18nProvider>
    );

    expect(await screen.findByText("English Townhall")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "English" }));

    expect(screen.getByLabelText("Your display name")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Join room now" })).toBeInTheDocument();
  });

  it("shows connection error status and Reconnect button when subscriber closes with 4403", async () => {
    const originalWebSocket = globalThis.WebSocket;
    let latestSocket: {
      readyState: number;
      onopen: (() => void) | null;
      onmessage: ((event: MessageEvent) => void) | null;
      onerror: (() => void) | null;
      onclose: ((event: CloseEvent) => void) | null;
      send: ReturnType<typeof vi.fn>;
      close: ReturnType<typeof vi.fn>;
    } | null = null;
    let wsCreatedCount = 0;

    globalThis.WebSocket = vi.fn(() => {
      wsCreatedCount += 1;
      const sock = {
        readyState: 0,
        onopen: null as (() => void) | null,
        onmessage: null as ((event: MessageEvent) => void) | null,
        onerror: null as (() => void) | null,
        onclose: null as ((event: CloseEvent) => void) | null,
        send: vi.fn(),
        close: vi.fn(),
      };
      latestSocket = sock;
      return sock;
    }) as unknown as typeof WebSocket;

    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/rooms/check/")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              roomId: "rm_guest_err",
              roomCode: "849-201",
              title: "Error Test Room",
              mode: "BROADCAST",
              status: "ACTIVE",
              sourceLang: "vi-VN",
              targetLangs: [{ code: "en-US", ttsSupported: false }],
              requiresPasscode: false,
              activeListeners: 1,
              maxListeners: 100,
              isFull: false,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      if (url.endsWith("/api/v1/rooms/join")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              roomId: "rm_guest_err",
              roomCode: "849-201",
              listenerId: "lst_err",
              displayName: "An",
              preferredLang: "en-US",
              ephemeralToken: "eph-err-1",
              expiresIn: 14400,
              appSyncEndpoint: "wss://mock/appsync",
              channelPrefix: "rooms/rm_guest_err/lang/",
              room: {
                roomId: "rm_guest_err",
                roomCode: "849-201",
                title: "Error Test Room",
                mode: "BROADCAST",
                status: "ACTIVE",
                sourceLang: "vi-VN",
                targetLangs: [{ code: "en-US", ttsSupported: false }],
                requiresPasscode: false,
                activeListeners: 1,
                maxListeners: 100,
                isFull: false,
              },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      if (url.includes("/transcripts")) {
        return Promise.resolve(
          new Response(JSON.stringify({ roomId: "rm_guest_err", lang: "en-US", segments: [] }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      }
      if (url.endsWith("/heartbeat")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              roomId: "rm_guest_err",
              listenerId: "lst_err",
              activeListeners: 1,
              ttlSeconds: 90,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      return Promise.reject(new Error(`Unexpected fetch ${url}`));
    });

    try {
      render(<GuestRoomJoinPage />);
      expect(await screen.findByText("Error Test Room")).toBeInTheDocument();
      fireEvent.change(screen.getByLabelText("Tên hiển thị của bạn"), { target: { value: "An" } });
      fireEvent.click(screen.getByRole("button", { name: "Tham gia phòng ngay" }));

      await waitFor(() => expect(latestSocket).not.toBeNull());
      act(() => {
        if (!latestSocket) {
          return;
        }
        latestSocket.readyState = 1;
        latestSocket.onopen?.();
        latestSocket.onclose?.({ code: 4403, reason: "Expired" } as CloseEvent);
      });

      expect(screen.getByRole("status")).toHaveTextContent(/Kết nối phụ đề đã dừng/i);
      const alert = screen.getByRole("alert");
      expect(alert).toHaveTextContent(/Phiên nghe đã hết hạn/i);

      // Clicking Reconnect sends heartbeat to re-admit presence before opening socket #2
      fireEvent.click(screen.getByRole("button", { name: "Kết nối lại" }));
      await waitFor(() => expect(wsCreatedCount).toBe(2));

      // 4409 room ended transitions cleanly into roomEndedNotice without Reconnect button
      act(() => {
        if (!latestSocket) {
          return;
        }
        latestSocket.readyState = 1;
        latestSocket.onopen?.();
        latestSocket.onclose?.({ code: 4409, reason: "Room has already ended" } as CloseEvent);
      });
      expect(screen.getByRole("alert")).toHaveTextContent("Phòng dịch đã kết thúc.");
      expect(screen.queryByRole("button", { name: "Kết nối lại" })).not.toBeInTheDocument();
    } finally {
      globalThis.WebSocket = originalWebSocket;
    }
  });

  it("sends heartbeat on visibilitychange=visible, refreshes token on 4401, and handles 4404/4409-too-many & TTS unlock/enqueue", async () => {
    const originalWebSocket = globalThis.WebSocket;
    const originalAudio = globalThis.Audio;
    let latestSocket: {
      readyState: number;
      onopen: (() => void) | null;
      onmessage: ((event: MessageEvent) => void) | null;
      onerror: (() => void) | null;
      onclose: ((event: CloseEvent) => void) | null;
      send: ReturnType<typeof vi.fn>;
      close: ReturnType<typeof vi.fn>;
    } | null = null;
    const wsUrls: string[] = [];
    let heartbeatCalls = 0;
    let joinCalls = 0;
    const audioPlaySpy = vi.fn().mockResolvedValue(undefined);
    const audioPauseSpy = vi.fn();
    const audioInstances: Array<{ src: string }> = [];

    globalThis.Audio = vi.fn(() => {
      const inst = {
        src: "",
        muted: false,
        playbackRate: 1.0,
        play: audioPlaySpy,
        pause: audioPauseSpy,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      };
      audioInstances.push(inst);
      return inst;
    }) as unknown as typeof Audio;

    globalThis.WebSocket = vi.fn((url: string) => {
      wsUrls.push(url);
      const sock = {
        readyState: 0,
        onopen: null as (() => void) | null,
        onmessage: null as ((event: MessageEvent) => void) | null,
        onerror: null as (() => void) | null,
        onclose: null as ((event: CloseEvent) => void) | null,
        send: vi.fn(),
        close: vi.fn(),
      };
      latestSocket = sock;
      return sock;
    }) as unknown as typeof WebSocket;

    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/rooms/check/")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              roomId: "rm_guest_f6",
              roomCode: "849-201",
              title: "F6 Test Room",
              mode: "BROADCAST",
              status: "ACTIVE",
              sourceLang: "vi-VN",
              targetLangs: [{ code: "en-US", ttsSupported: true }],
              requiresPasscode: false,
              activeListeners: 1,
              maxListeners: 100,
              isFull: false,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      if (url.endsWith("/api/v1/rooms/join")) {
        joinCalls += 1;
        return Promise.resolve(
          new Response(
            JSON.stringify({
              roomId: "rm_guest_f6",
              roomCode: "849-201",
              listenerId: "lst_f6",
              ephemeralToken: `tok-${joinCalls}`,
              preferredLang: "en-US",
              ttsEnabled: true,
              activeListeners: 2,
              room: {
                roomId: "rm_guest_f6",
                roomCode: "849-201",
                title: "F6 Test Room",
                mode: "BROADCAST",
                status: "ACTIVE",
                sourceLang: "vi-VN",
                targetLangs: [{ code: "en-US", ttsSupported: true }],
                activeListeners: 2,
                maxListeners: 100,
              },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      if (url.includes("/heartbeat")) {
        heartbeatCalls += 1;
        return Promise.resolve(
          new Response(JSON.stringify({ activeListeners: 2 }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      }
      return Promise.reject(new Error(`Unexpected fetch: ${url}`));
    });

    try {
      render(<GuestRoomJoinPage />);
      await screen.findByText("F6 Test Room");
      fireEvent.change(screen.getByLabelText("Tên hiển thị của bạn"), { target: { value: "Lan" } });
      fireEvent.click(screen.getByRole("button", { name: "Tham gia phòng ngay" }));

      await waitFor(() => expect(wsUrls).toHaveLength(1));
      // Synchronous unlock() on join should have created & played the silent WAV
      expect(audioPlaySpy).toHaveBeenCalledTimes(1);

      // 1. visibilitychange=hidden must NOT send heartbeat; visible MUST send immediately
      Object.defineProperty(document, "visibilityState", { value: "hidden", configurable: true });
      document.dispatchEvent(new Event("visibilitychange"));
      expect(heartbeatCalls).toBe(0);

      Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
      document.dispatchEvent(new Event("visibilitychange"));
      await waitFor(() => expect(heartbeatCalls).toBe(1));

      // 2. 4401 triggers token refresh via joinRoom and reconnects with tok-2
      await act(async () => {
        if (!latestSocket) {
          return;
        }
        latestSocket.readyState = 1;
        latestSocket.onopen?.();
        latestSocket.onclose?.({ code: 4401, reason: "Token expired" } as CloseEvent);
      });
      await waitFor(() => expect(wsUrls).toHaveLength(2), { timeout: 2500 });
      expect(wsUrls[1]).toContain("token=tok-2");

      // 3. Enable TTS, then SUBSCRIBED + SUBTITLE_SEGMENT with ttsAudioUrl enqueues audio playback
      fireEvent.click(screen.getByRole("button", { name: /đang tắt loa/i }));
      await waitFor(() => {
        expect(screen.getByRole("button", { name: /đang bật loa/i })).toBeInTheDocument();
      });
      act(() => {
        if (!latestSocket) {
          return;
        }
        latestSocket.readyState = 1;
        latestSocket.onopen?.();
        latestSocket.onmessage?.({
          data: JSON.stringify({ event: "SUBSCRIBED", lang: "en-US" }),
        } as MessageEvent);
        latestSocket.onmessage?.({
          data: JSON.stringify({
            event: "SUBTITLE_SEGMENT",
            roomId: "rm_guest_f6",
            segmentId: "seg-tts-1",
            seqStart: 1,
            seqEnd: 2,
            isFinal: true,
            sourceLang: "vi-VN",
            sourceText: "Xin chao",
            targetLang: "en-US",
            translatedText: "Hello",
            ttsAudioUrl: "https://cdn.example.com/tts/seg-1.mp3",
            ts: 1700000000000,
          }),
        } as MessageEvent);
      });
      await waitFor(() =>
        expect(audioInstances[0]?.src).toBe("https://cdn.example.com/tts/seg-1.mp3")
      );

      // 4. 4409 too many connections shows connection error + Reconnect button
      act(() => {
        latestSocket?.onclose?.({
          code: 4409,
          reason: "Too many concurrent connections",
        } as CloseEvent);
      });
      expect(screen.getByRole("button", { name: "Kết nối lại" })).toBeInTheDocument();

      // 5. 4404 room not found also enters terminal error
      fireEvent.click(screen.getByRole("button", { name: "Kết nối lại" }));
      await waitFor(() => expect(wsUrls).toHaveLength(3));
      act(() => {
        latestSocket?.onclose?.({ code: 4404, reason: "Room not found" } as CloseEvent);
      });
      expect(screen.getByRole("button", { name: "Kết nối lại" })).toBeInTheDocument();
    } finally {
      Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
      globalThis.WebSocket = originalWebSocket;
      globalThis.Audio = originalAudio;
    }
  });

  it("skips REST on serverCatchUp, hydrates on fallback or CATCHUP_TRUNCATED, falls back REST empty translation, and skips TTS on replay", async () => {
    const originalWebSocket = globalThis.WebSocket;
    const originalAudio = globalThis.Audio;
    const transcriptUrls: string[] = [];
    const audioPlaySpy = vi.fn().mockResolvedValue(undefined);
    let latestSocket: {
      readyState: number;
      onopen: (() => void) | null;
      onmessage: ((e: MessageEvent) => void) | null;
      onclose: ((e: CloseEvent) => void) | null;
    } | null = null;

    const recordSocket = (sock: {
      readyState: number;
      onopen: (() => void) | null;
      onmessage: ((e: MessageEvent) => void) | null;
      onclose: ((e: CloseEvent) => void) | null;
    }) => {
      latestSocket = sock;
    };

    class MockWS {
      readyState = 0;
      close = vi.fn();
      send = vi.fn();
      onopen: (() => void) | null = null;
      onmessage: ((e: MessageEvent) => void) | null = null;
      onerror: ((e: Event) => void) | null = null;
      onclose: ((e: CloseEvent) => void) | null = null;
      constructor() {
        recordSocket(this);
      }
    }
    globalThis.WebSocket = MockWS as unknown as typeof WebSocket;
    globalThis.Audio = vi.fn(() => ({
      src: "",
      volume: 1,
      playbackRate: 1,
      preload: "auto",
      play: audioPlaySpy,
      pause: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })) as unknown as typeof Audio;

    let transcriptCall = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/rooms/check/")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              roomId: "rm_catchup_fe",
              roomCode: "849-201",
              title: "Catchup Room",
              mode: "BROADCAST",
              status: "ACTIVE",
              sourceLang: "vi-VN",
              targetLangs: [{ code: "en-US", ttsSupported: true }],
              requiresPasscode: false,
              activeListeners: 1,
              maxListeners: 100,
              isFull: false,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      if (url.endsWith("/api/v1/rooms/join")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              roomId: "rm_catchup_fe",
              roomCode: "849-201",
              listenerId: "lst_cu",
              displayName: "Lan",
              preferredLang: "en-US",
              ephemeralToken: "eph-cu-1",
              expiresIn: 14400,
              appSyncEndpoint: "wss://mock/appsync",
              channelPrefix: "rooms/rm_catchup_fe/lang/",
              room: {
                roomId: "rm_catchup_fe",
                roomCode: "849-201",
                title: "Catchup Room",
                mode: "BROADCAST",
                status: "ACTIVE",
                sourceLang: "vi-VN",
                targetLangs: [{ code: "en-US", ttsSupported: true }],
                activeListeners: 1,
              },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      if (url.includes("/transcripts")) {
        transcriptUrls.push(url);
        transcriptCall += 1;
        const segments =
          transcriptCall === 1
            ? [
                {
                  segmentId: "seg-rest-1",
                  seqStart: 5,
                  seqEnd: 6,
                  isFinal: true,
                  sourceLang: "vi-VN",
                  sourceText: "Câu gốc chưa dịch",
                  targetLang: "en-US",
                  translatedText: null,
                  ttsAudioUrl: null,
                  startTimeMs: 1000,
                  endTimeMs: 2000,
                  ts: 1000,
                },
              ]
            : [
                {
                  segmentId: "seg-rest-2",
                  seqStart: 12,
                  seqEnd: 13,
                  isFinal: true,
                  sourceLang: "vi-VN",
                  sourceText: "Câu bù thêm",
                  targetLang: "en-US",
                  translatedText: "Extra catchup",
                  ttsAudioUrl: null,
                  startTimeMs: 2000,
                  endTimeMs: 3000,
                  ts: 2000,
                },
              ];
        return Promise.resolve(
          new Response(JSON.stringify({ roomId: "rm_catchup_fe", lang: "en-US", segments }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      }
      return Promise.resolve(
        new Response(JSON.stringify({ activeListeners: 1, ttsEnabled: true }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );
    });

    try {
      render(<GuestRoomJoinPage />);
      await screen.findByText("Catchup Room");
      fireEvent.change(screen.getByLabelText("Tên hiển thị của bạn"), { target: { value: "Lan" } });
      fireEvent.click(screen.getByRole("button", { name: "Tham gia phòng ngay" }));

      await waitFor(() => expect(transcriptUrls).toHaveLength(1));
      // REST segment with translatedText=null falls back to sourceText (no stuck "Đang dịch...")
      expect(await screen.findAllByText("Câu gốc chưa dịch")).toHaveLength(2);

      // Enable TTS, then receive a replayed segment -> must NOT enqueue TTS audio
      fireEvent.click(screen.getByRole("button", { name: /đang tắt loa/i }));
      await waitFor(() => {
        expect(screen.getByRole("button", { name: /đang bật loa/i })).toBeInTheDocument();
      });
      const playCallsAfterUnlock = audioPlaySpy.mock.calls.length;

      act(() => {
        latestSocket!.readyState = 1;
        latestSocket!.onopen?.();
        latestSocket!.onmessage?.({
          data: JSON.stringify({ event: "SUBSCRIBED", lang: "en-US", lastSeq: 5 }),
        } as MessageEvent);
        latestSocket!.onmessage?.({
          data: JSON.stringify({
            event: "SUBTITLE_SEGMENT",
            roomId: "rm_catchup_fe",
            segmentId: "seg-replay-1",
            seqStart: 6,
            seqEnd: 7,
            isFinal: true,
            replay: true,
            sourceLang: "vi-VN",
            sourceText: "Câu replay",
            targetLang: "en-US",
            translatedText: "Replayed line",
            ttsAudioUrl: "https://cdn.example.com/should-not-play.mp3",
            ts: 1500,
          }),
        } as MessageEvent);
      });
      expect(screen.getByText("Replayed line")).toBeInTheDocument();
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 0));
      });
      expect(audioPlaySpy).toHaveBeenCalledTimes(playCallsAfterUnlock);

      // Reconnect with serverCatchUp=true (catchUpCount present) -> must NOT call REST
      act(() => {
        latestSocket!.onclose?.({ code: 1006, reason: "Drop" } as CloseEvent);
      });
      await waitFor(() => expect(latestSocket!.readyState).toBe(0), { timeout: 2000 });
      act(() => {
        latestSocket!.readyState = 1;
        latestSocket!.onopen?.();
        latestSocket!.onmessage?.({
          data: JSON.stringify({
            event: "SUBSCRIBED",
            lang: "en-US",
            lastSeq: 6,
            catchUpCount: 0,
          }),
        } as MessageEvent);
      });
      expect(transcriptUrls).toHaveLength(1);

      // CATCHUP_TRUNCATED triggers REST hydrate with afterSeq=nextAfterSeq
      act(() => {
        latestSocket!.onmessage?.({
          data: JSON.stringify({ event: "CATCHUP_TRUNCATED", nextAfterSeq: 10 }),
        } as MessageEvent);
      });
      await waitFor(() => expect(transcriptUrls).toHaveLength(2));
      expect(transcriptUrls[1]).toContain("afterSeq=10");
      expect(await screen.findByText("Extra catchup")).toBeInTheDocument();

      // Reconnect with serverCatchUp=false (old server) -> calls REST with afterSeq=12
      act(() => {
        latestSocket!.onclose?.({ code: 1006, reason: "Drop" } as CloseEvent);
      });
      await waitFor(() => expect(latestSocket!.readyState).toBe(0), { timeout: 2000 });
      act(() => {
        latestSocket!.readyState = 1;
        latestSocket!.onopen?.();
        latestSocket!.onmessage?.({
          data: JSON.stringify({ event: "SUBSCRIBED", lang: "en-US" }),
        } as MessageEvent);
      });
      await waitFor(() => expect(transcriptUrls).toHaveLength(3));
      expect(transcriptUrls[2]).toContain("afterSeq=12");
    } finally {
      globalThis.WebSocket = originalWebSocket;
      globalThis.Audio = originalAudio;
    }
  });

  it("shows the localized room-ended notice when a language switch finds the room gone", async () => {
    const originalWebSocket = globalThis.WebSocket;
    class MockWS {
      readyState = 0;
      close = vi.fn();
      send = vi.fn();
      onopen: (() => void) | null = null;
      onmessage: ((e: MessageEvent) => void) | null = null;
      onerror: ((e: Event) => void) | null = null;
      onclose: ((e: CloseEvent) => void) | null = null;
    }
    globalThis.WebSocket = MockWS as unknown as typeof WebSocket;
    const room = {
      roomId: "rm_gone_fe",
      roomCode: "849-201",
      title: "Gone Room",
      mode: "BROADCAST",
      status: "ACTIVE",
      sourceLang: "vi-VN",
      targetLangs: [
        { code: "en-US", ttsSupported: false },
        { code: "ja-JP", ttsSupported: false },
      ],
      activeListeners: 1,
    };
    const json = (body: unknown, status = 200) =>
      Promise.resolve(
        new Response(JSON.stringify(body), {
          status,
          headers: { "Content-Type": "application/json" },
        })
      );
    let roomGone = false;
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/rooms/check/")) {
        return json({ ...room, requiresPasscode: false, maxListeners: 100, isFull: false });
      }
      if (url.endsWith("/api/v1/rooms/join")) {
        return json({
          roomId: room.roomId,
          roomCode: room.roomCode,
          listenerId: "lst_gone",
          displayName: "Lan",
          preferredLang: "en-US",
          ephemeralToken: "eph-gone-1",
          expiresIn: 14400,
          appSyncEndpoint: "wss://mock/appsync",
          channelPrefix: "rooms/rm_gone_fe/lang/",
          room,
        });
      }
      if (url.includes("/transcripts")) {
        return json({ roomId: room.roomId, lang: "en-US", segments: [] });
      }
      if (roomGone) {
        return json({ error: { code: "ROOM_ENDED", message: "Room has ended" } }, 410);
      }
      return json({ activeListeners: 1, ttsEnabled: false });
    });

    try {
      render(
        <I18nProvider>
          <GuestRoomJoinPage />
        </I18nProvider>
      );
      expect(await screen.findByText("Gone Room")).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "English" }));
      fireEvent.change(screen.getByLabelText("Your display name"), { target: { value: "Lan" } });
      fireEvent.click(screen.getByRole("button", { name: "Join room now" }));

      const jaPill = await screen.findByRole("button", { name: "ja-JP" });
      roomGone = true;
      fireEvent.click(jaPill);

      // Localized from the i18n dictionary, not a hardcoded Vietnamese string.
      expect(
        await screen.findByText("The Host has ended this translation room.")
      ).toBeInTheDocument();
    } finally {
      globalThis.WebSocket = originalWebSocket;
    }
  });

  it("shows the speaker reconnecting banner, rehydrates on a newer backfillVersion, and explains an auto-pause", async () => {
    const originalWebSocket = globalThis.WebSocket;
    const transcriptUrls: string[] = [];
    let latestSocket: {
      readyState: number;
      onopen: (() => void) | null;
      onmessage: ((e: MessageEvent) => void) | null;
    } | null = null;
    class MockWS {
      readyState = 0;
      close = vi.fn();
      send = vi.fn();
      onopen: (() => void) | null = null;
      onmessage: ((e: MessageEvent) => void) | null = null;
      onerror: ((e: Event) => void) | null = null;
      onclose: ((e: CloseEvent) => void) | null = null;
      constructor() {
        // eslint-disable-next-line @typescript-eslint/no-this-alias
        latestSocket = this;
      }
    }
    globalThis.WebSocket = MockWS as unknown as typeof WebSocket;
    const room = {
      roomId: "rm_speaker_fe",
      roomCode: "849-201",
      title: "Speaker Room",
      mode: "BROADCAST",
      status: "ACTIVE",
      sourceLang: "vi-VN",
      targetLangs: [{ code: "en-US", ttsSupported: false }],
      activeListeners: 1,
    };
    const json = (body: unknown) =>
      Promise.resolve(
        new Response(JSON.stringify(body), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/rooms/check/")) {
        return json({ ...room, requiresPasscode: false, maxListeners: 100, isFull: false });
      }
      if (url.endsWith("/api/v1/rooms/join")) {
        return json({
          roomId: room.roomId,
          roomCode: room.roomCode,
          listenerId: "lst_sp",
          displayName: "Lan",
          preferredLang: "en-US",
          ephemeralToken: "eph-sp-1",
          expiresIn: 14400,
          appSyncEndpoint: "wss://mock/appsync",
          channelPrefix: "rooms/rm_speaker_fe/lang/",
          room,
        });
      }
      if (url.includes("/transcripts")) {
        transcriptUrls.push(url);
        const segments =
          transcriptUrls.length === 1
            ? []
            : [
                {
                  segmentId: "seg-bf-1",
                  seqStart: 3,
                  seqEnd: 4,
                  isFinal: true,
                  sourceLang: "vi-VN",
                  sourceText: "Câu nói lúc mất mạng",
                  targetLang: "en-US",
                  translatedText: "Said while offline",
                  ttsAudioUrl: null,
                  startTimeMs: 1000,
                  endTimeMs: 2000,
                  ts: 1000,
                  backfill: true,
                },
              ];
        return json({ roomId: room.roomId, lang: "en-US", segments });
      }
      return json({ activeListeners: 1, ttsEnabled: false });
    });
    const emit = (payload: Record<string, unknown>) =>
      act(() => {
        latestSocket!.onmessage?.({ data: JSON.stringify(payload) } as MessageEvent);
      });

    try {
      render(<GuestRoomJoinPage />);
      await screen.findByText("Speaker Room");
      fireEvent.change(screen.getByLabelText("Tên hiển thị của bạn"), { target: { value: "Lan" } });
      fireEvent.click(screen.getByRole("button", { name: "Tham gia phòng ngay" }));
      await waitFor(() => expect(transcriptUrls).toHaveLength(1));

      act(() => {
        latestSocket!.readyState = 1;
        latestSocket!.onopen?.();
      });
      emit({
        event: "SUBSCRIBED",
        lang: "en-US",
        lastSeq: 0,
        speakerStatus: "RECONNECTING",
        backfillVersion: 1,
      });
      expect(screen.getByTestId("speaker-reconnecting-banner")).toBeInTheDocument();
      // The first backfillVersion is only a baseline: no extra history load.
      expect(transcriptUrls).toHaveLength(1);

      emit({ event: "SPEAKER_STATUS", status: "ONLINE" });
      expect(screen.queryByTestId("speaker-reconnecting-banner")).not.toBeInTheDocument();

      // A live sentence clears a stale banner even if SPEAKER_STATUS ONLINE was missed.
      emit({ event: "SPEAKER_STATUS", status: "RECONNECTING" });
      expect(screen.getByTestId("speaker-reconnecting-banner")).toBeInTheDocument();
      emit({
        event: "SUBTITLE_SEGMENT",
        segmentId: "seg-live-1",
        seqStart: 20,
        isFinal: true,
        sourceText: "Câu trực tiếp",
        targetLang: "en-US",
        translatedText: "Live line",
      });
      expect(screen.queryByTestId("speaker-reconnecting-banner")).not.toBeInTheDocument();

      emit({ event: "BACKFILL_COMPLETED", backfillVersion: 1 });
      expect(transcriptUrls).toHaveLength(1);
      // A CATCHUP_TRUNCATED right after supersedes the full reload; it must stay a full one.
      emit({ event: "BACKFILL_COMPLETED", backfillVersion: 2 });
      emit({ event: "CATCHUP_TRUNCATED", nextAfterSeq: 10 });
      await waitFor(() => expect(transcriptUrls).toHaveLength(3));
      // Full history reload (afterSeq omitted = from the start).
      expect(transcriptUrls[1]).not.toContain("afterSeq");
      expect(transcriptUrls[2]).not.toContain("afterSeq");
      expect(await screen.findByText("Said while offline")).toBeInTheDocument();
      expect(screen.getAllByTestId("segment-backfill-tag").length).toBeGreaterThan(0);

      emit({ event: "ROOM_STATE_CHANGED", status: "PAUSED", reason: "SPEAKER_OFFLINE" });
      expect(screen.getByTestId("room-paused-notice")).toHaveTextContent(
        "Phòng đã tự tạm dừng vì Diễn giả mất kết nối quá 15 phút."
      );
      emit({ event: "ROOM_STATE_CHANGED", status: "PAUSED" });
      expect(screen.getByTestId("room-paused-notice")).toHaveTextContent(
        "Phòng đang tạm dừng. Phụ đề sẽ tiếp tục khi Host bắt đầu lại."
      );
      emit({ event: "ROOM_STATE_CHANGED", status: "ACTIVE" });
      expect(screen.queryByTestId("room-paused-notice")).not.toBeInTheDocument();

      // A reconnect handshake restates the room status missed while offline.
      emit({ event: "SUBSCRIBED", lang: "en-US", roomStatus: "PAUSED", backfillVersion: 2 });
      expect(screen.getByTestId("room-paused-notice")).toBeInTheDocument();
      emit({ event: "SUBSCRIBED", lang: "en-US", roomStatus: "ACTIVE", backfillVersion: 2 });
      expect(screen.queryByTestId("room-paused-notice")).not.toBeInTheDocument();
    } finally {
      globalThis.WebSocket = originalWebSocket;
    }
  });
});
