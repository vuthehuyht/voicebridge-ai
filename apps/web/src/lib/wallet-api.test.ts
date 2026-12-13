import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { saveAuthSession } from "./auth-storage";
import {
  confirmPaymentMethod,
  createPaymentMethodSetupIntent,
  createWalletTopupCheckout,
  deletePaymentMethod,
  downloadSessionBreakdownCsv,
  downloadTransactionReceipt,
  getMyWallet,
  getSessionBreakdown,
  listPaymentMethods,
  listTopupHistory,
  listUsageHistory,
  redeemPromoCode,
  updateAutoTopup,
  updateWalletSettings,
} from "./wallet-api";

describe("wallet-api", () => {
  beforeEach(() => {
    window.localStorage.clear();
    saveAuthSession(
      {
        tokens: {
          accessToken: "test-access-token",
          idToken: "test-id-token",
          expiresIn: 3600,
          tokenType: "Bearer",
        },
        user: {
          id: "u-1",
          email: "host@example.com",
          role: "HOST",
          status: "ACTIVE",
          fullName: "Host",
          defaultSourceLang: "vi-VN",
          defaultTargetLangs: ["en-US"],
          timezone: "Asia/Ho_Chi_Minh",
        },
      },
      true
    );
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("calls wallet, settings, promo, history, breakdown, checkout, and card endpoints", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/receipt")) {
        return Promise.resolve(
          new Response("%PDF-1.4", {
            status: 200,
            headers: { "Content-Type": "application/pdf" },
          })
        );
      }
      if (url.includes("/breakdown?format=csv")) {
        return Promise.resolve(
          new Response("interval_index,credits_deducted\n1,2.60\n", {
            status: 200,
            headers: { "Content-Type": "text/csv; charset=utf-8" },
          })
        );
      }
      if (url.includes("/payment-methods/pm_1")) {
        return Promise.resolve(new Response(null, { status: 204 }));
      }
      return Promise.resolve(
        new Response(JSON.stringify({ ok: true }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );
    });

    await getMyWallet();
    await updateWalletSettings(false);
    await redeemPromoCode("LAUNCH500");
    await listTopupHistory({ type: "TOP_UP", page: 1, limit: 10 });
    await listUsageHistory({ eventType: "ROOM_USAGE", page: 2, limit: 10 });
    await getSessionBreakdown("room-123");
    await createWalletTopupCheckout("PACK_S");
    await createPaymentMethodSetupIntent();
    await confirmPaymentMethod("pm_1");
    await listPaymentMethods();
    await updateAutoTopup({ enabled: true, thresholdCredits: "500.00", packCode: "PACK_S" });
    await deletePaymentMethod("pm_1");
    const pdfBlob = await downloadTransactionReceipt("tx-1", { vat: true });
    const csvBlob = await downloadSessionBreakdownCsv("room-123");

    expect(pdfBlob.size).toBe(8);
    expect(pdfBlob.type).toBe("application/pdf");
    expect(csvBlob.size).toBeGreaterThan(0);
    const urls = fetchSpy.mock.calls.map(([u]) => String(u));
    expect(urls.some((u) => u.endsWith("/api/v1/wallets/me"))).toBe(true);
    expect(urls.some((u) => u.endsWith("/api/v1/wallets/me/settings"))).toBe(true);
    expect(urls.some((u) => u.endsWith("/api/v1/wallets/promo-redeem"))).toBe(true);
    expect(urls.some((u) => u.includes("/api/v1/wallets/me/topup-history?type=TOP_UP"))).toBe(
      true
    );
    expect(urls.some((u) => u.includes("/api/v1/wallets/me/usage-history?eventType=ROOM_USAGE"))).toBe(
      true
    );
    expect(urls.some((u) => u.endsWith("/api/v1/wallets/me/sessions/room-123/breakdown"))).toBe(
      true
    );
    expect(urls.some((u) => u.endsWith("/api/v1/wallets/topup"))).toBe(true);
    expect(urls.some((u) => u.endsWith("/api/v1/wallets/auto-topup"))).toBe(true);
    expect(urls.some((u) => u.endsWith("/api/v1/wallets/transactions/tx-1/receipt?vat=true"))).toBe(
      true
    );
  });

  it("supports VietQR topup checkout and getWalletTransactionStatus polling", async () => {
    const { getWalletTransactionStatus } = await import("./wallet-api");
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            sessionId: null,
            checkoutUrl: null,
            transactionId: "TR445566",
            provider: "VIETQR",
            amountUsd: "10.00",
            creditsGranted: "1000.00",
            bonusCredits: "0.00",
            txCode: "TR445566",
            amountVnd: 255000,
          }),
          { status: 201, headers: { "Content-Type": "application/json" } }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            transactionId: "TR445566",
            provider: "VIETQR",
            type: "TOP_UP",
            status: "SUCCEEDED",
            amountUsd: "10.00",
            amountVnd: 255000,
            creditsGranted: "1000.00",
            bonusCredits: "0.00",
            expiresAt: null,
            completedAt: "2026-12-12T00:00:00Z",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );

    const checkout = await createWalletTopupCheckout("PACK_S", { provider: "VIETQR" });
    expect(checkout.txCode).toBe("TR445566");

    const status = await getWalletTransactionStatus("TR445566");
    expect(status.status).toBe("SUCCEEDED");
    expect(String(fetchSpy.mock.calls[1][0])).toContain("/api/v1/wallets/transactions/TR445566");
  });

  it("cancelStripeCheckout POSTs to the encoded cancel-checkout endpoint", async () => {
    const { cancelStripeCheckout } = await import("./wallet-api");
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ transactionId: "abc/1", status: "CANCELLED" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    );

    const result = await cancelStripeCheckout("abc/1");

    expect(result).toEqual({ transactionId: "abc/1", status: "CANCELLED" });
    const [url, init] = fetchSpy.mock.calls[0];
    expect(String(url)).toContain("/api/v1/wallets/transactions/abc%2F1/cancel-checkout");
    expect(init?.method).toBe("POST");
  });

  it("previews a Stripe promo for every item and only sends codes for eligible items", async () => {
    const { checkoutPromoCode, findPromoPreviewItem, previewStripePromo } = await import(
      "./wallet-api"
    );
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          code: "SAVE20",
          itemType: "TOPUP",
          discountType: "PERCENT",
          discountValue: "20.00",
          duration: "once",
          durationInMonths: null,
          items: [
            {
              itemCode: "PACK_S",
              originalAmountUsd: "10.00",
              discountAmountUsd: "0.00",
              finalAmountUsd: "10.00",
              eligible: false,
              reasonCode: "PROMO_CODE_MIN_AMOUNT_NOT_MET",
            },
            {
              itemCode: "PACK_L",
              originalAmountUsd: "50.00",
              discountAmountUsd: "10.00",
              finalAmountUsd: "40.00",
              eligible: true,
              reasonCode: null,
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    const preview = await previewStripePromo({ code: " save20 ", itemType: "TOPUP" });
    const [url, init] = fetchSpy.mock.calls[0];
    expect(String(url)).toContain("/api/v1/wallets/promo-preview");
    expect(JSON.parse(String(init?.body))).toEqual({ code: "SAVE20", itemType: "TOPUP" });

    expect(findPromoPreviewItem(preview, "PACK_L")?.finalAmountUsd).toBe("40.00");
    expect(findPromoPreviewItem(null, "PACK_L")).toBeUndefined();
    expect(checkoutPromoCode(preview, "PACK_L")).toBe("SAVE20");
    expect(checkoutPromoCode(preview, "PACK_S")).toBeUndefined();
    expect(checkoutPromoCode(preview, "PACK_UNKNOWN")).toBeUndefined();
    expect(checkoutPromoCode(null, "PACK_L")).toBeUndefined();
  });
});
