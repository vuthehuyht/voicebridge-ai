import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { saveAuthSession } from "./auth-storage";
import {
  AI_SUMMARY_LEVEL,
  ANALYTICS_LEVEL,
  BRANDING_LEVEL,
  CREDIT_PACK_CODE,
  DEFAULT_FREE_ENTITLEMENTS,
  PLAN_CODE,
  ROOM_MODE,
  SUBSCRIPTION_STATUS,
  cancelMySubscription,
  cancelScheduledDowngrade,
  createSubscriptionCheckout,
  getMySubscription,
  listCreditPacks,
  listPlans,
  scheduleSubscriptionDowngrade,
} from "./plan-api";

describe("plan-api", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.sessionStorage.clear();
    saveAuthSession(
      {
        tokens: {
          accessToken: "plan-access-token",
          idToken: "plan-id-token",
          expiresIn: 3600,
          tokenType: "Bearer",
        },
        user: {
          id: "user-1",
          email: "host@example.com",
          role: "HOST",
          status: "ACTIVE",
          fullName: "Plan Host",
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

  it("fetches public GET /api/v1/plans without requiring Authorization header", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          plans: [
            {
              code: "FREE",
              name: "Free",
              priceUsd: "0.00",
              monthlyCredits: "0.00",
              topupBonusPct: 0,
              entitlements: DEFAULT_FREE_ENTITLEMENTS,
              sortOrder: 1,
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    const resp = await listPlans();
    expect(resp.plans).toHaveLength(1);
    expect(resp.plans[0].code).toBe("FREE");

    const [url, init] = fetchSpy.mock.calls[0];
    expect(String(url)).toContain("/api/v1/plans");
    expect((init?.headers as Headers).get("Authorization")).toBeNull();
  });

  it("calls authenticated GET /credit-packs, GET /subscriptions/me, and POST /subscriptions/cancel", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            planCode: "PRO",
            topupBonusPct: 5,
            packs: [
              {
                code: "PACK_S",
                name: "Starter Pack",
                priceUsd: "10.00",
                baseCredits: "1000.00",
                bonusPct: 5,
                bonusCredits: "50.00",
                totalCredits: "1050.00",
                sortOrder: 1,
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            planCode: "PRO",
            planName: "Pro",
            status: "ACTIVE",
            paymentProvider: "STRIPE",
            currentPeriodStart: "2026-11-01T00:00:00Z",
            currentPeriodEnd: "2026-12-01T00:00:00Z",
            pastDueSince: null,
            cancelAtPeriodEnd: false,
            scheduledPlanCode: null,
            entitlements: DEFAULT_FREE_ENTITLEMENTS,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            planCode: "PRO",
            planName: "Pro",
            status: "ACTIVE",
            paymentProvider: "STRIPE",
            currentPeriodStart: "2026-11-01T00:00:00Z",
            currentPeriodEnd: "2026-12-01T00:00:00Z",
            pastDueSince: null,
            cancelAtPeriodEnd: true,
            scheduledPlanCode: "FREE",
            entitlements: DEFAULT_FREE_ENTITLEMENTS,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );

    const packs = await listCreditPacks();
    expect(packs.topupBonusPct).toBe(5);
    expect(packs.packs[0].totalCredits).toBe("1050.00");

    const sub = await getMySubscription();
    expect(sub.planCode).toBe("PRO");
    expect(sub.cancelAtPeriodEnd).toBe(false);

    const cancelled = await cancelMySubscription();
    expect(cancelled.cancelAtPeriodEnd).toBe(true);
    expect(cancelled.scheduledPlanCode).toBe("FREE");

    expect(fetchSpy).toHaveBeenCalledTimes(3);
    expect(String(fetchSpy.mock.calls[0][0])).toContain("/api/v1/credit-packs");
    expect(String(fetchSpy.mock.calls[1][0])).toContain("/api/v1/subscriptions/me");
    expect(String(fetchSpy.mock.calls[2][0])).toContain("/api/v1/subscriptions/cancel");
    expect(fetchSpy.mock.calls[2][1]?.method).toBe("POST");
    expect((fetchSpy.mock.calls[0][1]?.headers as Headers).get("Authorization")).toBe(
      "Bearer plan-access-token"
    );
  });

  it("schedules a downgrade with the plan code and returns the updated subscription", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          planCode: "BUSINESS",
          planName: "Business",
          status: "ACTIVE",
          paymentProvider: "STRIPE",
          currentPeriodStart: "2026-11-01T00:00:00Z",
          currentPeriodEnd: "2026-12-01T00:00:00Z",
          pastDueSince: null,
          cancelAtPeriodEnd: false,
          scheduledPlanCode: "PRO",
          entitlements: DEFAULT_FREE_ENTITLEMENTS,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    const updated = await scheduleSubscriptionDowngrade("PRO");

    expect(updated.planCode).toBe("BUSINESS");
    expect(updated.scheduledPlanCode).toBe("PRO");
    expect(String(fetchSpy.mock.calls[0][0])).toContain("/api/v1/subscriptions/downgrade");
    expect(fetchSpy.mock.calls[0][1]?.method).toBe("POST");
    expect(JSON.parse(String(fetchSpy.mock.calls[0][1]?.body))).toEqual({ planCode: "PRO" });

    fetchSpy.mockResolvedValueOnce(
      new Response(JSON.stringify({ ...updated, scheduledPlanCode: null }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    );
    const kept = await cancelScheduledDowngrade();
    expect(kept.scheduledPlanCode).toBeNull();
    expect(String(fetchSpy.mock.calls[1][0])).toContain("/api/v1/subscriptions/downgrade");
    expect(fetchSpy.mock.calls[1][1]?.method).toBe("DELETE");
    expect((fetchSpy.mock.calls[0][1]?.headers as Headers).get("Authorization")).toBe(
      "Bearer plan-access-token"
    );
  });

  it("exports canonical plan, credit pack, subscription, and entitlement constants", () => {
    expect(PLAN_CODE).toEqual({
      FREE: "FREE",
      PRO: "PRO",
      BUSINESS: "BUSINESS",
      ENTERPRISE: "ENTERPRISE",
    });
    expect(CREDIT_PACK_CODE).toEqual({
      PACK_S: "PACK_S",
      PACK_M: "PACK_M",
      PACK_L: "PACK_L",
    });
    expect(SUBSCRIPTION_STATUS).toEqual({
      ACTIVE: "ACTIVE",
      PAST_DUE: "PAST_DUE",
      CANCELLED: "CANCELLED",
    });
    expect(ROOM_MODE).toEqual({
      ONE_ON_1: "1_ON_1",
      BROADCAST: "BROADCAST",
    });
    expect(BRANDING_LEVEL).toEqual({
      NONE: "NONE",
      CUSTOM_LOGO: "CUSTOM_LOGO",
      WHITE_LABEL: "WHITE_LABEL",
    });
    expect(AI_SUMMARY_LEVEL).toEqual({
      NONE: "NONE",
      SOURCE_ONLY: "SOURCE_ONLY",
      MULTILINGUAL: "MULTILINGUAL",
    });
    expect(ANALYTICS_LEVEL).toEqual({
      BASIC: "BASIC",
      DETAILED_CSV: "DETAILED_CSV",
      DETAILED_PDF: "DETAILED_PDF",
    });
  });

  it("calls POST /api/v1/subscriptions/checkout for Stripe subscription checkout", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          sessionId: "cs_test_1",
          checkoutUrl: "https://checkout.stripe.com/c/pay/cs_test_1",
          transactionId: "sub_chk_1",
          provider: "STRIPE",
          amountUsd: "19.00",
          creditsGranted: "1800.00",
          bonusCredits: "0.00",
        }),
        { status: 201, headers: { "Content-Type": "application/json" } }
      )
    );

    const session = await createSubscriptionCheckout("PRO");
    expect(session.sessionId).toBe("cs_test_1");
    expect(String(fetchSpy.mock.calls[0][0])).toContain("/api/v1/subscriptions/checkout");
    expect(fetchSpy.mock.calls[0][1]?.method).toBe("POST");
  });

  it("calls POST /api/v1/subscriptions/checkout with provider=VIETQR", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          sessionId: null,
          checkoutUrl: null,
          transactionId: "TR112233",
          provider: "VIETQR",
          amountUsd: "19.00",
          creditsGranted: "2000.00",
          bonusCredits: "0.00",
          txCode: "TR112233",
          qrCodeDataUrl: "data:image/png;base64,abc",
          amountVnd: 484500,
        }),
        { status: 201, headers: { "Content-Type": "application/json" } }
      )
    );

    const session = await createSubscriptionCheckout("PRO", { provider: "VIETQR" });
    expect(session.provider).toBe("VIETQR");
    expect(session.txCode).toBe("TR112233");
    expect(fetchSpy.mock.calls[0][1]?.body).toBe(
      JSON.stringify({ planCode: "PRO", provider: "VIETQR" })
    );
  });
});
