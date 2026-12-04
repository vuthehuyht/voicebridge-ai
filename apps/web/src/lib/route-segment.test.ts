import { describe, expect, it } from "vitest";
import { STATIC_EXPORT_PARAM_PLACEHOLDER, pathSegmentAt } from "./route-segment";

describe("pathSegmentAt", () => {
  it("returns the segment at the given index", () => {
    expect(pathSegmentAt("/dashboard/rooms/rm_1", 2)).toBe("rm_1");
    expect(pathSegmentAt("/r/849-201", 1)).toBe("849-201");
  });

  it("ignores the trailing slash added by the static export", () => {
    expect(pathSegmentAt("/dashboard/rooms/rm_1/", 2)).toBe("rm_1");
  });

  it("keeps the segment percent-encoded so callers decide how to decode", () => {
    expect(pathSegmentAt("/r/849%20201", 1)).toBe("849%20201");
  });

  it("returns an empty string when the path is too short or missing", () => {
    expect(pathSegmentAt("/dashboard/rooms/", 2)).toBe("");
    expect(pathSegmentAt(null, 0)).toBe("");
    expect(pathSegmentAt(undefined, 1)).toBe("");
  });

  it("uses a placeholder that is a valid single path segment", () => {
    expect(pathSegmentAt(`/r/${STATIC_EXPORT_PARAM_PLACEHOLDER}/`, 1)).toBe(
      STATIC_EXPORT_PARAM_PLACEHOLDER,
    );
  });
});
