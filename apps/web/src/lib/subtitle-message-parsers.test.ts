import { describe, expect, it } from "vitest";
import {
  parseNonNegativeInt,
  parseSpeakerStatus,
  parseSubtitleSegmentPayload,
} from "./subtitle-message-parsers";

describe("subtitle-message-parsers", () => {
  it("parses valid speaker statuses and rejects invalid values", () => {
    expect(parseSpeakerStatus("ONLINE")).toBe("ONLINE");
    expect(parseSpeakerStatus("RECONNECTING")).toBe("RECONNECTING");
    expect(parseSpeakerStatus("OFFLINE")).toBeUndefined();
    expect(parseSpeakerStatus(123)).toBeUndefined();
  });

  it("parses non-negative integers only", () => {
    expect(parseNonNegativeInt(0)).toBe(0);
    expect(parseNonNegativeInt(42)).toBe(42);
    expect(parseNonNegativeInt(-1)).toBeUndefined();
    expect(parseNonNegativeInt(1.5)).toBeUndefined();
    expect(parseNonNegativeInt("5")).toBeUndefined();
  });

  it("parses SUBTITLE_SEGMENT payloads with Final fallback and defaults", () => {
    const seg = parseSubtitleSegmentPayload(
      {
        sourceText: "Hello",
        isFinal: true,
        targetLang: "vi-VN",
        seqStart: 10,
      },
      "rm_fallback"
    );
    expect(seg).not.toBeNull();
    expect(seg?.roomId).toBe("rm_fallback");
    expect(seg?.segmentId).toBe("seg-10");
    expect(seg?.translatedText).toBe("Hello");
    expect(seg?.seqEnd).toBe(10);

    expect(
      parseSubtitleSegmentPayload(
        { sourceText: "Hello", isFinal: false, targetLang: "vi-VN" },
        "rm_fallback"
      )
    ).toBeNull();
  });
});
