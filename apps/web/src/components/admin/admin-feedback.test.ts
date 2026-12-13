import { describe, expect, it } from "vitest";
import { ApiError } from "@/lib/api-base";
import { adminApiError, adminText } from "./admin-feedback";

describe("admin feedback messages", () => {
  it("adminText renders the admin key in the locale asked at display time", () => {
    const text = adminText("promos.saveSuccess");

    expect(text("en")).toBe("Promo code updated successfully.");
    expect(text("vi")).toBe("Đã cập nhật mã khuyến mãi thành công.");
  });

  it("adminApiError falls back to the localized admin key for non-API errors", () => {
    const text = adminApiError(new Error("network"), "promos.saveSuccess");

    expect(text("en")).toBe("Promo code updated successfully.");
    expect(text("vi")).toBe("Đã cập nhật mã khuyến mãi thành công.");
  });

  it("adminApiError falls back to the admin key for unknown API error codes", () => {
    const text = adminApiError(new ApiError(400, "NOT_A_KNOWN_CODE", "Bad"), "promos.saveSuccess");

    expect(text("en")).toBe("Promo code updated successfully.");
  });

  it("adminApiError translates known backend error codes in the displayed locale", () => {
    const text = adminApiError(new ApiError(403, "FORBIDDEN", "Forbidden"), "promos.saveSuccess");

    expect(text("en")).toBe("You do not have permission to perform this action.");
    expect(text("vi")).toBe("Bạn không có quyền thực hiện thao tác này.");
  });
});
