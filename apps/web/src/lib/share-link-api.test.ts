import { afterEach, describe, expect, it, vi } from "vitest";
import { apiRequest } from "@/lib/api-client";
import {
  createShareLink,
  getAllSharedTranscripts,
  getSharedDownloadUrl,
  getSharedSummary,
  getSharedTranscriptMeta,
  listShareLinks,
  revokeShareLink,
} from "./share-link-api";

vi.mock("@/lib/api-client", () => ({
  apiRequest: vi.fn(),
}));

const apiRequestMock = vi.mocked(apiRequest);

describe("share-link-api", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("calls Host endpoints with auth: true", async () => {
    apiRequestMock.mockResolvedValue({ items: [] });

    await createShareLink("rm_1", {
      expiresInDays: 7,
      includeSummary: true,
      allowDownload: false,
    });
    expect(apiRequestMock).toHaveBeenCalledWith(
      "/api/v1/rooms/rm_1/share-links",
      expect.objectContaining({ method: "POST", auth: true })
    );

    await listShareLinks("rm_1");
    expect(apiRequestMock).toHaveBeenCalledWith(
      "/api/v1/rooms/rm_1/share-links",
      expect.objectContaining({ method: "GET", auth: true })
    );

    await revokeShareLink("rm_1", "lnk_1");
    expect(apiRequestMock).toHaveBeenCalledWith(
      "/api/v1/rooms/rm_1/share-links/lnk_1",
      expect.objectContaining({ method: "DELETE", auth: true })
    );
  });

  it("calls public /shared endpoints without auth", async () => {
    apiRequestMock.mockResolvedValue({ segments: [] });

    await getSharedTranscriptMeta("tok-abc");
    expect(apiRequestMock).toHaveBeenCalledWith(
      "/api/v1/shared/tok-abc",
      expect.objectContaining({ method: "GET", auth: false, skipAuthRefresh: true })
    );

    await getAllSharedTranscripts("tok-abc", "vi-VN");
    expect(apiRequestMock).toHaveBeenCalledWith(
      "/api/v1/shared/tok-abc/transcripts?lang=vi-VN&limit=200",
      expect.objectContaining({ method: "GET", auth: false, skipAuthRefresh: true })
    );

    await getSharedSummary("tok-abc", "vi-VN");
    expect(apiRequestMock).toHaveBeenCalledWith(
      "/api/v1/shared/tok-abc/summary?lang=vi-VN",
      expect.objectContaining({ method: "GET", auth: false, skipAuthRefresh: true })
    );

    await getSharedDownloadUrl("tok-abc", { format: "srt", lang: "vi-VN" });
    expect(apiRequestMock).toHaveBeenCalledWith(
      "/api/v1/shared/tok-abc/export?format=srt&lang=vi-VN",
      expect.objectContaining({ method: "GET", auth: false, skipAuthRefresh: true })
    );
  });
});
