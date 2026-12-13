import { ApiError, apiRequest, apiRequestBlob } from "@/lib/api-client";
import type { AnalyticsLevel, RoomModeEntitlement } from "@/lib/plan-api";

export type RoomStatus = "IDLE" | "ACTIVE" | "PAUSED" | "ENDED" | "CLOSED";
export type RoomStateAction = "START" | "PAUSE" | "RESUME" | "END_ROOM";
/** Public transcript lifecycle (spec 04 `GET /rooms/{roomId}` `transcriptStatus`). */
export type TranscriptStatus = "NONE" | "PENDING" | "READY" | "FAILED" | "DELETED";
/** Public AI summary lifecycle (spec 04 `GET /rooms/{roomId}` `summaryStatus`). */
export type SummaryStatus = "NONE" | "PROCESSING" | "READY" | "FAILED" | "DELETED";

/** Every format the export API knows; the Host's plan decides which ones it may download. */
export const TRANSCRIPT_EXPORT_FORMATS = ["txt", "md", "srt", "vtt", "csv"] as const;
export type TranscriptExportFormat = (typeof TRANSCRIPT_EXPORT_FORMATS)[number];

/** Subtitle formats are exported once per language, so they need a `lang` query. */
export function isPerLanguageExportFormat(format: TranscriptExportFormat): boolean {
  return format === "srt" || format === "vtt";
}

export interface DuplexRoutingInfo {
  enabled: boolean;
  pair: string[];
  burnRateMultiplier: number;
}

export interface RoomLanguageOption {
  code: string;
  ttsSupported: boolean;
}

export interface RoomItem {
  roomId: string;
  roomCode: string;
  hostId: string;
  title: string;
  mode: RoomModeEntitlement | string;
  status: RoomStatus;
  sourceLang: string;
  targetLangs: string[];
  maxListeners: number;
  activeListeners: number;
  hasPasscode: boolean;
  allowListenerDownload: boolean;
  maxDurationMinutes: number | null;
  joinUrl: string;
  estimatedBurnRatePerMinCredits: string;
  duplexRouting: DuplexRoutingInfo;
  totalCreditsUsed: string;
  totalDurationSec: number;
  transcriptStatus: TranscriptStatus;
  summaryStatus: SummaryStatus;
  startedAt: string | null;
  endedAt: string | null;
  createdAt: string;
}

