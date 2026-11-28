import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import HostRoomControlPage from "./page";
import { clearAuthSession, saveAuthSession } from "@/lib/auth-storage";

vi.mock("next/navigation", () => ({
  useParams: () => ({ roomId: "rm_ctrl_1" }),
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
    vi.restoreAllMocks();
    clearAuthSession();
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

    // After START the config drawer collapses and config is frozen: badge shown, no save button
    expect(screen.getByTestId("config-locked-badge")).toHaveTextContent(/đã khóa/i);
    fireEvent.click(screen.getByRole("button", { name: /cấu hình/i }));
    expect(screen.queryByRole("button", { name: "Lưu ngôn ngữ đích" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Japanese" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /đang khóa tải/i })).toBeDisabled();
  });
});
