import { describe, expect, it } from "vitest";
import { ApiError } from "@/lib/api-base";
import { billingApiError, billingText } from "./billing-feedback";

describe("billing feedback messages", () => {
  it("billingText renders the billing key in the locale asked at display time", () => {
    const text = billingText("plansTab.downgradeSuccess", { planName: "Pro" });

    expect(text("en")).toContain("Pro");
    expect(text("vi")).toContain("Pro");
    expect(text("en")).not.toBe(text("vi"));
  });

  it("billingApiError falls back to the localized billing key for non-API errors", () => {
    const text = billingApiError(new Error("network"), "page.loadError");

    expect(text("en")).toBe("Unable to load all plan and Credit wallet details. Please try again.");
    expect(text("vi")).toBe(
      "Không thể tải đầy đủ thông tin gói dịch vụ và ví Credit. Vui lòng thử lại."
    );
  });

  it("billingApiError uses the given resolver for API errors", () => {
    const error = new ApiError(400, "SOME_CODE", "Bad");
    const text = billingApiError(error, "page.loadError", (err, fallback) =>
      err === error ? `resolved:${fallback.length > 0}` : "wrong"
    );

    expect(text("en")).toBe("resolved:true");
  });
});
