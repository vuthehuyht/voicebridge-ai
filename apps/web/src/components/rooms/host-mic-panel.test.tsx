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
    expect(screen.getByTestId("ws-ingest-state")).toHaveTextContent("DISCONNECTED");
    expect(screen.getByTestId("ring-buffer-count")).toHaveTextContent("0/50");
  });
});
