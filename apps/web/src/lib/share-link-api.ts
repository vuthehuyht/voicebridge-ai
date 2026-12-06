import { apiRequest } from "@/lib/api-client";
import {
  type RoomSummary,
  type RoomTranscriptListResponse,
  type RoomTranscriptSegment,
  type TranscriptDownloadResponse,
  type TranscriptExportFormat,
  type TranscriptStatus,
  isPerLanguageExportFormat,
} from "@/lib/room-api";

export type ShareExpiryDays = 1 | 7 | 30 | null;

export interface CreateShareLinkInput {
  expiresInDays: ShareExpiryDays;
  includeSummary: boolean;
  allowDownload: boolean;
}

export interface ShareLinkCreated {
  id: string;
  url: string;
  tokenHint: string;
  includeSummary: boolean;
  allowDownload: boolean;
  expiresAt: string;
  createdAt: string;
}

export interface ShareLinkItem {
  id: string;
  tokenHint: string;
  includeSummary: boolean;
  allowDownload: boolean;
  expiresAt: string;
  revokedAt: string | null;
  accessCount: number;
  lastAccessedAt: string | null;
  createdAt: string;
}

export interface ShareLinkListResponse {
  items: ShareLinkItem[];
}

export interface SharedTranscriptMeta {
  roomTitle: string;
  sourceLang: string;
  targetLangs: string[];
  startedAt: string | null;
  endedAt: string | null;
  totalDurationSec: number;
  exportStatus: TranscriptStatus;
  summaryAvailable: boolean;
  includeSummary: boolean;
  allowDownload: boolean;
  exportFormats: TranscriptExportFormat[];
  linkExpiresAt: string;
}

const TRANSCRIPT_PAGE_SIZE = 200;

export async function createShareLink(
  roomId: string,
  payload: CreateShareLinkInput
): Promise<ShareLinkCreated> {
  return apiRequest<ShareLinkCreated>(`/api/v1/rooms/${encodeURIComponent(roomId)}/share-links`, {
    method: "POST",
    auth: true,
    body: JSON.stringify(payload),
  });
}

export async function listShareLinks(roomId: string): Promise<ShareLinkListResponse> {
  return apiRequest<ShareLinkListResponse>(
    `/api/v1/rooms/${encodeURIComponent(roomId)}/share-links`,
    {
      method: "GET",
      auth: true,
    }
  );
}

export async function revokeShareLink(roomId: string, linkId: string): Promise<void> {
  return apiRequest<void>(
    `/api/v1/rooms/${encodeURIComponent(roomId)}/share-links/${encodeURIComponent(linkId)}`,
    {
      method: "DELETE",
      auth: true,
    }
  );
}

export async function getSharedTranscriptMeta(token: string): Promise<SharedTranscriptMeta> {
  return apiRequest<SharedTranscriptMeta>(`/api/v1/shared/${encodeURIComponent(token)}`, {
    method: "GET",
    auth: false,
    skipAuthRefresh: true,
  });
}

export async function getAllSharedTranscripts(
  token: string,
  lang: string,
  maxPages = 20
): Promise<RoomTranscriptSegment[]> {
  const collected: RoomTranscriptSegment[] = [];
  let cursor = 0;
  for (let page = 0; page < maxPages; page += 1) {
    const params = new URLSearchParams({ lang, limit: String(TRANSCRIPT_PAGE_SIZE) });
    if (cursor > 0) {
      params.set("afterSeq", String(cursor));
    }
    const res = await apiRequest<RoomTranscriptListResponse>(
      `/api/v1/shared/${encodeURIComponent(token)}/transcripts?${params.toString()}`,
      {
        method: "GET",
        auth: false,
        skipAuthRefresh: true,
      }
    );
    collected.push(...res.segments);
    if (res.segments.length < TRANSCRIPT_PAGE_SIZE) {
      break;
    }
    cursor = res.segments[res.segments.length - 1].seqEnd;
  }
  return collected;
}

export async function getSharedSummary(token: string, lang?: string): Promise<RoomSummary> {
  const params = new URLSearchParams();
  if (lang) {
    params.set("lang", lang);
  }
  const qs = params.toString();
  return apiRequest<RoomSummary>(
    `/api/v1/shared/${encodeURIComponent(token)}/summary${qs ? `?${qs}` : ""}`,
    {
      method: "GET",
      auth: false,
      skipAuthRefresh: true,
    }
  );
}

export async function getSharedDownloadUrl(
  token: string,
  options: { format: TranscriptExportFormat; lang?: string | null }
): Promise<TranscriptDownloadResponse> {
  const params = new URLSearchParams({ format: options.format });
  if (options.lang && isPerLanguageExportFormat(options.format)) {
    params.set("lang", options.lang);
  }
  return apiRequest<TranscriptDownloadResponse>(
    `/api/v1/shared/${encodeURIComponent(token)}/export?${params.toString()}`,
    {
      method: "GET",
      auth: false,
      skipAuthRefresh: true,
    }
  );
}
