/**
 * Shared payload parsers for live subtitle WebSocket & AppSync Events frames.
 */

import type { SubtitleSegmentPayload } from "./audio-ingest-client";
import type { SpeakerStatus } from "./subtitle-subscriber";
import { parseOptionalMs } from "./transcript-time";

export function parseSpeakerStatus(raw: unknown): SpeakerStatus | undefined {
  return raw === "ONLINE" || raw === "RECONNECTING" ? raw : undefined;
}

export function parseNonNegativeInt(raw: unknown): number | undefined {
  return typeof raw === "number" && Number.isInteger(raw) && raw >= 0 ? raw : undefined;
}

export function parseSubtitleSegmentPayload(
  parsed: Record<string, unknown>,
  fallbackRoomId: string
): SubtitleSegmentPayload | null {
  const sourceText = String(parsed.sourceText ?? "").trim();
  const isFinal = Boolean(parsed.isFinal);
  const rawTranslated =
    typeof parsed.translatedText === "string" ? parsed.translatedText.trim() : "";
  const translatedText = rawTranslated || (isFinal ? sourceText : "");
  const targetLang = String(parsed.targetLang ?? "").trim();
  if (!sourceText || !translatedText || !targetLang) {
    return null;
  }

  const seqStart = Number(parsed.seqStart ?? 0);
  const seqEnd = Number(parsed.seqEnd ?? seqStart);
  const safeSeqStart = Number.isFinite(seqStart) ? seqStart : 0;
  const safeSeqEnd = Number.isFinite(seqEnd) ? seqEnd : safeSeqStart;
  const ts = Number(parsed.ts ?? Date.now());

  return {
    roomId: String(parsed.roomId ?? fallbackRoomId),
    segmentId: String(parsed.segmentId ?? `seg-${safeSeqStart}`),
    seqStart: safeSeqStart,
    seqEnd: safeSeqEnd,
    isFinal,
    replay: parsed.replay === true ? true : undefined,
    backfill: parsed.backfill === true ? true : undefined,
    sourceLang: String(parsed.sourceLang ?? ""),
    sourceText,
    targetLang,
    translatedText,
    ttsAudioUrl: parsed.ttsAudioUrl ? String(parsed.ttsAudioUrl) : null,
    startTimeMs: parseOptionalMs(parsed.startTimeMs),
    endTimeMs: parseOptionalMs(parsed.endTimeMs),
    ts: Number.isFinite(ts) ? ts : Date.now(),
  };
}
