import { afterEach, describe, expect, it, vi } from "vitest";
import { saveBlobAs } from "./download";

describe("saveBlobAs", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("clicks a temporary anchor with the file name and revokes the object URL", () => {
    const createUrl = vi.fn(() => "blob:receipt");
    const revokeUrl = vi.fn();
    Object.assign(URL, { createObjectURL: createUrl, revokeObjectURL: revokeUrl });
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const blob = new Blob(["pdf"], { type: "application/pdf" });

    saveBlobAs(blob, "receipt-tx_1.pdf");

    expect(createUrl).toHaveBeenCalledWith(blob);
    const anchor = clickSpy.mock.contexts[0] as HTMLAnchorElement;
    expect(anchor.download).toBe("receipt-tx_1.pdf");
    expect(anchor.isConnected).toBe(false);
    expect(revokeUrl).toHaveBeenCalledWith("blob:receipt");
  });
});
