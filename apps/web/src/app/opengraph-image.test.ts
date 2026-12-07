import { describe, expect, it, vi } from "vitest";

vi.mock("next/og", () => ({
  ImageResponse: class {
    constructor(
      public element: unknown,
      public options: unknown
    ) {}
  },
}));

import OpengraphImage, { alt, contentType, dynamic, size } from "./opengraph-image";

describe("opengraph-image", () => {
  it("is a static 1200x630 PNG so it works with the static export", () => {
    expect(size).toEqual({ width: 1200, height: 630 });
    expect(contentType).toBe("image/png");
    expect(dynamic).toBe("force-static");
    expect(alt).toMatch(/VoiceBridge AI/);
  });

  it("renders the English tagline at the declared size", () => {
    const image = OpengraphImage() as unknown as { element: unknown; options: unknown };
    expect(image.options).toMatchObject(size);
    expect(JSON.stringify(image.element)).toContain("Listeners understand in theirs.");
  });
});
