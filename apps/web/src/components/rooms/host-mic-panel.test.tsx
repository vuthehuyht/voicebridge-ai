import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { HostMicPanel } from "./host-mic-panel";

describe("HostMicPanel", () => {
  it("renders Lobby Mic Check mode in IDLE state with disabled WS ingest", () => {
    render(<HostMicPanel roomId="rm_1" roomStatus="IDLE" />);

    expect(screen.getByTestId("host-mic-panel")).toBeInTheDocument();
    expect(screen.getByText(/Lobby Mic Check cục bộ \(0 Cr\)/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Kiểm tra Micro \(0 Cr\)/i })).toBeEnabled();
    expect(screen.getByTestId("vad-indicator")).toHaveTextContent("Micro tắt");
    expect(screen.getByTestId("ws-ingest-state")).toHaveTextContent("DISCONNECTED");
    expect(screen.getByTestId("ring-buffer-count")).toHaveTextContent("0 / 50 frames");
  });

  it("disables microphone button when room has ENDED", () => {
    render(<HostMicPanel roomId="rm_1" roomStatus="ENDED" />);
    expect(screen.getByRole("button", { name: /Bật Micro/i })).toBeDisabled();
  });

  it("shows a clear error message when browser does not expose getUserMedia", async () => {
    const originalMediaDevices = navigator.mediaDevices;
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: undefined,
    });

    render(<HostMicPanel roomId="rm_1" roomStatus="ACTIVE" />);
    fireEvent.click(screen.getByRole("button", { name: /Bật Micro/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/không hỗ trợ thu âm/i);
    });

    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: originalMediaDevices,
    });
    vi.restoreAllMocks();
  });

  it("renders compact toolbar variant for top control bar", () => {
    render(<HostMicPanel roomId="rm_1" roomStatus="IDLE" variant="toolbar" />);
    expect(screen.getByTestId("host-mic-panel")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Kiểm tra Micro \(0 Cr\)/i })).toBeEnabled();
    expect(screen.getByRole("button", { name: /Tab trình duyệt/i })).toBeEnabled();
    expect(screen.getByTestId("ws-ingest-state")).toHaveTextContent("DISCONNECTED");
    expect(screen.getByTestId("ring-buffer-count")).toHaveTextContent("0/50");
  });

  it("shows error when tab source has no audio track from getDisplayMedia", async () => {
    const originalMediaDevices = navigator.mediaDevices;
    const originalAudioContext = globalThis.AudioContext;
    const stopVideo = vi.fn();
    const fakeStream = {
      getVideoTracks: () => [{ stop: stopVideo }],
      getAudioTracks: () => [],
      getTracks: () => [{ stop: stopVideo }],
    } as unknown as MediaStream;

    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        getDisplayMedia: vi.fn().mockResolvedValue(fakeStream),
      },
    });
    globalThis.AudioContext = class {} as unknown as typeof AudioContext;

    render(<HostMicPanel roomId="rm_1" roomStatus="ACTIVE" variant="toolbar" />);
    fireEvent.click(screen.getByRole("button", { name: /Tab trình duyệt/i }));
    fireEvent.click(screen.getByRole("button", { name: /Thu âm Tab/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/Share tab audio/i);
    });
    expect(stopVideo).toHaveBeenCalled();

    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: originalMediaDevices,
    });
    globalThis.AudioContext = originalAudioContext;
    vi.restoreAllMocks();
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
});
