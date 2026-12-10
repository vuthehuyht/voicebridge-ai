import { describe, expect, it } from "vitest";
import type { LiveTranscriptSegment } from "@/components/rooms/live-transcript-feed";
import {
  MAX_SEGMENTS_PER_LANG,
  mergeTranscriptSegments,
  toLiveTranscriptSegment,
  trimSegmentsPerLang,
} from "./live-transcript-segments";

function seg(
  segmentId: string,
  targetLang: string,
  seqStart: number,
  isFinal = true,
  translatedText = `${segmentId}-${targetLang}`
): LiveTranscriptSegment {
  return {
    segmentId,
    seqStart,
    isFinal,
    sourceLang: "vi-VN",
    sourceText: "xin chào",
    targetLang,
    translatedText,
  };
}

describe("toLiveTranscriptSegment", () => {
  it("maps a subtitle/history segment and formats its session timestamp", () => {
    expect(
      toLiveTranscriptSegment({
        segmentId: "s1",
        seqStart: 4,
        isFinal: false,
        sourceLang: "vi-VN",
        sourceText: "xin chào",
        targetLang: "en-US",
        translatedText: "hello",
        startTimeMs: 65_000,
      })
    ).toEqual({
      segmentId: "s1",
      seqStart: 4,
      isFinal: false,
      sourceLang: "vi-VN",
      sourceText: "xin chào",
      targetLang: "en-US",
      translatedText: "hello",
      timestampLabel: "01:05",
    });
  });

  it("keeps the backfill flag only when set", () => {
    const base = {
      segmentId: "s2",
      seqStart: 1,
      isFinal: true,
      sourceLang: "vi-VN",
      sourceText: "muộn",
      targetLang: "en-US",
      translatedText: "late",
      startTimeMs: null,
    };
    expect(toLiveTranscriptSegment({ ...base, backfill: true }).backfill).toBe(true);
    expect("backfill" in toLiveTranscriptSegment({ ...base, backfill: false })).toBe(false);
  });
});

describe("trimSegmentsPerLang", () => {
  it("orders each language by seqStart and keeps only the newest segments per language", () => {
    const many = Array.from({ length: MAX_SEGMENTS_PER_LANG + 2 }, (_, i) =>
      seg(`s${i}`, "en-US", i)
    );
    const result = trimSegmentsPerLang([seg("j2", "ja-JP", 2), ...many, seg("j1", "ja-JP", 1)]);

    const en = result.filter((item) => item.targetLang === "en-US");
    expect(en).toHaveLength(MAX_SEGMENTS_PER_LANG);
    expect(en[0].segmentId).toBe("s2");
    expect(result.filter((item) => item.targetLang === "ja-JP").map((s) => s.segmentId)).toEqual([
      "j1",
      "j2",
    ]);
  });
});

describe("mergeTranscriptSegments", () => {
  it("appends new (segment, language) pairs", () => {
    const result = mergeTranscriptSegments([seg("s1", "en-US", 1)], [seg("s1", "ja-JP", 1)]);

    expect(result).toHaveLength(2);
  });

  it("by default never downgrades a Final row to a Partial one", () => {
    const final = seg("s1", "en-US", 1, true, "final");

    expect(mergeTranscriptSegments([final], [seg("s1", "en-US", 1, false, "partial")])).toEqual([
      final,
    ]);
    expect(
      mergeTranscriptSegments([seg("s1", "en-US", 1, false, "partial")], [final])[0].translatedText
    ).toBe("final");
  });

  it("applies a caller-supplied replace policy", () => {
    const final = seg("s1", "en-US", 1, true, "final");
    const result = mergeTranscriptSegments(
      [final],
      [seg("s1", "en-US", 1, false, "partial")],
      () => true
    );

    expect(result[0].translatedText).toBe("partial");
  });
});
