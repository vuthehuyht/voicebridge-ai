import { apiRequest, apiRequestBlob } from "@/lib/api-client";
import type { RoomModeEntitlement } from "@/lib/plan-api";

export type RoomStatus = "IDLE" | "ACTIVE" | "PAUSED" | "ENDED" | "CLOSED";
export type RoomStateAction = "START" | "PAUSE" | "RESUME" | "END_ROOM";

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
  transcriptStatus: string;
  summaryStatus: string;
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
