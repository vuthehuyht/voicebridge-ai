import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import HostRoomControlPage from "./page";
import { clearAuthSession, saveAuthSession } from "@/lib/auth-storage";

vi.mock("next/navigation", () => ({
  usePathname: () => "/dashboard/rooms/rm_ctrl_1/",
}));

const BASE_ROOM = {
  roomId: "rm_ctrl_1",
  roomCode: "849-201",
  hostId: "host-1",
  title: "Product Launch",
  mode: "BROADCAST",
  status: "IDLE",
  sourceLang: "vi-VN",
  targetLangs: ["en-US"],
  maxListeners: 100,
  activeListeners: 2,
  hasPasscode: false,
  allowListenerDownload: false,
  maxDurationMinutes: null,
  joinUrl: "http://localhost:3000/r/849-201",
  estimatedBurnRatePerMinCredits: "6.90",
  duplexRouting: { enabled: false, pair: [], burnRateMultiplier: 1 },
  totalCreditsUsed: "0.00",
  totalDurationSec: 0,
  transcriptStatus: "NONE",
  summaryStatus: "NONE",
  startedAt: null,
  endedAt: null,
  createdAt: "2026-11-28T00:00:00Z",
};

describe("HostRoomControlPage (/dashboard/rooms/[roomId])", () => {
  beforeEach(() => {
    saveAuthSession(
      {
        tokens: { accessToken: "host-jwt", idToken: "id-jwt", expiresIn: 3600, tokenType: "Bearer" },
        user: {
          id: "host-1",
          email: "host@example.com",
          role: "HOST",
          status: "ACTIVE",
          fullName: "Host",
          avatarUrl: null,
          defaultSourceLang: "vi-VN",
          defaultTargetLangs: ["en-US"],
          timezone: "Asia/Ho_Chi_Minh",
        },
      },
      true
    );
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    clearAuthSession();
    resetLocaleStoreForTests();
  });

  it("loads IDLE room, edits target languages while IDLE, then locks config after START", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/rooms/rm_ctrl_1") && (!init?.method || init.method === "GET")) {
        return Promise.resolve(
          new Response(JSON.stringify(BASE_ROOM), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      }
      if (url.endsWith("/api/v1/rooms/rm_ctrl_1/state")) {
        return Promise.resolve(
          new Response(JSON.stringify({ ...BASE_ROOM, status: "ACTIVE" }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      }
      if (url.endsWith("/api/v1/rooms/rm_ctrl_1/languages")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({ ...BASE_ROOM, status: "IDLE", targetLangs: ["en-US", "ja-JP"] }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      return Promise.reject(new Error(`Unexpected fetch ${url}`));
    });

    render(<HostRoomControlPage />);

    expect(await screen.findByText("Product Launch")).toBeInTheDocument();
    expect(screen.getByTestId("room-status-badge")).toHaveTextContent("IDLE");
    expect(screen.getByTestId("host-mic-panel")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /kiểm tra micro/i })).toBeEnabled();
    expect(screen.getByTestId("live-transcript-feed")).toBeInTheDocument();
    expect(screen.queryByTestId("config-locked-badge")).not.toBeInTheDocument();

    // Config is editable while IDLE
    fireEvent.click(screen.getByRole("button", { name: "Japanese" }));
    fireEvent.click(screen.getByRole("button", { name: "Lưu ngôn ngữ đích" }));
    expect(await screen.findByRole("status")).toHaveTextContent(/ngôn ngữ đích/i);

    fireEvent.click(screen.getByRole("button", { name: /bắt đầu phiên/i }));
    await waitFor(() => {
      expect(screen.getByTestId("room-status-badge")).toHaveTextContent("ACTIVE");
    });

    // Config stays visible in the sidebar but freezes after START: badge shown, no save/edit controls
    expect(screen.getByTestId("config-locked-badge")).toHaveTextContent(/đã khóa/i);
    expect(screen.queryByRole("button", { name: "Lưu ngôn ngữ đích" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Japanese" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /đang khóa tải/i })).toBeDisabled();
  });

  it("opens the browser tab picker from the START click when Tab input is selected", async () => {
    const originalMediaDevices = navigator.mediaDevices;
    const originalAudioContext = globalThis.AudioContext;
    let resolveStart: ((response: Response) => void) | null = null;
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/rooms/rm_ctrl_1/state")) {
        return new Promise<Response>((resolve) => {
          resolveStart = resolve;
        });
      }
      return Promise.resolve(
        new Response(JSON.stringify(BASE_ROOM), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );
    });
    const getDisplayMedia = vi.fn(() => new Promise<MediaStream>(() => undefined));
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getDisplayMedia },
    });
    globalThis.AudioContext = class {} as unknown as typeof AudioContext;

    try {
      render(<HostRoomControlPage />);
      expect(await screen.findByText("Product Launch")).toBeInTheDocument();

      fireEvent.click(screen.getByRole("button", { name: /Tab trình duyệt/i }));
      fireEvent.click(screen.getByRole("button", { name: /bắt đầu phiên/i }));

      // Requested before the START API call resolves, i.e. still inside the click gesture.
      expect(getDisplayMedia).toHaveBeenCalledTimes(1);
      expect(resolveStart).not.toBeNull();

      resolveStart!(
        new Response(JSON.stringify({ ...BASE_ROOM, status: "ACTIVE" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );
      await waitFor(() => {
        expect(screen.getByTestId("room-status-badge")).toHaveTextContent("ACTIVE");
      });
    } finally {
      Object.defineProperty(navigator, "mediaDevices", {
        configurable: true,
        value: originalMediaDevices,
      });
      globalThis.AudioContext = originalAudioContext;
    }
  });

  it("renders live SOURCE_TRANSCRIPT partial and final segments in Source pane", async () => {
    const originalMediaDevices = navigator.mediaDevices;
    const originalAudioContext = globalThis.AudioContext;
    const originalWorkletNode = globalThis.AudioWorkletNode;
    const originalWebSocket = globalThis.WebSocket;

    let activeSocket: {
      readyState: number;
      onopen: (() => void) | null;
      onmessage: ((ev: MessageEvent) => void) | null;
      onclose: ((ev: CloseEvent) => void) | null;
      send: ReturnType<typeof vi.fn>;
      close: ReturnType<typeof vi.fn>;
    } | null = null;

    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/transcripts")) {
        return Promise.resolve(
          new Response(JSON.stringify({ roomId: "rm_ctrl_1", lang: "en-US", segments: [] }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      }
      return Promise.resolve(
        new Response(JSON.stringify({ ...BASE_ROOM, status: "ACTIVE" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );
    });

    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        getUserMedia: vi.fn().mockResolvedValue({
          getTracks: () => [{ stop: vi.fn() }],
        }),
      },
    });
    globalThis.AudioContext = class {
      state = "running";
      destination = {};
      audioWorklet = { addModule: vi.fn().mockResolvedValue(undefined) };
      createMediaStreamSource = vi.fn(() => ({ connect: vi.fn() }));
      createGain = vi.fn(() => ({ gain: { value: 0 }, connect: vi.fn() }));
      close = vi.fn().mockResolvedValue(undefined);
    } as unknown as typeof AudioContext;
    globalThis.AudioWorkletNode = class {
      port = { onmessage: null };
      connect = vi.fn();
      disconnect = vi.fn();
    } as unknown as typeof AudioWorkletNode;
    globalThis.WebSocket = vi.fn().mockImplementation(() => {
      activeSocket = {
        readyState: 1,
        onopen: null,
        onmessage: null,
        onclose: null,
        send: vi.fn(),
        close: vi.fn(),
      };
      return activeSocket;
    }) as unknown as typeof WebSocket;

    render(<HostRoomControlPage />);
    expect(await screen.findByText("Product Launch")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Bật Micro/i }));

    await waitFor(() => {
      expect(activeSocket).not.toBeNull();
    });
    act(() => {
      activeSocket!.onopen?.();
      activeSocket!.onmessage?.({
        data: JSON.stringify({
          event: "SOURCE_TRANSCRIPT",
          segmentId: "seg-live-1",
          seqStart: 1,
          seqEnd: 2,
          isFinal: false,
          sourceLang: "vi-VN",
          text: "Xin chào",
          ts: 1700000001000,
        }),
      } as MessageEvent);
    });

    expect(await screen.findByText("Xin chào")).toBeInTheDocument();
    expect(screen.getByText("Đang dịch...")).toBeInTheDocument();

    act(() => {
      activeSocket!.onmessage?.({
        data: JSON.stringify({
          event: "SOURCE_TRANSCRIPT",
          segmentId: "seg-live-1",
          seqStart: 1,
          seqEnd: 3,
          isFinal: true,
          sourceLang: "vi-VN",
          text: "Xin chào mọi người",
          startTimeMs: 3909000,
          endTimeMs: 3911500,
          ts: 1700000002000,
        }),
      } as MessageEvent);
    });

    expect(await screen.findByText("Xin chào mọi người")).toBeInTheDocument();
    expect(screen.queryByText("Xin chào")).not.toBeInTheDocument();
    // Session-relative time from the server, never the wall-clock `ts`.
    expect(screen.getAllByText(/1:05:09/).length).toBeGreaterThan(0);
    const wallClock = new Date(1700000002000).toLocaleTimeString("vi-VN", {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
    expect(screen.queryByText(new RegExp(wallClock))).not.toBeInTheDocument();

    act(() => {
      activeSocket!.onmessage?.({
        data: JSON.stringify({
          event: "SUBTITLE_SEGMENT",
          roomId: "rm_ctrl_1",
          segmentId: "seg-live-1",
          seqStart: 1,
          seqEnd: 3,
          isFinal: true,
          sourceLang: "vi-VN",
          sourceText: "Xin chào mọi người",
          targetLang: "en-US",
          translatedText: "Hello everyone",
          ttsAudioUrl: null,
          ts: 1700000002000,
        }),
      } as MessageEvent);
    });

    expect(await screen.findByText("Hello everyone")).toBeInTheDocument();
    expect(screen.queryByText("Đang dịch...")).not.toBeInTheDocument();
    expect(screen.getAllByText("Xin chào mọi người")).toHaveLength(1);

    act(() => {
      activeSocket!.onmessage?.({
        data: JSON.stringify({
          event: "BILLING_TICK",
          totalCredits: 325.5,
          buckets: { promo: 0, plan: 25.5, topup: 300 },
          sessionCreditsUsed: 4.5,
          burnRatePerMinCredits: 12.0,
          estimatedRemainingMinutes: 27.1,
          warningLevel: "NONE",
        }),
      } as MessageEvent);
    });

    const meter = await screen.findByTestId("live-billing-meter");
    expect(meter).toHaveTextContent("325,5 Cr");
    expect(meter).toHaveTextContent("4,5 Cr");
    expect(meter).toHaveTextContent("~27.1m");

    // Zero burn rate sends estimatedRemainingMinutes: null -> hide misleading ~0.0m
    act(() => {
      activeSocket!.onmessage?.({
        data: JSON.stringify({
          event: "BILLING_TICK",
          totalCredits: 325.5,
          buckets: { promo: 0, plan: 25.5, topup: 300 },
          sessionCreditsUsed: 4.5,
          burnRatePerMinCredits: 0,
          estimatedRemainingMinutes: null,
          warningLevel: "NONE",
        }),
      } as MessageEvent);
    });
    expect(meter).not.toHaveTextContent("~0.0m");
    expect(meter).not.toHaveTextContent("~27.1m");

    // < 5m warning triggers banner & Quick Top-up modal
    act(() => {
      activeSocket!.onmessage?.({
        data: JSON.stringify({
          event: "BILLING_TICK",
          totalCredits: 20.0,
          buckets: { promo: 0, plan: 20.0, topup: 0 },
          sessionCreditsUsed: 10.0,
          burnRatePerMinCredits: 10.0,
          estimatedRemainingMinutes: 2.0,
          warningLevel: "LOW_BALANCE_WARNING",
        }),
      } as MessageEvent);
    });
    expect(await screen.findByTestId("low-balance-banner")).toBeInTheDocument();
    expect(await screen.findByText("Nạp nhanh Credit ngay trong phiên")).toBeInTheDocument();

    // GRACEFUL_DEGRADATION banner
    act(() => {
      activeSocket!.onmessage?.({
        data: JSON.stringify({
          event: "GRACEFUL_DEGRADATION",
          reason: "LOW_BALANCE",
          message: "Credit balance below 1 minute. TTS audio paused.",
        }),
      } as MessageEvent);
    });
    expect(await screen.findByTestId("graceful-degradation-banner")).toHaveTextContent(
      "Số dư Credit dưới 1 phút. Hệ thống tự động tạm tắt giọng nói TTS và giữ phụ đề văn bản."
    );

    // QUOTA_EXHAUSTED banner & room state -> ENDED
    act(() => {
      activeSocket!.onmessage?.({
        data: JSON.stringify({
          event: "QUOTA_EXHAUSTED",
          reason: "ZERO_CREDITS",
          message: "Credit balance exhausted.",
        }),
      } as MessageEvent);
    });
    expect(await screen.findByTestId("quota-exhausted-banner")).toHaveTextContent(
      "Số dư Credit đã hết (0.00 Cr). Phòng họp đã được đóng an toàn."
    );
    expect(screen.getByRole("link", { name: "Xem biên bản và tải xuống" })).toHaveAttribute(
      "href",
      "/dashboard/rooms/rm_ctrl_1/history"
    );

    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: originalMediaDevices,
    });
    globalThis.AudioContext = originalAudioContext;
    globalThis.AudioWorkletNode = originalWorkletNode;
    globalThis.WebSocket = originalWebSocket;
  });

  it("renders English copy when locale switches to en", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/wallets/me")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              totalCredits: "100.00",
              promoCredits: "0.00",
              planCredits: "100.00",
              topupCredits: "0.00",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      if (url.includes("/transcripts")) {
        return Promise.resolve(
          new Response(JSON.stringify({ roomId: "rm_ctrl_1", segments: [] }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      }
      return Promise.resolve(
        new Response(JSON.stringify(BASE_ROOM), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );
    });

    setCurrentLocale("en");
    render(
      <I18nProvider>
        <HostRoomControlPage />
      </I18nProvider>
    );

    expect(await screen.findByText("Product Launch")).toBeInTheDocument();

    expect(screen.getByRole("button", { name: "Start Session (START)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "End room" })).toBeInTheDocument();
  });

  it("ticks the elapsed timer every second while ACTIVE and stops when PAUSED", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/rooms/rm_ctrl_1") && (!init?.method || init.method === "GET")) {
        return Promise.resolve(
          new Response(JSON.stringify(BASE_ROOM), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      }
      if (url.endsWith("/api/v1/rooms/rm_ctrl_1/state")) {
        const body = JSON.parse(String(init?.body ?? "{}")) as { action?: string };
        const nextStatus = body.action === "PAUSE" ? "PAUSED" : "ACTIVE";
        return Promise.resolve(
          new Response(
            JSON.stringify({
              ...BASE_ROOM,
              status: nextStatus,
              totalDurationSec: nextStatus === "PAUSED" ? 3 : 0,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      if (url.endsWith("/api/v1/wallets/me")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              totalCredits: "100.00",
              promoCredits: "0.00",
              planCredits: "100.00",
              topupCredits: "0.00",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      if (url.includes("/transcripts")) {
        return Promise.resolve(
          new Response(JSON.stringify({ roomId: "rm_ctrl_1", segments: [] }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      }
      return Promise.reject(new Error(`Unexpected fetch ${url}`));
    });

    render(<HostRoomControlPage />);
    expect(await screen.findByText("Product Launch")).toBeInTheDocument();
    expect(screen.getByTestId("room-elapsed-timer")).toHaveTextContent("00:00");

    vi.useFakeTimers();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /bắt đầu phiên/i }));
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(screen.getByTestId("room-status-badge")).toHaveTextContent("ACTIVE");

    act(() => {
      vi.advanceTimersByTime(3000);
    });
    expect(screen.getByTestId("room-elapsed-timer")).toHaveTextContent("00:03");

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /tạm dừng/i }));
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(screen.getByTestId("room-status-badge")).toHaveTextContent("PAUSED");

    act(() => {
      vi.advanceTimersByTime(3000);
    });
    expect(screen.getByTestId("room-elapsed-timer")).toHaveTextContent("00:03");
  });

  it("never lets a late partial SOURCE_TRANSCRIPT or SUBTITLE_SEGMENT overwrite a Final segment", async () => {
    const originalWs = globalThis.WebSocket;
    let activeSocket: {
      readyState: number;
      binaryType: string;
      onopen: (() => void) | null;
      onmessage: ((event: MessageEvent) => void) | null;
      onerror: (() => void) | null;
      onclose: ((event: CloseEvent) => void) | null;
      send: ReturnType<typeof vi.fn>;
      close: ReturnType<typeof vi.fn>;
    } | null = null;

    const sock = {
      readyState: 0,
      binaryType: "arraybuffer",
      onopen: null as (() => void) | null,
      onmessage: null as ((event: MessageEvent) => void) | null,
      onerror: null as (() => void) | null,
      onclose: null as ((event: CloseEvent) => void) | null,
      send: vi.fn(),
      close: vi.fn(),
    };
    activeSocket = sock;
    globalThis.WebSocket = vi.fn(() => sock) as unknown as typeof WebSocket;

    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/rooms/rm_ctrl_1")) {
        return Promise.resolve(
          new Response(JSON.stringify({ ...BASE_ROOM, status: "ACTIVE", targetLangs: ["en-US", "ja-JP"] }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      }
      if (url.endsWith("/api/v1/wallets/me")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              totalCredits: "100.00",
              promoCredits: "0.00",
              planCredits: "100.00",
              topupCredits: "0.00",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      if (url.includes("/transcripts")) {
        return Promise.resolve(
          new Response(JSON.stringify({ roomId: "rm_ctrl_1", segments: [] }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      }
      return Promise.reject(new Error(`Unexpected fetch ${url}`));
    });

    try {
      render(<HostRoomControlPage />);
      expect(await screen.findByText("Product Launch")).toBeInTheDocument();
      await waitFor(() => expect(activeSocket).not.toBeNull());

      act(() => {
        if (!activeSocket) {
          return;
        }
        activeSocket.readyState = 1;
        activeSocket.onopen?.();
        activeSocket.onmessage?.({
          data: JSON.stringify({
            event: "SUBTITLE_SEGMENT",
            roomId: "rm_ctrl_1",
            segmentId: "seg-1",
            seqStart: 1,
            seqEnd: 10,
            isFinal: true,
            sourceLang: "vi-VN",
            sourceText: "Xin chao tat ca",
            targetLang: "en-US",
            translatedText: "Hello everyone",
            ttsAudioUrl: null,
          }),
        } as MessageEvent);
        // Second language row is still Partial while en-US is already Final
        activeSocket.onmessage?.({
          data: JSON.stringify({
            event: "SUBTITLE_SEGMENT",
            roomId: "rm_ctrl_1",
            segmentId: "seg-1",
            seqStart: 1,
            seqEnd: 5,
            isFinal: false,
            sourceLang: "vi-VN",
            sourceText: "Xin chao tat ca",
            targetLang: "ja-JP",
            translatedText: "Konnichiwa",
            ttsAudioUrl: null,
          }),
        } as MessageEvent);
        // Late partial translation arrives after Final -> must be ignored
        activeSocket.onmessage?.({
          data: JSON.stringify({
            event: "SUBTITLE_SEGMENT",
            roomId: "rm_ctrl_1",
            segmentId: "seg-1",
            seqStart: 1,
            seqEnd: 5,
            isFinal: false,
            sourceLang: "vi-VN",
            sourceText: "Xin chao",
            targetLang: "en-US",
            translatedText: "Hello",
            ttsAudioUrl: null,
          }),
        } as MessageEvent);
        // Late partial source transcript arrives after Final -> must not overwrite en-US or ja-JP
        activeSocket.onmessage?.({
          data: JSON.stringify({
            event: "SOURCE_TRANSCRIPT",
            segmentId: "seg-1",
            seqStart: 1,
            seqEnd: 5,
            isFinal: false,
            sourceLang: "vi-VN",
            text: "Xin chao cu",
          }),
        } as MessageEvent);
      });

      expect(screen.getByText("Hello everyone")).toBeInTheDocument();
      expect(screen.getByText("Xin chao tat ca")).toBeInTheDocument();
      expect(screen.queryByText("Hello")).not.toBeInTheDocument();
      expect(screen.queryByText("Xin chao cu")).not.toBeInTheDocument();
    } finally {
      globalThis.WebSocket = originalWs;
    }
  });

  it("does not downgrade Final SOURCE_TRANSCRIPT when late Partial arrives before SUBTITLE_SEGMENT", async () => {
    const originalWs = globalThis.WebSocket;
    const sock = {
      readyState: 0,
      binaryType: "arraybuffer",
      onopen: null as (() => void) | null,
      onmessage: null as ((event: MessageEvent) => void) | null,
      onerror: null as (() => void) | null,
      onclose: null as ((event: CloseEvent) => void) | null,
      send: vi.fn(),
      close: vi.fn(),
    };
    globalThis.WebSocket = vi.fn(() => sock) as unknown as typeof WebSocket;

    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/rooms/rm_ctrl_1")) {
        return Promise.resolve(
          new Response(JSON.stringify({ ...BASE_ROOM, status: "ACTIVE", targetLangs: ["en-US"] }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      }
      if (url.endsWith("/api/v1/wallets/me")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              totalCredits: "100.00",
              promoCredits: "0.00",
              planCredits: "100.00",
              topupCredits: "0.00",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      if (url.includes("/transcripts")) {
        return Promise.resolve(
          new Response(JSON.stringify({ roomId: "rm_ctrl_1", segments: [] }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      }
      return Promise.reject(new Error(`Unexpected fetch ${url}`));
    });

    try {
      render(<HostRoomControlPage />);
      expect(await screen.findByText("Product Launch")).toBeInTheDocument();
      await waitFor(() => expect(sock.onopen).not.toBeNull());

      act(() => {
        sock.readyState = 1;
        sock.onopen?.();
        // Final SOURCE_TRANSCRIPT arrives BEFORE any SUBTITLE_SEGMENT for seg-src-first
        sock.onmessage?.({
          data: JSON.stringify({
            event: "SOURCE_TRANSCRIPT",
            segmentId: "seg-src-first",
            seqStart: 1,
            seqEnd: 4,
            isFinal: true,
            sourceLang: "vi-VN",
            text: "Chào mừng quý vị",
          }),
        } as MessageEvent);
        // Late partial SOURCE_TRANSCRIPT must not overwrite or downgrade it
        sock.onmessage?.({
          data: JSON.stringify({
            event: "SOURCE_TRANSCRIPT",
            segmentId: "seg-src-first",
            seqStart: 1,
            seqEnd: 2,
            isFinal: false,
            sourceLang: "vi-VN",
            text: "Chào mừng",
          }),
        } as MessageEvent);
      });

      expect(screen.getByText("Chào mừng quý vị")).toBeInTheDocument();
      expect(screen.queryByText("Chào mừng")).not.toBeInTheDocument();
    } finally {
      globalThis.WebSocket = originalWs;
    }
  });

  it("pauses the room when Host clicks Pause Room inside the OFFLINE ingest notice", async () => {
    vi.useFakeTimers();
    const originalWs = globalThis.WebSocket;
    const ingestSockets: Array<{
      readyState: number;
      binaryType: string;
      onopen: (() => void) | null;
      onmessage: ((event: MessageEvent) => void) | null;
      onerror: (() => void) | null;
      onclose: ((event: CloseEvent) => void) | null;
      send: ReturnType<typeof vi.fn>;
      close: ReturnType<typeof vi.fn>;
    }> = [];
    globalThis.WebSocket = vi.fn((url: string) => {
      const sock = {
        readyState: 0,
        binaryType: "arraybuffer",
        onopen: null as (() => void) | null,
        onmessage: null as ((event: MessageEvent) => void) | null,
        onerror: null as (() => void) | null,
        onclose: null as ((event: CloseEvent) => void) | null,
        send: vi.fn(),
        close: vi.fn(),
      };
      if (String(url).includes("/ingest")) {
        ingestSockets.push(sock);
      }
      return sock as unknown as WebSocket;
    }) as unknown as typeof WebSocket;

    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/rooms/rm_ctrl_1")) {
        return Promise.resolve(
          new Response(JSON.stringify({ ...BASE_ROOM, status: "ACTIVE" }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      }
      if (url.endsWith("/api/v1/rooms/rm_ctrl_1/state") && init?.method === "POST") {
        return Promise.resolve(
          new Response(JSON.stringify({ ...BASE_ROOM, status: "PAUSED" }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      }
      if (url.endsWith("/api/v1/wallets/me")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              totalCredits: "100.00",
              promoCredits: "0.00",
              planCredits: "100.00",
              topupCredits: "0.00",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      if (url.includes("/transcripts")) {
        return Promise.resolve(
          new Response(JSON.stringify({ roomId: "rm_ctrl_1", segments: [] }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      }
      return Promise.reject(new Error(`Unexpected fetch ${url}`));
    });

    try {
      render(<HostRoomControlPage />);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      expect(screen.getByText("Product Launch")).toBeInTheDocument();

      for (let i = 0; i < 6; i += 1) {
        const current = ingestSockets[ingestSockets.length - 1];
        act(() => {
          current.readyState = 3;
          current.onclose?.({ code: 1006, reason: "Drop" } as CloseEvent);
        });
        if (i < 5) {
          await act(async () => {
            await vi.advanceTimersByTimeAsync(i === 0 ? 0 : 5000);
          });
        }
      }

      const pauseBtn = screen.getByTestId("pause-room-offline-btn");
      await act(async () => {
        fireEvent.click(pauseBtn);
        await vi.advanceTimersByTimeAsync(0);
      });

      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/v1/rooms/rm_ctrl_1/state"),
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({ action: "PAUSE" }),
        })
      );
    } finally {
      vi.useRealTimers();
      globalThis.WebSocket = originalWs;
    }
  });

  it("re-reads the room when the ingest socket closes with 4409", async () => {
    vi.useFakeTimers();
    const originalWs = globalThis.WebSocket;
    const ingestSockets: Array<{
      readyState: number;
      binaryType: string;
      onopen: (() => void) | null;
      onmessage: ((event: MessageEvent) => void) | null;
      onerror: (() => void) | null;
      onclose: ((event: CloseEvent) => void) | null;
      send: ReturnType<typeof vi.fn>;
      close: ReturnType<typeof vi.fn>;
    }> = [];
    globalThis.WebSocket = vi.fn((url: string) => {
      const sock = {
        readyState: 0,
        binaryType: "arraybuffer",
        onopen: null as (() => void) | null,
        onmessage: null as ((event: MessageEvent) => void) | null,
        onerror: null as (() => void) | null,
        onclose: null as ((event: CloseEvent) => void) | null,
        send: vi.fn(),
        close: vi.fn(),
      };
      if (String(url).includes("/ingest")) {
        ingestSockets.push(sock);
      }
      return sock as unknown as WebSocket;
    }) as unknown as typeof WebSocket;

    let roomReads = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/rooms/rm_ctrl_1")) {
        roomReads += 1;
        // Paused from another device after this page loaded.
        const status = roomReads === 1 ? "ACTIVE" : "PAUSED";
        return Promise.resolve(
          new Response(JSON.stringify({ ...BASE_ROOM, status }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      }
      if (url.endsWith("/api/v1/wallets/me")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              totalCredits: "100.00",
              promoCredits: "0.00",
              planCredits: "100.00",
              topupCredits: "0.00",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      if (url.includes("/transcripts")) {
        return Promise.resolve(
          new Response(JSON.stringify({ roomId: "rm_ctrl_1", segments: [] }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      }
      return Promise.reject(new Error(`Unexpected fetch ${url}`));
    });

    try {
      render(<HostRoomControlPage />);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      expect(roomReads).toBe(1);

      await act(async () => {
        const sock = ingestSockets[0];
        sock.readyState = 3;
        sock.onclose?.({ code: 4409, reason: "Room not active" } as CloseEvent);
        await vi.advanceTimersByTimeAsync(0);
      });

      expect(roomReads).toBe(2);
      expect(ingestSockets).toHaveLength(1);
    } finally {
      vi.useRealTimers();
      globalThis.WebSocket = originalWs;
    }
  });
});
