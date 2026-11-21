import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { saveAuthSession } from "./auth-storage";
import {
  DEFAULT_FREE_ENTITLEMENTS,
  cancelMySubscription,
  getMySubscription,
  listCreditPacks,
  listPlans,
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
});
