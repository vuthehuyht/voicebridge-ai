import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api-base";
import { clearAuthSession, saveAuthSession } from "@/lib/auth-storage";
import {
  isRoomGoneError,
  checkRoomCode,
  createRoom,
  getRoomTranscripts,
  joinRoom,
  listRooms,
  sendListenerHeartbeat,
  transitionRoomState,
  updateRoomLanguages,
  updateRoomPermissions,
} from "./room-api";

describe("room-api", () => {
  beforeEach(() => {
    saveAuthSession(
      {
        tokens: { accessToken: "host-jwt-123", idToken: "id-123", expiresIn: 3600, tokenType: "Bearer" },
        user: {
          id: "host-1",
          email: "host@example.com",
          role: "HOST",
          status: "ACTIVE",
          fullName: "Host One",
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

  it("calls createRoom, listRooms, hot-config, state, and guest endpoints with proper auth headers", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/rooms")) {
        return Promise.resolve(
          new Response(JSON.stringify({ roomId: "rm_1", roomCode: "849-201", items: [], total: 0 }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      }
      if (url.includes("/api/v1/rooms/check/")) {
        return Promise.resolve(
          new Response(JSON.stringify({ roomId: "rm_1", roomCode: "849-201", requiresPasscode: false }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      }
      if (url.endsWith("/api/v1/rooms/join")) {
        return Promise.resolve(
          new Response(JSON.stringify({ roomId: "rm_1", ephemeralToken: "eph-tok" }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      }
      return Promise.resolve(
        new Response(JSON.stringify({ roomId: "rm_1", activeListeners: 1, status: "ACTIVE" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );
    });

    await createRoom({
      title: "AI Townhall",
      mode: "BROADCAST",
      sourceLang: "vi-VN",
      targetLangs: ["en-US"],
    });
    await listRooms({ status: "IDLE", limit: 10 });
    await checkRoomCode("849-201");
    await joinRoom({ roomCode: "849-201", displayName: "Minh" });
    await sendListenerHeartbeat("rm_1", "eph-tok", { ttsEnabled: true });
    await updateRoomLanguages("rm_1", ["en-US", "ja-JP"]);
    await updateRoomPermissions("rm_1", true);
    await transitionRoomState("rm_1", "START");
    await getRoomTranscripts("rm_1", { lang: "en-US", afterSeq: 5 }, "eph-tok");

    expect(fetchSpy).toHaveBeenCalledTimes(9);
    // Verify Host endpoints include Authorization: Bearer host-jwt-123
    const createCallInit = fetchSpy.mock.calls[0]?.[1];
    const createHeaders = new Headers(createCallInit?.headers);
    expect(createHeaders.get("Authorization")).toBe("Bearer host-jwt-123");

    const listCallInit = fetchSpy.mock.calls[1]?.[1];
    const listHeaders = new Headers(listCallInit?.headers);
    expect(listHeaders.get("Authorization")).toBe("Bearer host-jwt-123");
  });
});

describe("isRoomGoneError", () => {
  it.each([400, 404, 410])("treats HTTP %i from the room API as an ended room", (status) => {
    expect(isRoomGoneError(new ApiError(status, "ROOM_ENDED", "ended"))).toBe(true);
  });

  it("ignores other API statuses and non-API failures", () => {
    expect(isRoomGoneError(new ApiError(500, "INTERNAL", "boom"))).toBe(false);
    expect(isRoomGoneError(new ApiError(429, "RATE_LIMITED", "slow down"))).toBe(false);
    expect(isRoomGoneError(new Error("offline"))).toBe(false);
  });
});
