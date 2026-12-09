import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api-base";
import { clearAuthSession, saveAuthSession } from "@/lib/auth-storage";
import {
  isRoomGoneError,
  checkRoomCode,
  createRoom,
  deleteRoomTranscripts,
  downloadRoomAnalytics,
  generateRoomSummary,
  getAllRoomTranscriptsAfter,
  getRoomAnalytics,
  getRoomSummary,
  getTranscriptDownloadUrl,
  isPerLanguageExportFormat,
  transcriptExportLanguages,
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

describe("getAllRoomTranscriptsAfter", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  function makeSegments(startSeq: number, count: number) {
    return Array.from({ length: count }, (_, idx) => ({
      segmentId: `seg-${startSeq + idx}`,
      seqStart: startSeq + idx,
      seqEnd: startSeq + idx,
      isFinal: true,
      sourceLang: "vi-VN",
      sourceText: `src-${startSeq + idx}`,
      targetLang: "en-US",
      translatedText: `tr-${startSeq + idx}`,
      ttsAudioUrl: null,
      startTimeMs: 0,
      endTimeMs: 100,
      ts: 1000,
    }));
  }

  it("pages until a short page", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ roomId: "rm_1", lang: "en-US", segments: makeSegments(1, 500) }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ roomId: "rm_1", lang: "en-US", segments: makeSegments(501, 3) }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );

    const all = await getAllRoomTranscriptsAfter(
      "rm_1",
      { lang: "en-US", afterSeq: 0 },
      "eph-tok"
    );
    expect(all).toHaveLength(503);
    expect(fetchSpy).toHaveBeenCalledTimes(2);
    expect(String(fetchSpy.mock.calls[0]?.[0])).toContain("limit=500");
    expect(String(fetchSpy.mock.calls[1]?.[0])).toContain("afterSeq=500");
  });

  it("stops at maxPages", async () => {
    let page = 0;
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(() => {
      const start = page * 500 + 1;
      page += 1;
      return Promise.resolve(
        new Response(
          JSON.stringify({ roomId: "rm_1", lang: "en-US", segments: makeSegments(start, 500) }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );
    });

    const all = await getAllRoomTranscriptsAfter(
      "rm_1",
      { lang: "en-US", afterSeq: 0 },
      "eph-tok",
      2
    );
    expect(all).toHaveLength(1000);
    expect(fetchSpy).toHaveBeenCalledTimes(2);
  });
});

