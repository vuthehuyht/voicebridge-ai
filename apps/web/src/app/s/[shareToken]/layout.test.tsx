import { describe, expect, it } from "vitest";
import { STATIC_EXPORT_PARAM_PLACEHOLDER } from "@/lib/route-segment";
import { generateStaticParams, metadata } from "./layout";

describe("SharedTranscriptLayout (/s/[shareToken])", () => {
  it("exports static placeholder param and privacy metadata", () => {
    expect(generateStaticParams()).toEqual([{ shareToken: STATIC_EXPORT_PARAM_PLACEHOLDER }]);
    expect(metadata.robots).toEqual({ index: false, follow: false });
    expect(metadata.referrer).toBe("no-referrer");
  });
});
