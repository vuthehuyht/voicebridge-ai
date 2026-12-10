import type { LiveTranscriptSegment } from "@/components/rooms/live-transcript-feed";
import { formatSessionElapsed } from "@/lib/transcript-time";

/** Rows kept per target language so long sessions do not grow the DOM without bound. */
export const MAX_SEGMENTS_PER_LANG = 200;

/** Fields shared by live SUBTITLE_SEGMENT events and persisted transcript history rows. */
export interface TranscriptSegmentSource {
  segmentId: string;
  seqStart: number;
  isFinal: boolean;
  sourceLang: string;
  sourceText: string;
  targetLang: string;
  translatedText: string | null;
  startTimeMs: number | null;
  backfill?: boolean;
}

/** Decides whether an incoming row overwrites the stored row for the same segment/language. */
export type SegmentReplacePolicy = (
  existing: LiveTranscriptSegment,
  incoming: LiveTranscriptSegment
) => boolean;

/** Default policy: a Final row is never overwritten by a late Partial for the same segment. */
export const preferFinalSegment: SegmentReplacePolicy = (existing, incoming) =>
  incoming.isFinal || !existing.isFinal;

export function toLiveTranscriptSegment(source: TranscriptSegmentSource): LiveTranscriptSegment {
  return {
    segmentId: source.segmentId,
    seqStart: source.seqStart,
    isFinal: source.isFinal,
    sourceLang: source.sourceLang,
    sourceText: source.sourceText,
    targetLang: source.targetLang,
    translatedText: source.translatedText,
    timestampLabel: formatSessionElapsed(source.startTimeMs),
    ...(source.backfill ? { backfill: true } : {}),
  };
}

/** Sorts each language by seqStart and keeps only its newest MAX_SEGMENTS_PER_LANG rows. */
export function trimSegmentsPerLang(segments: LiveTranscriptSegment[]): LiveTranscriptSegment[] {
  const byLang = new Map<string, LiveTranscriptSegment[]>();
  for (const segment of segments) {
    const bucket = byLang.get(segment.targetLang) ?? [];
    bucket.push(segment);
    byLang.set(segment.targetLang, bucket);
  }
  const result: LiveTranscriptSegment[] = [];
  for (const bucket of byLang.values()) {
    bucket.sort((a, b) => a.seqStart - b.seqStart);
    result.push(...bucket.slice(-MAX_SEGMENTS_PER_LANG));
  }
  return result;
}

/** Upserts rows keyed by (segmentId, targetLang), then trims each language. */
export function mergeTranscriptSegments(
  previous: LiveTranscriptSegment[],
  incoming: LiveTranscriptSegment[],
  shouldReplace: SegmentReplacePolicy = preferFinalSegment
): LiveTranscriptSegment[] {
  const merged = [...previous];
  for (const segment of incoming) {
    const idx = merged.findIndex(
      (item) => item.segmentId === segment.segmentId && item.targetLang === segment.targetLang
    );
    if (idx === -1) {
      merged.push(segment);
    } else if (shouldReplace(merged[idx], segment)) {
      merged[idx] = segment;
    }
  }
  return trimSegmentsPerLang(merged);
}
