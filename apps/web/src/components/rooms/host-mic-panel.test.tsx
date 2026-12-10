import React from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { HostMicPanel, type HostMicPanelHandle } from "./host-mic-panel";
import { clearAuthSession, saveAuthSession } from "@/lib/auth-storage";

function seedHostAuthSession(): void {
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
}

class MockIdleWebSocket {
  readyState = 1;
  close = vi.fn(() => {
    this.readyState = 3;
  });
  send = vi.fn();
  onopen: (() => void) | null = null;
  onmessage: ((e: MessageEvent) => void) | null = null;
  onerror: ((e: Event) => void) | null = null;
  onclose: ((e: CloseEvent) => void) | null = null;
}

describe("HostMicPanel", () => {
  it("renders Lobby Mic Check mode in IDLE state with disabled WS ingest", () => {
    render(<HostMicPanel roomId="rm_1" roomStatus="IDLE" />);

    expect(screen.getByTestId("host-mic-panel")).toBeInTheDocument();
    expect(screen.getByText(/Lobby Mic Check cục bộ \(0 Cr\)/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Kiểm tra Micro \(0 Cr\)/i })).toBeEnabled();
    expect(screen.getByTestId("vad-indicator")).toHaveTextContent("Micro tắt");
    expect(screen.getByTestId("ws-ingest-state")).toHaveTextContent("DISCONNECTED");
    expect(screen.getByTestId("ring-buffer-count")).toHaveTextContent("0 / 1800 frames");
  });

  it("disables microphone button when room has ENDED", () => {
    render(<HostMicPanel roomId="rm_1" roomStatus="ENDED" />);
    expect(screen.getByRole("button", { name: /Bật Micro/i })).toBeDisabled();
  });

  it("shows a clear error message when browser does not expose getUserMedia", async () => {
    const originalMediaDevices = navigator.mediaDevices;
    const originalWebSocket = globalThis.WebSocket;
    seedHostAuthSession();
    globalThis.WebSocket = MockIdleWebSocket as unknown as typeof WebSocket;
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: undefined,
    });

    try {
      render(<HostMicPanel roomId="rm_1" roomStatus="ACTIVE" />);
      fireEvent.click(screen.getByRole("button", { name: /Bật Micro/i }));

      await waitFor(() => {
        expect(screen.getByRole("alert")).toHaveTextContent(/không hỗ trợ thu âm/i);
      });
    } finally {
      Object.defineProperty(navigator, "mediaDevices", {
        configurable: true,
        value: originalMediaDevices,
      });
      globalThis.WebSocket = originalWebSocket;
      clearAuthSession();
      vi.restoreAllMocks();
    }
  });

  it("renders compact toolbar variant for top control bar", () => {
    render(<HostMicPanel roomId="rm_1" roomStatus="IDLE" variant="toolbar" />);
    expect(screen.getByTestId("host-mic-panel")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Kiểm tra Micro \(0 Cr\)/i })).toBeEnabled();
    expect(screen.getByRole("button", { name: /Tab trình duyệt/i })).toBeEnabled();
    expect(screen.getByTestId("ws-ingest-state")).toHaveTextContent("DISCONNECTED");
    expect(screen.getByTestId("ring-buffer-count")).toHaveTextContent("0/1800");
  });

  it("renders compact sidebar variant without the full card chrome", () => {
    render(<HostMicPanel roomId="rm_1" roomStatus="IDLE" variant="sidebar" />);
    expect(screen.getByTestId("host-mic-panel")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Kiểm tra Micro \(0 Cr\)/i })).toBeEnabled();
    expect(screen.getByRole("button", { name: /Tab trình duyệt/i })).toBeEnabled();
    expect(screen.getByTestId("vad-indicator")).toBeInTheDocument();
    expect(screen.queryByText(/Thu âm Microphone & Luồng WebSocket/i)).not.toBeInTheDocument();
  });

  it("shows error when tab source has no audio track from getDisplayMedia", async () => {
    const originalMediaDevices = navigator.mediaDevices;
    const originalAudioContext = globalThis.AudioContext;
    const originalWebSocket = globalThis.WebSocket;
    const stopVideo = vi.fn();
    const fakeStream = {
      getVideoTracks: () => [{ stop: stopVideo }],
      getAudioTracks: () => [],
      getTracks: () => [{ stop: stopVideo }],
    } as unknown as MediaStream;

    seedHostAuthSession();
    globalThis.WebSocket = MockIdleWebSocket as unknown as typeof WebSocket;
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        getDisplayMedia: vi.fn().mockResolvedValue(fakeStream),
      },
    });
    globalThis.AudioContext = class {} as unknown as typeof AudioContext;

    try {
      render(<HostMicPanel roomId="rm_1" roomStatus="ACTIVE" variant="toolbar" />);
      fireEvent.click(screen.getByRole("button", { name: /Tab trình duyệt/i }));
      fireEvent.click(screen.getByRole("button", { name: /Thu âm Tab/i }));

      await waitFor(() => {
        expect(screen.getByRole("alert")).toHaveTextContent(/Share tab audio/i);
      });
      expect(stopVideo).toHaveBeenCalled();
    } finally {
      Object.defineProperty(navigator, "mediaDevices", {
        configurable: true,
        value: originalMediaDevices,
      });
      globalThis.AudioContext = originalAudioContext;
      globalThis.WebSocket = originalWebSocket;
      clearAuthSession();
      vi.restoreAllMocks();
    }
  });

  it("captures tab audio via getDisplayMedia and stops on audioTrack.onended", async () => {
    const originalMediaDevices = navigator.mediaDevices;
    const originalAudioContext = globalThis.AudioContext;
    const originalWorkletNode = globalThis.AudioWorkletNode;
    const originalMediaStream = globalThis.MediaStream;

    const stopVideo = vi.fn();
    const stopAudio = vi.fn();
    const audioTrack: { stop: () => void; onended: (() => void) | null } = {
      stop: stopAudio,
      onended: null,
    };
    const fakeDisplayStream = {
      getVideoTracks: () => [{ stop: stopVideo }],
      getAudioTracks: () => [audioTrack],
      getTracks: () => [{ stop: stopVideo }, audioTrack],
    } as unknown as MediaStream;

    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        getDisplayMedia: vi.fn().mockResolvedValue(fakeDisplayStream),
      },
    });
    globalThis.MediaStream = class {
      private tracks: unknown[];
      constructor(tracks?: unknown[]) {
        this.tracks = tracks ?? [];
      }
      getTracks() {
        return this.tracks;
      }
    } as unknown as typeof MediaStream;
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

    render(<HostMicPanel roomId="rm_1" roomStatus="IDLE" variant="toolbar" />);
    fireEvent.click(screen.getByRole("button", { name: /Tab trình duyệt/i }));
    fireEvent.click(screen.getByRole("button", { name: /Thử âm Tab/i }));

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Dừng Tab/i })).toBeInTheDocument();
    });
    expect(stopVideo).toHaveBeenCalledTimes(1);
    expect(typeof audioTrack.onended).toBe("function");

    // Browser "Stop sharing" button fires track.onended -> stops capture cleanly
    audioTrack.onended?.();
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Thử âm Tab/i })).toBeInTheDocument();
    });

    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: originalMediaDevices,
    });
    globalThis.AudioContext = originalAudioContext;
    globalThis.AudioWorkletNode = originalWorkletNode;
    globalThis.MediaStream = originalMediaStream;
    vi.restoreAllMocks();
  });

  it("startCapture() handle requests the microphone by default", () => {
    const originalMediaDevices = navigator.mediaDevices;
    const originalAudioContext = globalThis.AudioContext;
    const getUserMedia = vi.fn(() => new Promise<MediaStream>(() => undefined));
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia },
    });
    globalThis.AudioContext = class {} as unknown as typeof AudioContext;
    try {
      const ref = React.createRef<HostMicPanelHandle>();
      render(<HostMicPanel ref={ref} roomId="rm_1" roomStatus="IDLE" variant="toolbar" />);

      act(() => {
        ref.current?.startCapture();
      });
      expect(getUserMedia).toHaveBeenCalledTimes(1);
    } finally {
      Object.defineProperty(navigator, "mediaDevices", {
        configurable: true,
        value: originalMediaDevices,
      });
      globalThis.AudioContext = originalAudioContext;
    }
  });

  it("startCapture() opens the tab picker synchronously and never re-prompts while capturing", async () => {
    const originalMediaDevices = navigator.mediaDevices;
    const originalAudioContext = globalThis.AudioContext;
    const originalWorkletNode = globalThis.AudioWorkletNode;
    const originalMediaStream = globalThis.MediaStream;
    const audioTrack = { stop: vi.fn(), onended: null as (() => void) | null };
    const fakeDisplayStream = {
      getVideoTracks: () => [{ stop: vi.fn() }],
      getAudioTracks: () => [audioTrack],
      getTracks: () => [audioTrack],
    } as unknown as MediaStream;
    const getDisplayMedia = vi.fn().mockResolvedValue(fakeDisplayStream);
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getDisplayMedia },
    });
    globalThis.MediaStream = class {
      private tracks: unknown[];
      constructor(tracks?: unknown[]) {
        this.tracks = tracks ?? [];
      }
      getTracks() {
        return this.tracks;
      }
    } as unknown as typeof MediaStream;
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
    try {
      const ref = React.createRef<HostMicPanelHandle>();
      render(<HostMicPanel ref={ref} roomId="rm_1" roomStatus="IDLE" variant="toolbar" />);
      fireEvent.click(screen.getByRole("button", { name: /Tab trình duyệt/i }));

      act(() => {
        ref.current?.startCapture();
      });
      // Called synchronously, i.e. still inside the caller's click gesture.
      expect(getDisplayMedia).toHaveBeenCalledTimes(1);
      expect(getDisplayMedia).toHaveBeenCalledWith({ video: true, audio: true });

      await waitFor(() => {
        expect(screen.getByRole("button", { name: /Dừng Tab/i })).toBeInTheDocument();
      });
      // RESUME while capture is still running must not open the picker again.
      act(() => {
        ref.current?.startCapture();
      });
      expect(getDisplayMedia).toHaveBeenCalledTimes(1);
    } finally {
      Object.defineProperty(navigator, "mediaDevices", {
        configurable: true,
        value: originalMediaDevices,
      });
      globalThis.AudioContext = originalAudioContext;
      globalThis.AudioWorkletNode = originalWorkletNode;
      globalThis.MediaStream = originalMediaStream;
    }
  });

  it("auto-connects WS immediately when roomStatus is ACTIVE and disconnects on PAUSED", async () => {
    const originalWebSocket = globalThis.WebSocket;
    const sockets: Array<{ close: ReturnType<typeof vi.fn>; readyState: number }> = [];
    class MockWS {
      readyState = 1;
      close = vi.fn(() => {
        this.readyState = 3;
      });
      send = vi.fn();
      onopen: (() => void) | null = null;
      onmessage: ((e: MessageEvent) => void) | null = null;
      onerror: (() => void) | null = null;
      onclose: ((e: CloseEvent) => void) | null = null;
      constructor() {
        sockets.push(this);
      }
    }
    globalThis.WebSocket = MockWS as unknown as typeof WebSocket;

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

    const { rerender } = render(<HostMicPanel roomId="rm_auto" roomStatus="IDLE" variant="toolbar" />);
    expect(sockets).toHaveLength(0);

    rerender(<HostMicPanel roomId="rm_auto" roomStatus="ACTIVE" variant="toolbar" />);
    await waitFor(() => {
      expect(sockets).toHaveLength(1);
    });

    rerender(<HostMicPanel roomId="rm_auto" roomStatus="PAUSED" variant="toolbar" />);
    expect(sockets[0].close).toHaveBeenCalled();

    clearAuthSession();
    globalThis.WebSocket = originalWebSocket;
  });

  it("forwards GRACEFUL_DEGRADATION and QUOTA_EXHAUSTED callbacks to Host Studio", async () => {
    const originalWebSocket = globalThis.WebSocket;
    const onMessageHolder: { fn: ((e: MessageEvent) => void) | null } = { fn: null };
    class MockWS {
      readyState = 1;
      close = vi.fn();
      send = vi.fn();
      onopen: (() => void) | null = null;
      set onmessage(fn: ((e: MessageEvent) => void) | null) {
        onMessageHolder.fn = fn;
      }
      get onmessage() {
        return onMessageHolder.fn;
      }
      onerror: ((e: Event) => void) | null = null;
      onclose: ((e: CloseEvent) => void) | null = null;
    }
    globalThis.WebSocket = MockWS as unknown as typeof WebSocket;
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

    const onGracefulDegradation = vi.fn();
    const onQuotaExhausted = vi.fn();
    render(
      <HostMicPanel
        roomId="rm_cb"
        roomStatus="ACTIVE"
        variant="toolbar"
        onGracefulDegradation={onGracefulDegradation}
        onQuotaExhausted={onQuotaExhausted}
      />
    );

    await waitFor(() => {
      expect(onMessageHolder.fn).not.toBeNull();
    });

    onMessageHolder.fn?.({
      data: JSON.stringify({
        event: "GRACEFUL_DEGRADATION",
        reason: "LOW_BALANCE",
        message: "TTS paused",
      }),
    } as MessageEvent);
    expect(onGracefulDegradation).toHaveBeenCalledWith(
      "Số dư Credit dưới 1 phút. Hệ thống tự động tạm tắt giọng nói TTS và giữ phụ đề văn bản."
    );

    onMessageHolder.fn?.({
      data: JSON.stringify({
        event: "QUOTA_EXHAUSTED",
        reason: "ZERO_CREDITS",
        message: "Out of credits",
      }),
    } as MessageEvent);
    expect(onQuotaExhausted).toHaveBeenCalledWith({
      reason: "ZERO_CREDITS",
      message: "Số dư Credit đã hết (0.00 Cr). Phòng họp đã được đóng an toàn.",
    });

    clearAuthSession();
    globalThis.WebSocket = originalWebSocket;
  });

  describe("ingest connection notice", () => {
    class ClosableWS {
      static instances: ClosableWS[] = [];
      readyState = 0;
      binaryType = "blob";
      close = vi.fn();
      send = vi.fn();
      onopen: (() => void) | null = null;
      onmessage: ((e: MessageEvent) => void) | null = null;
      onerror: (() => void) | null = null;
      onclose: ((e: CloseEvent) => void) | null = null;
      constructor() {
        ClosableWS.instances.push(this);
      }
      emitClose(code: number): void {
        this.readyState = 3;
        this.onclose?.({ code, reason: "" } as CloseEvent);
      }
    }
    const originalWebSocket = globalThis.WebSocket;

    function setup(): void {
      ClosableWS.instances = [];
      globalThis.WebSocket = ClosableWS as unknown as typeof WebSocket;
      seedHostAuthSession();
    }

    function teardown(): void {
      vi.useRealTimers();
      clearAuthSession();
      globalThis.WebSocket = originalWebSocket;
    }

    it("shows a reconnecting banner while the client retries", async () => {
      setup();
      try {
        render(<HostMicPanel roomId="rm_rc" roomStatus="ACTIVE" />);
        await waitFor(() => expect(ClosableWS.instances).toHaveLength(1));
        act(() => ClosableWS.instances[0].emitClose(1006));

        expect(await screen.findByRole("status")).toHaveTextContent(/Đang kết nối lại/i);
      } finally {
        teardown();
      }
    });

    it("offers 'Thử lại ngay' once OFFLINE and retries without waiting 15s", async () => {
      setup();
      try {
        render(<HostMicPanel roomId="rm_off" roomStatus="ACTIVE" variant="toolbar" />);
        await waitFor(() => expect(ClosableWS.instances).toHaveLength(1));
        vi.useFakeTimers();
        // The first drop plus 5 failed retries (1 immediate, 4 after 5s) reach OFFLINE.
        for (let attempt = 0; attempt < 6; attempt += 1) {
          const sockets = ClosableWS.instances.length;
          act(() => ClosableWS.instances[sockets - 1].emitClose(1006));
          if (attempt < 5) {
            await act(async () => {
              await vi.advanceTimersByTimeAsync(5_000);
            });
            expect(ClosableWS.instances).toHaveLength(sockets + 1);
          }
        }

        const notice = screen.getByRole("alertdialog", { name: /Mất kết nối âm thanh/i });
        expect(notice).toHaveTextContent(/mỗi 15 giây/i);
        const before = ClosableWS.instances.length;
        await act(async () => {
          fireEvent.click(screen.getByRole("button", { name: /Thử lại ngay/i }));
          await vi.advanceTimersByTimeAsync(0);
        });
        expect(ClosableWS.instances).toHaveLength(before + 1);
      } finally {
        teardown();
      }
    });

    it("replaces a client stuck in ERROR when the Host clicks 'Kết nối lại'", async () => {
      setup();
      try {
        render(<HostMicPanel roomId="rm_err" roomStatus="ACTIVE" />);
        await waitFor(() => expect(ClosableWS.instances).toHaveLength(1));
        act(() => ClosableWS.instances[0].emitClose(4410));

        fireEvent.click(await screen.findByRole("button", { name: /Kết nối lại/i }));

        await waitFor(() => expect(ClosableWS.instances).toHaveLength(2));
        expect(screen.queryByRole("alert")).not.toBeInTheDocument();
        expect(screen.getByTestId("ws-ingest-state")).toHaveTextContent("CONNECTING");
      } finally {
        teardown();
      }
    });
  });

  describe("i18n en rendering", () => {
    afterEach(() => {
      resetLocaleStoreForTests();
    });

    it("renders English toolbar labels when locale is en", () => {
      setCurrentLocale("en");
      render(
        <I18nProvider>
          <HostMicPanel roomId="rm_en" roomStatus="IDLE" variant="toolbar" />
        </I18nProvider>
      );

      expect(screen.getByRole("button", { name: "Mic Check (0 Cr)" })).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Browser Tab" })).toBeInTheDocument();
    });
  });

  it("stops microphone and shows error when mic track ends or AudioContext suspends", async () => {
    const originalMediaDevices = navigator.mediaDevices;
    const originalAudioContext = globalThis.AudioContext;
    const originalWorkletNode = globalThis.AudioWorkletNode;

    const micTrack: { stop: () => void; onended: (() => void) | null } = {
      stop: vi.fn(),
      onended: null,
    };
    const fakeMicStream = {
      getTracks: () => [micTrack],
    } as unknown as MediaStream;

    let latestCtx: {
      state: string;
      onstatechange: (() => void) | null;
      close: () => Promise<void>;
    } | null = null;

    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        getUserMedia: vi.fn().mockResolvedValue(fakeMicStream),
      },
    });
    const ctxMock = {
      state: "running",
      destination: {},
      audioWorklet: { addModule: vi.fn().mockResolvedValue(undefined) },
      onstatechange: null as (() => void) | null,
      createMediaStreamSource: vi.fn(() => ({ connect: vi.fn() })),
      createGain: vi.fn(() => ({ gain: { value: 0 }, connect: vi.fn() })),
      resume: vi.fn().mockResolvedValue(undefined),
      close: vi.fn().mockResolvedValue(undefined),
    };
    latestCtx = ctxMock;
    globalThis.AudioContext = vi.fn(() => ctxMock) as unknown as typeof AudioContext;
    globalThis.AudioWorkletNode = class {
      port = { onmessage: null };
      connect = vi.fn();
      disconnect = vi.fn();
    } as unknown as typeof AudioWorkletNode;

    try {
      render(<HostMicPanel roomId="rm_mic_drop" roomStatus="IDLE" variant="toolbar" />);
      fireEvent.click(screen.getByRole("button", { name: /Kiểm tra Micro/i }));

      await waitFor(() => {
        expect(screen.getByRole("button", { name: /Tắt Micro/i })).toBeInTheDocument();
      });

      // Simulate unplugged mic / revoked permission
      act(() => {
        micTrack.onended?.();
      });
      await waitFor(() => {
        expect(screen.getByRole("button", { name: /Kiểm tra Micro/i })).toBeInTheDocument();
      });
      expect(screen.getByRole("alert")).toHaveTextContent(/ngắt kết nối hoặc bị thu hồi quyền/i);

      // Restart mic and simulate unexpected AudioContext suspension
      fireEvent.click(screen.getByRole("button", { name: /Kiểm tra Micro/i }));
      await waitFor(() => {
        expect(screen.getByRole("button", { name: /Tắt Micro/i })).toBeInTheDocument();
      });
      act(() => {
        if (latestCtx) {
          latestCtx.state = "suspended";
          latestCtx.onstatechange?.();
        }
      });
      await waitFor(() => {
        expect(screen.getByRole("button", { name: /Kiểm tra Micro/i })).toBeInTheDocument();
      });
      expect(screen.getByRole("alert")).toHaveTextContent(/tạm dừng luồng thu âm/i);

      // Intentional stop detaches listeners and never triggers a disconnect alert
      ctxMock.state = "running";
      fireEvent.click(screen.getByRole("button", { name: /Kiểm tra Micro/i }));
      await waitFor(() => {
        expect(screen.getByRole("button", { name: /Tắt Micro/i })).toBeInTheDocument();
      });
      fireEvent.click(screen.getByRole("button", { name: /Tắt Micro/i }));
      await waitFor(() => {
        expect(screen.getByRole("button", { name: /Kiểm tra Micro/i })).toBeInTheDocument();
      });
      expect(micTrack.onended).toBeNull();
      expect(latestCtx?.onstatechange).toBeNull();
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    } finally {
      Object.defineProperty(navigator, "mediaDevices", {
        configurable: true,
        value: originalMediaDevices,
      });
      globalThis.AudioContext = originalAudioContext;
      globalThis.AudioWorkletNode = originalWorkletNode;
    }
  });

  it("shows permission error and does not start capture when getUserMedia rejects with NotAllowedError", async () => {
    const originalMediaDevices = navigator.mediaDevices;
    const permissionError = Object.assign(new Error("Permission denied"), { name: "NotAllowedError" });
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        getUserMedia: vi.fn().mockRejectedValue(permissionError),
      },
    });

    try {
      render(<HostMicPanel roomId="rm_mic_denied" roomStatus="IDLE" variant="toolbar" />);
      fireEvent.click(screen.getByRole("button", { name: /Kiểm tra Micro/i }));

      expect(await screen.findByRole("alert")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /Kiểm tra Micro/i })).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /Tắt Micro/i })).not.toBeInTheDocument();
    } finally {
      Object.defineProperty(navigator, "mediaDevices", {
        configurable: true,
        value: originalMediaDevices,
      });
    }
  });

  it("resumes AudioContext when it starts in suspended state", async () => {
    const originalMediaDevices = navigator.mediaDevices;
    const originalAudioContext = globalThis.AudioContext;
    const originalWorkletNode = globalThis.AudioWorkletNode;

    const fakeMicStream = {
      getTracks: () => [{ stop: vi.fn(), onended: null }],
    } as unknown as MediaStream;
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        getUserMedia: vi.fn().mockResolvedValue(fakeMicStream),
      },
    });

    const ctxMock = {
      state: "suspended",
      destination: {},
      audioWorklet: { addModule: vi.fn().mockResolvedValue(undefined) },
      onstatechange: null as (() => void) | null,
      createMediaStreamSource: vi.fn(() => ({ connect: vi.fn() })),
      createGain: vi.fn(() => ({ gain: { value: 0 }, connect: vi.fn() })),
      resume: vi.fn(async () => {
        ctxMock.state = "running";
      }),
      close: vi.fn().mockResolvedValue(undefined),
    };
    globalThis.AudioContext = vi.fn(() => ctxMock) as unknown as typeof AudioContext;
    globalThis.AudioWorkletNode = class {
      port = { onmessage: null };
      connect = vi.fn();
      disconnect = vi.fn();
    } as unknown as typeof AudioWorkletNode;

    try {
      render(<HostMicPanel roomId="rm_mic_resume" roomStatus="IDLE" variant="toolbar" />);
      fireEvent.click(screen.getByRole("button", { name: /Kiểm tra Micro/i }));

      await waitFor(() => {
        expect(ctxMock.resume).toHaveBeenCalledTimes(1);
        expect(screen.getByRole("button", { name: /Tắt Micro/i })).toBeInTheDocument();
      });
    } finally {
      Object.defineProperty(navigator, "mediaDevices", {
        configurable: true,
        value: originalMediaDevices,
      });
      globalThis.AudioContext = originalAudioContext;
      globalThis.AudioWorkletNode = originalWorkletNode;
    }
  });

  it("cleans up stream and AudioContext without creating AudioWorkletNode if unmounted during addModule", async () => {
    const originalMediaDevices = navigator.mediaDevices;
    const originalAudioContext = globalThis.AudioContext;
    const originalWorkletNode = globalThis.AudioWorkletNode;

    const micTrack = { stop: vi.fn(), onended: null };
    const fakeMicStream = {
      getTracks: () => [micTrack],
    } as unknown as MediaStream;
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        getUserMedia: vi.fn().mockResolvedValue(fakeMicStream),
      },
    });

    let resolveAddModule!: () => void;
    const addModulePromise = new Promise<void>((resolve) => {
      resolveAddModule = resolve;
    });

    const ctxMock = {
      state: "running",
      destination: {},
      audioWorklet: { addModule: vi.fn(() => addModulePromise) },
      onstatechange: null as (() => void) | null,
      createMediaStreamSource: vi.fn(() => ({ connect: vi.fn() })),
      createGain: vi.fn(() => ({ gain: { value: 0 }, connect: vi.fn() })),
      resume: vi.fn().mockResolvedValue(undefined),
      close: vi.fn().mockResolvedValue(undefined),
    };
    globalThis.AudioContext = vi.fn(() => ctxMock) as unknown as typeof AudioContext;
    const workletNodeSpy = vi.fn();
    globalThis.AudioWorkletNode = workletNodeSpy as unknown as typeof AudioWorkletNode;

    try {
      const { unmount } = render(
        <HostMicPanel roomId="rm_mic_unmount" roomStatus="IDLE" variant="toolbar" />
      );
      fireEvent.click(screen.getByRole("button", { name: /Kiểm tra Micro/i }));

      await waitFor(() => {
        expect(ctxMock.audioWorklet.addModule).toHaveBeenCalledTimes(1);
      });

      unmount();
      resolveAddModule();
      await Promise.resolve();

      expect(micTrack.stop).toHaveBeenCalled();
      expect(ctxMock.close).toHaveBeenCalled();
      expect(workletNodeSpy).not.toHaveBeenCalled();
    } finally {
      Object.defineProperty(navigator, "mediaDevices", {
        configurable: true,
        value: originalMediaDevices,
      });
      globalThis.AudioContext = originalAudioContext;
      globalThis.AudioWorkletNode = originalWorkletNode;
    }
  });

  it("shows buffer progress and Pause Room action when OFFLINE, handling both success and network error", async () => {
    vi.useFakeTimers();
    seedHostAuthSession();
    const originalWs = globalThis.WebSocket;
    const sockets: Array<{
      readyState: number;
      binaryType: string;
      onopen: (() => void) | null;
      onmessage: ((event: MessageEvent) => void) | null;
      onerror: (() => void) | null;
      onclose: ((event: CloseEvent) => void) | null;
      send: ReturnType<typeof vi.fn>;
      close: ReturnType<typeof vi.fn>;
    }> = [];
    globalThis.WebSocket = vi.fn(() => {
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
      sockets.push(sock);
      return sock as unknown as WebSocket;
    }) as unknown as typeof WebSocket;

    const onPauseRoom = vi
      .fn()
      .mockRejectedValueOnce(new Error("Mạng lỗi khi tạm dừng"))
      .mockResolvedValueOnce(undefined);

    try {
      render(
        <HostMicPanel
          roomId="rm_offline_pause"
          roomStatus="ACTIVE"
          variant="sidebar"
          onPauseRoom={onPauseRoom}
        />
      );
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });

      // Drive first drop + 5 failed retries (6 closes total) to reach OFFLINE
      for (let i = 0; i < 6; i += 1) {
        const current = sockets[sockets.length - 1];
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

      expect(screen.getByTestId("ingest-buffer-progress")).toBeInTheDocument();
      const pauseBtn = screen.getByTestId("pause-room-offline-btn");
      expect(pauseBtn).toBeInTheDocument();

      // First click rejects -> inline error rendered
      await act(async () => {
        fireEvent.click(pauseBtn);
      });
      expect(screen.getByTestId("pause-room-error")).toHaveTextContent(
        "Không thể tạm dừng phòng. Kiểm tra mạng và thử lại."
      );

      // Second click resolves -> error clears
      await act(async () => {
        fireEvent.click(pauseBtn);
      });
      expect(onPauseRoom).toHaveBeenCalledTimes(2);
      expect(screen.queryByTestId("pause-room-error")).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
      clearAuthSession();
      globalThis.WebSocket = originalWs;
    }
  });

  it("shows backfill toast on BACKFILL_START/BACKFILL_DONE and guards beforeunload while backlog is pending", async () => {
    vi.useFakeTimers();
    seedHostAuthSession();
    const originalWs = globalThis.WebSocket;
    const originalMediaDevices = navigator.mediaDevices;
    const originalAudioContext = globalThis.AudioContext;
    const originalWorkletNode = globalThis.AudioWorkletNode;

    const sockets: Array<{
      readyState: number;
      binaryType: string;
      bufferedAmount: number;
      onopen: (() => void) | null;
      onmessage: ((event: MessageEvent) => void) | null;
      onerror: (() => void) | null;
      onclose: ((event: CloseEvent) => void) | null;
      send: ReturnType<typeof vi.fn>;
      close: ReturnType<typeof vi.fn>;
    }> = [];
    globalThis.WebSocket = vi.fn(() => {
      const sock = {
        readyState: 0,
        binaryType: "arraybuffer",
        bufferedAmount: 0,
        onopen: null as (() => void) | null,
        onmessage: null as ((event: MessageEvent) => void) | null,
        onerror: null as (() => void) | null,
        onclose: null as ((event: CloseEvent) => void) | null,
        send: vi.fn(),
        close: vi.fn(),
      };
      sockets.push(sock);
      return sock as unknown as WebSocket;
    }) as unknown as typeof WebSocket;

    const fakeMicStream = {
      getTracks: () => [{ stop: vi.fn(), onended: null }],
    } as unknown as MediaStream;
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: vi.fn().mockResolvedValue(fakeMicStream) },
    });
    const ctxMock = {
      state: "running",
      destination: {},
      audioWorklet: { addModule: vi.fn().mockResolvedValue(undefined) },
      onstatechange: null,
      createMediaStreamSource: vi.fn(() => ({ connect: vi.fn() })),
      createGain: vi.fn(() => ({ gain: { value: 0 }, connect: vi.fn() })),
      resume: vi.fn().mockResolvedValue(undefined),
      close: vi.fn().mockResolvedValue(undefined),
    };
    globalThis.AudioContext = vi.fn(() => ctxMock) as unknown as typeof AudioContext;
    const workletPort: { onmessage: ((ev: MessageEvent) => void) | null } = { onmessage: null };
    globalThis.AudioWorkletNode = class {
      port = workletPort;
      connect = vi.fn();
      disconnect = vi.fn();
    } as unknown as typeof AudioWorkletNode;

    try {
      render(<HostMicPanel roomId="rm_backfill_toast" roomStatus="ACTIVE" variant="card" />);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      expect(sockets).toHaveLength(1);

      act(() => {
        sockets[0].readyState = 1;
        sockets[0].onopen?.();
        sockets[0].onmessage?.({
          data: JSON.stringify({ event: "STREAM_ACK", lastReceivedSeq: 0, lastCommittedSeq: 0 }),
        } as MessageEvent);
      });

      // No backlog -> beforeunload does not preventDefault
      const cleanEvent = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(cleanEvent);
      expect(cleanEvent.defaultPrevented).toBe(false);

      // Start mic & push 25 speech frames
      await act(async () => {
        fireEvent.click(screen.getByRole("button", { name: /Bật Micro/i }));
        await vi.advanceTimersByTimeAsync(0);
      });
      act(() => {
        for (let i = 0; i < 25; i += 1) {
          workletPort.onmessage?.({
            data: {
              type: "AUDIO_FRAME",
              pcmBuffer: new ArrayBuffer(320),
              isSpeech: true,
              rmsLevel: 0.2,
              timestampMs: 1000 + i * 100,
            },
          } as MessageEvent);
        }
      });

      // Connected: frames were already sent, so leaving loses nothing -> no prompt.
      const sentEvent = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(sentEvent);
      expect(sentEvent.defaultPrevented).toBe(false);

      // Drop and reconnect -> triggers BACKFILL_START (> 20 frames)
      act(() => {
        sockets[0].readyState = 3;
        sockets[0].onclose?.({ code: 1006, reason: "Drop" } as CloseEvent);
      });

      // Offline with buffered audio -> beforeunload prevents default
      const dirtyEvent = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(dirtyEvent);
      expect(dirtyEvent.defaultPrevented).toBe(true);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      expect(sockets).toHaveLength(2);
      act(() => {
        sockets[1].readyState = 1;
        sockets[1].onopen?.();
        sockets[1].onmessage?.({
          data: JSON.stringify({ event: "STREAM_ACK", lastReceivedSeq: 0, lastCommittedSeq: 0 }),
        } as MessageEvent);
      });

      expect(screen.getByTestId("backfill-notice")).toHaveTextContent("Đang đồng bộ");
      const startMsg = JSON.parse(
        sockets[1].send.mock.calls.find((c) => typeof c[0] === "string")?.[0] as string
      );

      act(() => {
        sockets[1].onmessage?.({
          data: JSON.stringify({
            event: "BACKFILL_DONE",
            backfillId: startMsg.backfillId,
            fromSeq: 1,
            toSeq: 25,
            segmentCount: 1,
            backfillVersion: 1,
          }),
        } as MessageEvent);
      });
      expect(screen.getByTestId("backfill-notice")).toHaveTextContent("Đã đồng bộ xong");

      // Toast auto-dismisses after 5s
      act(() => {
        vi.advanceTimersByTime(5_000);
      });
      expect(screen.queryByTestId("backfill-notice")).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
      clearAuthSession();
      globalThis.WebSocket = originalWs;
      Object.defineProperty(navigator, "mediaDevices", {
        configurable: true,
        value: originalMediaDevices,
      });
      globalThis.AudioContext = originalAudioContext;
      globalThis.AudioWorkletNode = originalWorkletNode;
    }
  });

  it("asks the page to re-read the room on 4409 and reports the dropped backlog once it ENDED", async () => {
    vi.useFakeTimers();
    seedHostAuthSession();
    const originalWs = globalThis.WebSocket;
    const originalMediaDevices = navigator.mediaDevices;
    const originalAudioContext = globalThis.AudioContext;
    const originalWorkletNode = globalThis.AudioWorkletNode;

    const sockets: Array<{
      readyState: number;
      binaryType: string;
      bufferedAmount: number;
      onopen: (() => void) | null;
      onmessage: ((event: MessageEvent) => void) | null;
      onerror: (() => void) | null;
      onclose: ((event: CloseEvent) => void) | null;
      send: ReturnType<typeof vi.fn>;
      close: ReturnType<typeof vi.fn>;
    }> = [];
    globalThis.WebSocket = vi.fn(() => {
      const sock = {
        readyState: 0,
        binaryType: "arraybuffer",
        bufferedAmount: 0,
        onopen: null as (() => void) | null,
        onmessage: null as ((event: MessageEvent) => void) | null,
        onerror: null as (() => void) | null,
        onclose: null as ((event: CloseEvent) => void) | null,
        send: vi.fn(),
        close: vi.fn(),
      };
      sockets.push(sock);
      return sock as unknown as WebSocket;
    }) as unknown as typeof WebSocket;

    const fakeMicStream = {
      getTracks: () => [{ stop: vi.fn(), onended: null }],
    } as unknown as MediaStream;
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: vi.fn().mockResolvedValue(fakeMicStream) },
    });
    const ctxMock = {
      state: "running",
      destination: {},
      audioWorklet: { addModule: vi.fn().mockResolvedValue(undefined) },
      onstatechange: null,
      createMediaStreamSource: vi.fn(() => ({ connect: vi.fn() })),
      createGain: vi.fn(() => ({ gain: { value: 0 }, connect: vi.fn() })),
      resume: vi.fn().mockResolvedValue(undefined),
      close: vi.fn().mockResolvedValue(undefined),
    };
    globalThis.AudioContext = vi.fn(() => ctxMock) as unknown as typeof AudioContext;
    const workletPort: { onmessage: ((ev: MessageEvent) => void) | null } = { onmessage: null };
    globalThis.AudioWorkletNode = class {
      port = workletPort;
      connect = vi.fn();
      disconnect = vi.fn();
    } as unknown as typeof AudioWorkletNode;

    try {
      const onRoomNotActive = vi.fn();
      const view = render(
        <HostMicPanel
          roomId="rm_4409_flow"
          roomStatus="ACTIVE"
          variant="card"
          onRoomNotActive={onRoomNotActive}
        />
      );
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      act(() => {
        sockets[0].readyState = 1;
        sockets[0].onopen?.();
        sockets[0].onmessage?.({
          data: JSON.stringify({ event: "STREAM_ACK", lastReceivedSeq: 0, lastCommittedSeq: 0 }),
        } as MessageEvent);
      });
      await act(async () => {
        fireEvent.click(screen.getByRole("button", { name: /Bật Micro/i }));
        await vi.advanceTimersByTimeAsync(0);
      });

      // The room was paused/ended elsewhere: the server closes with 4409.
      act(() => {
        sockets[0].readyState = 3;
        sockets[0].onclose?.({ code: 4409, reason: "Room not active" } as CloseEvent);
      });
      act(() => {
        for (let i = 0; i < 3; i += 1) {
          workletPort.onmessage?.({
            data: {
              type: "AUDIO_FRAME",
              pcmBuffer: new ArrayBuffer(320),
              isSpeech: true,
              rmsLevel: 0.2,
              timestampMs: 1000 + i * 100,
            },
          } as MessageEvent);
        }
      });
      expect(onRoomNotActive).toHaveBeenCalledTimes(1);

      // The page re-read the room: it ended, so the kept backlog is dropped and reported.
      view.rerender(
        <HostMicPanel
          roomId="rm_4409_flow"
          roomStatus="ENDED"
          variant="card"
          onRoomNotActive={onRoomNotActive}
        />
      );
      expect(screen.getByTestId("backfill-notice")).toHaveTextContent("Phòng đã kết thúc");
      act(() => {
        vi.advanceTimersByTime(5_000);
      });
      expect(screen.queryByTestId("backfill-notice")).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
      clearAuthSession();
      globalThis.WebSocket = originalWs;
      Object.defineProperty(navigator, "mediaDevices", {
        configurable: true,
        value: originalMediaDevices,
      });
      globalThis.AudioContext = originalAudioContext;
      globalThis.AudioWorkletNode = originalWorkletNode;
    }
  });

  it("preserves pending backlog when room transitions ACTIVE -> PAUSED -> ACTIVE", async () => {
    vi.useFakeTimers();
    seedHostAuthSession();
    const originalWs = globalThis.WebSocket;
    const originalMediaDevices = navigator.mediaDevices;
    const originalAudioContext = globalThis.AudioContext;
    const originalWorkletNode = globalThis.AudioWorkletNode;

    const sockets: Array<{
      readyState: number;
      binaryType: string;
      bufferedAmount: number;
      onopen: (() => void) | null;
      onmessage: ((event: MessageEvent) => void) | null;
      onerror: (() => void) | null;
      onclose: ((event: CloseEvent) => void) | null;
      send: ReturnType<typeof vi.fn>;
      close: ReturnType<typeof vi.fn>;
    }> = [];
    globalThis.WebSocket = vi.fn(() => {
      const sock = {
        readyState: 0,
        binaryType: "arraybuffer",
        bufferedAmount: 0,
        onopen: null as (() => void) | null,
        onmessage: null as ((event: MessageEvent) => void) | null,
        onerror: null as (() => void) | null,
        onclose: null as ((event: CloseEvent) => void) | null,
        send: vi.fn(),
        close: vi.fn(),
      };
      sockets.push(sock);
      return sock as unknown as WebSocket;
    }) as unknown as typeof WebSocket;

    const fakeMicStream = {
      getTracks: () => [{ stop: vi.fn(), onended: null }],
    } as unknown as MediaStream;
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: vi.fn().mockResolvedValue(fakeMicStream) },
    });
    const ctxMock = {
      state: "running",
      destination: {},
      audioWorklet: { addModule: vi.fn().mockResolvedValue(undefined) },
      onstatechange: null,
      createMediaStreamSource: vi.fn(() => ({ connect: vi.fn() })),
      createGain: vi.fn(() => ({ gain: { value: 0 }, connect: vi.fn() })),
      resume: vi.fn().mockResolvedValue(undefined),
      close: vi.fn().mockResolvedValue(undefined),
    };
    globalThis.AudioContext = vi.fn(() => ctxMock) as unknown as typeof AudioContext;
    const workletPort: { onmessage: ((ev: MessageEvent) => void) | null } = { onmessage: null };
    globalThis.AudioWorkletNode = class {
      port = workletPort;
      connect = vi.fn();
      disconnect = vi.fn();
    } as unknown as typeof AudioWorkletNode;

    try {
      const { rerender } = render(
        <HostMicPanel roomId="rm_pause_keep" roomStatus="ACTIVE" variant="card" />
      );
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      act(() => {
        sockets[0].readyState = 1;
        sockets[0].onopen?.();
        sockets[0].onmessage?.({
          data: JSON.stringify({ event: "STREAM_ACK", lastReceivedSeq: 0, lastCommittedSeq: 0 }),
        } as MessageEvent);
      });

      await act(async () => {
        fireEvent.click(screen.getByRole("button", { name: /Bật Micro/i }));
        await vi.advanceTimersByTimeAsync(0);
      });
      act(() => {
        for (let i = 0; i < 25; i += 1) {
          workletPort.onmessage?.({
            data: {
              type: "AUDIO_FRAME",
              pcmBuffer: new ArrayBuffer(320),
              isSpeech: true,
              rmsLevel: 0.2,
              timestampMs: 1000 + i * 100,
            },
          } as MessageEvent);
        }
      });

      // Pause room -> backlog is preserved
      rerender(<HostMicPanel roomId="rm_pause_keep" roomStatus="PAUSED" variant="card" />);
      expect(screen.getByTestId("ring-buffer-count")).toHaveTextContent("25 / 1800 frames");

      // Speech while PAUSED is not metered, so it must never be buffered for backfill.
      act(() => {
        workletPort.onmessage?.({
          data: {
            type: "AUDIO_FRAME",
            pcmBuffer: new ArrayBuffer(320),
            isSpeech: true,
            rmsLevel: 0.2,
            timestampMs: 9_000,
          },
        } as MessageEvent);
      });
      expect(screen.getByTestId("ring-buffer-count")).toHaveTextContent("25 / 1800 frames");

      // Stopping the mic while PAUSED keeps the backlog for RESUME.
      await act(async () => {
        fireEvent.click(screen.getByRole("button", { name: /Tắt Micro/i }));
        await vi.advanceTimersByTimeAsync(0);
      });
      expect(screen.getByTestId("ring-buffer-count")).toHaveTextContent("25 / 1800 frames");

      // Resume room -> reconnects and triggers BACKFILL_START
      rerender(<HostMicPanel roomId="rm_pause_keep" roomStatus="ACTIVE" variant="card" />);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      expect(sockets).toHaveLength(2);
      act(() => {
        sockets[1].readyState = 1;
        sockets[1].onopen?.();
        sockets[1].onmessage?.({
          data: JSON.stringify({ event: "STREAM_ACK", lastReceivedSeq: 0, lastCommittedSeq: 0 }),
        } as MessageEvent);
      });
      expect(screen.getByTestId("backfill-notice")).toHaveTextContent("Đang đồng bộ");
    } finally {
      vi.useRealTimers();
      clearAuthSession();
      globalThis.WebSocket = originalWs;
      Object.defineProperty(navigator, "mediaDevices", {
        configurable: true,
        value: originalMediaDevices,
      });
      globalThis.AudioContext = originalAudioContext;
      globalThis.AudioWorkletNode = originalWorkletNode;
    }
  });

  it("uses apiErrorMessage fallback in handlePauseRoom instead of leaking raw Error strings", async () => {
    vi.useFakeTimers();
    seedHostAuthSession();
    const originalWs = globalThis.WebSocket;
    const sockets: Array<{
      readyState: number;
      binaryType: string;
      onopen: (() => void) | null;
      onmessage: ((event: MessageEvent) => void) | null;
      onerror: (() => void) | null;
      onclose: ((event: CloseEvent) => void) | null;
      send: ReturnType<typeof vi.fn>;
      close: ReturnType<typeof vi.fn>;
    }> = [];
    globalThis.WebSocket = vi.fn(() => {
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
      sockets.push(sock);
      return sock as unknown as WebSocket;
    }) as unknown as typeof WebSocket;

    const onPauseRoom = vi.fn().mockRejectedValueOnce(new Error("TypeError: Failed to fetch"));

    try {
      render(
        <HostMicPanel
          roomId="rm_api_err_fallback"
          roomStatus="ACTIVE"
          variant="sidebar"
          onPauseRoom={onPauseRoom}
        />
      );
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });

      for (let i = 0; i < 6; i += 1) {
        const current = sockets[sockets.length - 1];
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

      await act(async () => {
        fireEvent.click(screen.getByTestId("pause-room-offline-btn"));
      });
      expect(screen.getByTestId("pause-room-error")).toHaveTextContent(
        "Không thể tạm dừng phòng. Kiểm tra mạng và thử lại."
      );
      expect(screen.getByTestId("pause-room-error")).not.toHaveTextContent("Failed to fetch");
    } finally {
      vi.useRealTimers();
      clearAuthSession();
      globalThis.WebSocket = originalWs;
    }
  });
});