describe("transcript export API", () => {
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

  it("requests a transcript download URL with format and lang only for subtitle formats", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(() =>
      Promise.resolve(
        new Response(JSON.stringify({ downloadUrl: "https://s3/x", expiresInSec: 3600 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      )
    );

    const hostResult = await getTranscriptDownloadUrl("rm 1", { format: "txt", lang: "en-US" });
    expect(hostResult).toEqual({ downloadUrl: "https://s3/x", expiresInSec: 3600 });
    const [hostUrl, hostInit] = fetchSpy.mock.calls[0];
    expect(String(hostUrl)).toContain("/api/v1/rooms/rm%201/transcripts/export?format=txt");
    expect(String(hostUrl)).not.toContain("lang=");
    expect(new Headers(hostInit?.headers).get("Authorization")).toBe("Bearer host-jwt-123");

    await getTranscriptDownloadUrl("rm_1", { format: "srt", lang: "ja-JP" }, "listener-token");
    const [listenerUrl, listenerInit] = fetchSpy.mock.calls[1];
    expect(String(listenerUrl)).toContain("/transcripts/export?format=srt&lang=ja-JP");
    expect(new Headers(listenerInit?.headers).get("Authorization")).toBe("Bearer listener-token");
  });

  it("deletes room transcripts with a Host-authenticated DELETE and accepts 204", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(() => Promise.resolve(new Response(null, { status: 204 })));

    await expect(deleteRoomTranscripts("rm_1")).resolves.toBeUndefined();
    const [url, init] = fetchSpy.mock.calls[0];
    expect(String(url)).toContain("/api/v1/rooms/rm_1/transcripts");
    expect(init?.method).toBe("DELETE");
    expect(new Headers(init?.headers).get("Authorization")).toBe("Bearer host-jwt-123");
  });

  it("lists target languages first, then the source language, without duplicates", () => {
    expect(transcriptExportLanguages({ sourceLang: "vi-VN", targetLangs: ["en-US", "ja-JP"] })).toEqual([
      "en-US",
      "ja-JP",
      "vi-VN",
    ]);
    expect(transcriptExportLanguages({ sourceLang: "vi-VN", targetLangs: [] })).toEqual(["vi-VN"]);
    expect(transcriptExportLanguages({ sourceLang: "en-US", targetLangs: ["en-US"] })).toEqual(["en-US"]);
  });

  it("marks only srt and vtt as per-language export formats", () => {
    expect(isPerLanguageExportFormat("srt")).toBe(true);
    expect(isPerLanguageExportFormat("vtt")).toBe(true);
    expect(isPerLanguageExportFormat("txt")).toBe(false);
    expect(isPerLanguageExportFormat("csv")).toBe(false);
  });

  it("generates and reads room AI summary with the right auth headers", async () => {
    const sample = {
      roomId: "rm 1",
      generatedAt: "2026-12-08T10:00:00Z",
      modelId: "global.anthropic.claude-haiku-4-5-20251001-v1:0",
      creditsCharged: "15.00",
      summariesByLang: { "vi-VN": { overview: "Ok", keyTakeaways: [], actionItems: [] } },
      cached: false,
    };
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(() =>
      Promise.resolve(
        new Response(JSON.stringify(sample), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      )
    );

    const postRes = await generateRoomSummary("rm 1");
    expect(postRes.creditsCharged).toBe("15.00");
    const [postUrl, postInit] = fetchSpy.mock.calls[0];
    expect(String(postUrl)).toContain("/api/v1/rooms/rm%201/summary");
    expect(postInit?.method).toBe("POST");
    expect(new Headers(postInit?.headers).get("Authorization")).toBe("Bearer host-jwt-123");

    await getRoomSummary("rm_1", { lang: "en-US" }, "eph");
    const [getUrl, getInit] = fetchSpy.mock.calls[1];
    expect(String(getUrl)).toContain("/api/v1/rooms/rm_1/summary?lang=en-US");
    expect(getInit?.method).toBe("GET");
    expect(new Headers(getInit?.headers).get("Authorization")).toBe("Bearer eph");
  });

  it("fetches room analytics JSON and downloads CSV/PDF blobs", async () => {
    const analyticsSample = {
      roomId: "rm 1",
      roomCode: "111-222",
      roomTitle: "Analytics Room",
      status: "ENDED",
      sourceLang: "vi-VN",
      targetLangs: ["en-US"],
      startedAt: null,
      endedAt: null,
      totalDurationSec: 60,
      peakListeners: 5,
      avgListeners: 3.5,
      analyticsLevel: "DETAILED_PDF",
      hasDetailedAnalytics: true,
      canExportCsv: true,
      canExportPdf: true,
      creditBreakdown: {
        sttCredits: "5.50",
        mtCredits: "0.00",
        ttsCredits: "0.00",
        listenerCredits: "0.10",
        totalCredits: "5.60",
        bucketBreakdown: { promo: "5.60", plan: "0.00", topup: "0.00" },
        totalAudioSeconds: "60.00",
        totalListenerSeconds: 210,
        totalTranslatedChars: 0,
        totalTtsChars: 0,
      },
      timeline: [],
      languageDistribution: [],
      intervals: [],
    };
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify(analyticsSample), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response("csv-body", {
          status: 200,
          headers: { "Content-Type": "text/csv" },
        })
      );

    const jsonRes = await getRoomAnalytics("rm 1");
    expect(jsonRes.peakListeners).toBe(5);
    expect(String(fetchSpy.mock.calls[0][0])).toContain("/api/v1/rooms/rm%201/analytics");

    const blob = await downloadRoomAnalytics("rm 1", "csv");
    expect(blob.size).toBeGreaterThan(0);
    expect(String(fetchSpy.mock.calls[1][0])).toContain("/api/v1/rooms/rm%201/analytics?format=csv");
  });
});