export interface RoomListResponse {
  items: RoomItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface CreateRoomApiPayload {
  title: string;
  mode: RoomModeEntitlement;
  sourceLang: string;
  targetLangs: string[];
  passcode?: string | null;
  allowListenerDownload?: boolean;
  autoDegradeTts?: boolean;
}

export interface RoomCheckResponse {
  roomId: string;
  roomCode: string;
  title: string;
  mode: string;
  status: RoomStatus;
  sourceLang: string;
  targetLangs: RoomLanguageOption[];
  requiresPasscode: boolean;
  activeListeners: number;
  maxListeners: number;
  isFull: boolean;
}

export interface JoinRoomPayload {
  roomCode: string;
  passcode?: string | null;
  displayName: string;
  preferredLang?: string | null;
}

export interface RealtimeTransportConfig {
  transport: "appsync";
  realtimeUrl: string;
  apiKey: string;
  channelPrefix: string;
}

export interface JoinRoomResponse {
  roomId: string;
  roomCode: string;
  listenerId: string;
  displayName: string;
  preferredLang: string;
  ephemeralToken: string;
  expiresIn: number;
  appSyncEndpoint: string;
  channelPrefix: string;
  realtime?: RealtimeTransportConfig | null;
  room: RoomCheckResponse;
}

export interface HeartbeatPayload {
  preferredLang?: string | null;
  ttsEnabled?: boolean | null;
}

export interface HeartbeatResponse {
  roomId: string;
  listenerId: string;
  activeListeners: number;
  ttlSeconds: number;
}

export async function createRoom(payload: CreateRoomApiPayload): Promise<RoomItem> {
  return apiRequest<RoomItem>("/api/v1/rooms", {
    method: "POST",
    auth: true,
    body: JSON.stringify(payload),
  });
}

export async function listRooms(params?: {
  status?: string;
  limit?: number;
  offset?: number;
}): Promise<RoomListResponse> {
  const search = new URLSearchParams();
  if (params?.status) {
    search.set("status", params.status);
  }
  if (typeof params?.limit === "number") {
    search.set("limit", String(params.limit));
  }
  if (typeof params?.offset === "number") {
    search.set("offset", String(params.offset));
  }
  const qs = search.toString();
  return apiRequest<RoomListResponse>(`/api/v1/rooms${qs ? `?${qs}` : ""}`, {
    method: "GET",
    auth: true,
  });
}

export async function getRoom(roomId: string, bearerToken?: string): Promise<RoomItem> {
  return apiRequest<RoomItem>(`/api/v1/rooms/${encodeURIComponent(roomId)}`, {
    method: "GET",
    auth: !bearerToken,
    headers: bearerToken ? { Authorization: `Bearer ${bearerToken}` } : undefined,
  });
}

export async function fetchRoomQrBlob(
  roomId: string,
  format: "svg" | "png" = "svg"
): Promise<Blob> {
  return apiRequestBlob(
    `/api/v1/rooms/${encodeURIComponent(roomId)}/qr?format=${format}`,
    { method: "GET", auth: true }
  );
}

export async function checkRoomCode(roomCode: string): Promise<RoomCheckResponse> {
  return apiRequest<RoomCheckResponse>(
    `/api/v1/rooms/check/${encodeURIComponent(roomCode.trim())}`,
    {
      method: "GET",
      skipAuthRefresh: true,
    }
  );
}

export async function joinRoom(payload: JoinRoomPayload): Promise<JoinRoomResponse> {
  return apiRequest<JoinRoomResponse>("/api/v1/rooms/join", {
    method: "POST",
    body: JSON.stringify(payload),
    skipAuthRefresh: true,
  });
}

export async function sendListenerHeartbeat(
  roomId: string,
  ephemeralToken: string,
  payload: HeartbeatPayload
): Promise<HeartbeatResponse> {
  return apiRequest<HeartbeatResponse>(
    `/api/v1/rooms/${encodeURIComponent(roomId)}/heartbeat`,
    {
      method: "POST",
      headers: { Authorization: `Bearer ${ephemeralToken}` },
      body: JSON.stringify(payload),
      skipAuthRefresh: true,
    }
  );
}

export async function updateRoomLanguages(
  roomId: string,
  targetLangs: string[]
): Promise<RoomItem> {
  return apiRequest<RoomItem>(`/api/v1/rooms/${encodeURIComponent(roomId)}/languages`, {
    method: "PATCH",
    auth: true,
    body: JSON.stringify({ targetLangs }),
  });
}

export async function updateRoomPermissions(
  roomId: string,
  allowListenerDownload: boolean
): Promise<RoomItem> {
  return apiRequest<RoomItem>(`/api/v1/rooms/${encodeURIComponent(roomId)}/permissions`, {
    method: "PATCH",
    auth: true,
    body: JSON.stringify({ allowListenerDownload }),
  });
}

export async function transitionRoomState(
  roomId: string,
  action: RoomStateAction
): Promise<RoomItem> {
  return apiRequest<RoomItem>(`/api/v1/rooms/${encodeURIComponent(roomId)}/state`, {
    method: "POST",
    auth: true,
    body: JSON.stringify({ action }),
  });
}

export interface RoomTranscriptSegment {
  segmentId: string;
  seqStart: number;
  seqEnd: number;
  isFinal: boolean;
  sourceLang: string;
  sourceText: string;
  targetLang: string;
  translatedText: string | null;
  ttsAudioUrl: string | null;
  /** Milliseconds since the session started (server-computed, spec 04 §3.2). */
  startTimeMs: number | null;
  endTimeMs: number | null;
  ts: number;
  /** True for sentences recovered after the speaker reconnected (spec 03 §2.6.5). */
  backfill?: boolean;
}

export interface RoomTranscriptListResponse {
  roomId: string;
  lang: string;
  segments: RoomTranscriptSegment[];
}

export async function getRoomTranscripts(
  roomId: string,
  options?: { lang?: string; afterSeq?: number; limit?: number },
  ephemeralToken?: string
): Promise<RoomTranscriptListResponse> {
  const params = new URLSearchParams();
  if (options?.lang) {
    params.set("lang", options.lang);
  }
  if (typeof options?.afterSeq === "number" && options.afterSeq > 0) {
    params.set("afterSeq", String(options.afterSeq));
  }
  if (typeof options?.limit === "number") {
    params.set("limit", String(options.limit));
  }
  const qs = params.toString();
  const path = `/api/v1/rooms/${encodeURIComponent(roomId)}/transcripts${qs ? `?${qs}` : ""}`;
  return apiRequest<RoomTranscriptListResponse>(path, {
    method: "GET",
    auth: !ephemeralToken,
    headers: ephemeralToken ? { Authorization: `Bearer ${ephemeralToken}` } : undefined,
    skipAuthRefresh: Boolean(ephemeralToken),
  });
}

/**
 * Languages with an exported SRT/VTT file: every target plus the spoken source language
 * (same-language captions). Targets come first because the export API defaults to the first one.
 */
export function transcriptExportLanguages(
  room: Pick<RoomItem, "sourceLang" | "targetLangs">
): string[] {
  return Array.from(new Set([...room.targetLangs, room.sourceLang]));
}

export interface TranscriptDownloadResponse {
  downloadUrl: string;
  expiresInSec: number;
}

/**
 * Ask for a presigned S3 URL of an exported transcript (FR-406). Listeners pass their ephemeral
 * token and only succeed when the Host enabled `allowListenerDownload`.
 */
export async function getTranscriptDownloadUrl(
  roomId: string,
  options: { format: TranscriptExportFormat; lang?: string | null },
  ephemeralToken?: string
): Promise<TranscriptDownloadResponse> {
  const params = new URLSearchParams({ format: options.format });
  if (options.lang && isPerLanguageExportFormat(options.format)) {
    params.set("lang", options.lang);
  }
  return apiRequest<TranscriptDownloadResponse>(
    `/api/v1/rooms/${encodeURIComponent(roomId)}/transcripts/export?${params.toString()}`,
    {
      method: "GET",
      auth: !ephemeralToken,
      headers: ephemeralToken ? { Authorization: `Bearer ${ephemeralToken}` } : undefined,
      skipAuthRefresh: Boolean(ephemeralToken),
    }
  );
}

/** Host-only permanent deletion of a room's transcript files (FR-107); repeat calls are no-ops. */
export async function deleteRoomTranscripts(roomId: string): Promise<void> {
  await apiRequest<void>(`/api/v1/rooms/${encodeURIComponent(roomId)}/transcripts`, {
    method: "DELETE",
    auth: true,
  });
}

const TRANSCRIPT_PAGE_SIZE = 500;

export async function getAllRoomTranscriptsAfter(
  roomId: string,
  options: { lang: string; afterSeq: number },
  ephemeralToken?: string,
  maxPages = 20
): Promise<RoomTranscriptSegment[]> {
  const collected: RoomTranscriptSegment[] = [];
  let cursor = options.afterSeq;
  for (let page = 0; page < maxPages; page += 1) {
    const res = await getRoomTranscripts(
      roomId,
      { lang: options.lang, afterSeq: cursor, limit: TRANSCRIPT_PAGE_SIZE },
      ephemeralToken
    );
    collected.push(...res.segments);
    if (res.segments.length < TRANSCRIPT_PAGE_SIZE) {
      break;
    }
    const maxSeq = res.segments.reduce((acc, seg) => Math.max(acc, seg.seqStart), cursor);
    if (maxSeq <= cursor) {
      break;
    }
    cursor = maxSeq;
  }
  return collected;
}

export interface SummaryTakeaway {
  timestamp: string;
  topic: string;
  summary: string;
}

export interface LanguageSummary {
  overview: string;
  keyTakeaways: SummaryTakeaway[];
  actionItems: string[];
}

export interface RoomSummary {
  roomId: string;
  generatedAt: string;
  modelId: string;
  creditsCharged: string;
  summariesByLang: Record<string, LanguageSummary>;
  cached: boolean;
}

/** Generate an AI meeting summary (charged once in Credits) or return cached READY (Host only). */
export async function generateRoomSummary(roomId: string): Promise<RoomSummary> {
  return apiRequest<RoomSummary>(`/api/v1/rooms/${encodeURIComponent(roomId)}/summary`, {
    method: "POST",
    auth: true,
  });
}

/** Read a previously generated AI meeting summary (Host or authorized Listener). */
export async function getRoomSummary(
  roomId: string,
  options?: { lang?: string },
  ephemeralToken?: string
): Promise<RoomSummary> {
  const params = new URLSearchParams();
  if (options?.lang) {
    params.set("lang", options.lang);
  }
  const query = params.toString();
  const suffix = query ? `?${query}` : "";
  return apiRequest<RoomSummary>(`/api/v1/rooms/${encodeURIComponent(roomId)}/summary${suffix}`, {
    method: "GET",
    auth: !ephemeralToken,
    headers: ephemeralToken ? { Authorization: `Bearer ${ephemeralToken}` } : undefined,
    skipAuthRefresh: Boolean(ephemeralToken),
  });
}

export interface AnalyticsTimelinePoint {
  intervalIndex: number;
  startTime: string;
  endTime: string;
  elapsedSeconds: number;
  durationSeconds: string;
  peakListeners: number;
  avgListeners: number;
  listenerSeconds: number;
  creditsDeducted: string;
}

export interface LanguageDistributionItem {
  languageCode: string;
  listenerSeconds: number;
  sharePercent: number;
}

export interface AnalyticsCreditBreakdown {
  sttCredits: string;
  mtCredits: string;
  ttsCredits: string;
  listenerCredits: string;
  totalCredits: string;
  bucketBreakdown: Record<string, string>;
  totalAudioSeconds: string;
  totalListenerSeconds: number;
  totalTranslatedChars: number;
  totalTtsChars: number;
}

export interface AnalyticsIntervalItem {
  intervalIndex: number;
  startTime: string;
  endTime: string;
  durationSeconds: string;
  audioSeconds: string;
  listenerSeconds: number;
  mtCharacterCount: number;
  ttsCharacterCount: number;
  creditsDeducted: string;
  deductedBreakdown: Record<string, string>;
}

export interface RoomAnalyticsResponse {
  roomId: string;
  roomCode: string | null;
  roomTitle: string;
  status: RoomStatus | string;
  sourceLang: string;
  targetLangs: string[];
  startedAt: string | null;
  endedAt: string | null;
  totalDurationSec: number;
  peakListeners: number;
  avgListeners: number;
  analyticsLevel: AnalyticsLevel;
  hasDetailedAnalytics: boolean;
  canExportCsv: boolean;
  canExportPdf: boolean;
  creditBreakdown: AnalyticsCreditBreakdown;
  timeline: AnalyticsTimelinePoint[];
  languageDistribution: LanguageDistributionItem[];
  intervals: AnalyticsIntervalItem[];
}

/** Fetch aggregated session analytics and credit breakdown for a Host-owned room (FR-408). */
export async function getRoomAnalytics(roomId: string): Promise<RoomAnalyticsResponse> {
  return apiRequest<RoomAnalyticsResponse>(
    `/api/v1/rooms/${encodeURIComponent(roomId)}/analytics`,
    {
      method: "GET",
      auth: true,
    }
  );
}

/** Download session analytics report as CSV (BUSINESS+) or PDF (ENTERPRISE). */
export async function downloadRoomAnalytics(
  roomId: string,
  format: "csv" | "pdf"
): Promise<Blob> {
  return apiRequestBlob(
    `/api/v1/rooms/${encodeURIComponent(roomId)}/analytics?format=${format}`,
    {
      method: "GET",
      auth: true,
    }
  );
}

/**
 * Room endpoints answer 400/404/410 once the Host has ended (or deleted) the room, so guest
 * polling treats those statuses as "room ended" rather than a transient failure.
 */
export function isRoomGoneError(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    (error.status === 400 || error.status === 404 || error.status === 410)
  );
}
