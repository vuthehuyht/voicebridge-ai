import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  adjustAdminHostWallet,
  assignAdminHostSubscription,
  clearAdminDeletedCooldown,
  clearAdminRateLimit,
  createAdminPromo,
  exportAdminAuditLogsCsv,
  exportAdminTransactionsCsv,
  forceEndAdminRoom,
  getAdminAntiAbuseDomains,
  getAdminHostDetail,
  getAdminKillswitch,
  getAdminOverview,
  getAdminPricing,
  getAdminSystemBanner,
  getAdminWorkerHealth,
  listAdminAuditLogs,
  listAdminCreditPacks,
  listAdminDeletedCooldowns,
  listAdminHosts,
  listAdminLiveRooms,
  listAdminPlans,
  listAdminPromos,
  listAdminRateLimits,
  listAdminTransactions,
  reconcileAdminTransaction,
  refundAdminTransaction,
  retryAdminRoomExport,
  revokeAdminShareLink,
  updateAdminAntiAbuseDomains,
  updateAdminCreditPack,
  updateAdminHostStatus,
  updateAdminKillswitch,
  updateAdminPlan,
  updateAdminPricing,
  updateAdminPromo,
  updateAdminSystemBanner,
} from "./admin-api";
import { apiRequest, apiRequestBlob } from "./api-client";

vi.mock("./api-client", () => ({
  apiRequest: vi.fn(),
  apiRequestBlob: vi.fn(),
}));

const mockedApiRequest = vi.mocked(apiRequest);
const mockedApiRequestBlob = vi.mocked(apiRequestBlob);

describe("admin-api", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("calls /api/v1/admin/stats/overview without query params when omitted", async () => {
    mockedApiRequest.mockResolvedValueOnce({ period: "month" } as never);

    await getAdminOverview();

    expect(mockedApiRequest).toHaveBeenCalledWith("/api/v1/admin/stats/overview", {
      method: "GET",
      auth: true,
    });
  });

  it("serializes period and custom date bounds into query string", async () => {
    mockedApiRequest.mockResolvedValueOnce({ period: "custom" } as never);

    await getAdminOverview({
      period: "custom",
      startDate: "2026-12-01T00:00:00.000Z",
      endDate: "2026-12-10T23:59:59.999Z",
    });

    expect(mockedApiRequest).toHaveBeenCalledWith(
      "/api/v1/admin/stats/overview?period=custom&startDate=2026-12-01T00%3A00%3A00.000Z&endDate=2026-12-10T23%3A59%3A59.999Z",
      {
        method: "GET",
        auth: true,
      }
    );
  });

  it("calls ADM-02 host, wallet, room rescue, and anti-abuse endpoints", async () => {
    mockedApiRequest.mockResolvedValue({} as never);

    await listAdminHosts({ search: "alice", planCode: "PRO", status: "ACTIVE", page: 2 });
    expect(mockedApiRequest).toHaveBeenCalledWith(
      "/api/v1/admin/hosts?search=alice&planCode=PRO&status=ACTIVE&page=2",
      { method: "GET", auth: true }
    );

    await getAdminHostDetail("host/1");
    expect(mockedApiRequest).toHaveBeenCalledWith("/api/v1/admin/hosts/host%2F1", {
      method: "GET",
      auth: true,
    });

    await updateAdminHostStatus("h1", { status: "SUSPENDED", reason: "Abuse" });
    expect(mockedApiRequest).toHaveBeenCalledWith("/api/v1/admin/hosts/h1/status", {
      method: "POST",
      auth: true,
      body: JSON.stringify({ status: "SUSPENDED", reason: "Abuse" }),
    });

    await assignAdminHostSubscription("h1", {
      planCode: "ENTERPRISE",
      durationDays: 90,
      grantMonthlyCredits: true,
      reason: "B2B",
    });
    expect(mockedApiRequest).toHaveBeenCalledWith("/api/v1/admin/hosts/h1/subscription", {
      method: "POST",
      auth: true,
      body: JSON.stringify({
        planCode: "ENTERPRISE",
        durationDays: 90,
        grantMonthlyCredits: true,
        reason: "B2B",
      }),
    });

    await adjustAdminHostWallet("h1", {
      bucket: "TOPUP",
      creditsDelta: 100,
      reason: "Goodwill",
    });
    expect(mockedApiRequest).toHaveBeenCalledWith("/api/v1/admin/wallets/h1/adjust", {
      method: "POST",
      auth: true,
      body: JSON.stringify({ bucket: "TOPUP", creditsDelta: 100, reason: "Goodwill" }),
    });

    await retryAdminRoomExport("r1", "Retry S3");
    expect(mockedApiRequest).toHaveBeenCalledWith("/api/v1/admin/rooms/r1/retry-export", {
      method: "POST",
      auth: true,
      body: JSON.stringify({ reason: "Retry S3" }),
    });

    await revokeAdminShareLink("l1", "Leaked");
    expect(mockedApiRequest).toHaveBeenCalledWith("/api/v1/admin/share-links/l1?reason=Leaked", {
      method: "DELETE",
      auth: true,
    });

    await getAdminAntiAbuseDomains();
    await updateAdminAntiAbuseDomains({ addDomains: ["bad.xyz"], reason: "Spam" });
    await listAdminRateLimits();
    await clearAdminRateLimit("1.2.3.4", "NAT");
    expect(mockedApiRequest).toHaveBeenCalledWith(
      "/api/v1/admin/anti-abuse/rate-limits/1.2.3.4?reason=NAT",
      { method: "DELETE", auth: true }
    );

    await listAdminDeletedCooldowns({ email: "a@b.com", activeOnly: true });
    await clearAdminDeletedCooldown("rec-1", "Support");
    expect(mockedApiRequest).toHaveBeenCalledWith(
      "/api/v1/admin/anti-abuse/deleted-cooldowns/rec-1?reason=Support",
      { method: "DELETE", auth: true }
    );
  });

  it("calls ADM-03 plans, credit-packs, and pricing endpoints", async () => {
    mockedApiRequest.mockResolvedValue({} as never);

    await listAdminPlans();
    expect(mockedApiRequest).toHaveBeenCalledWith("/api/v1/admin/plans", {
      method: "GET",
      auth: true,
    });

    await updateAdminPlan("PRO", {
      name: "Pro",
      priceUsd: 19,
      monthlyCredits: 1800,
      topupBonusPct: 5,
      stripePriceId: null,
      isActive: true,
      entitlements: { maxListeners: 100 },
      reason: "Test",
    });
    expect(mockedApiRequest).toHaveBeenCalledWith("/api/v1/admin/plans/PRO", {
      method: "PUT",
      auth: true,
      body: expect.any(String),
    });

    await listAdminCreditPacks();
    await updateAdminCreditPack("PACK_S", {
      name: "Pack S",
      priceUsd: 10,
      baseCredits: 1000,
      stripePriceId: null,
      isActive: true,
      reason: "Test",
    });
    expect(mockedApiRequest).toHaveBeenCalledWith("/api/v1/admin/credit-packs/PACK_S", {
      method: "PUT",
      auth: true,
      body: expect.any(String),
    });

    await getAdminPricing(10);
    expect(mockedApiRequest).toHaveBeenCalledWith("/api/v1/admin/pricing?historyLimit=10", {
      method: "GET",
      auth: true,
    });

    await updateAdminPricing({
      baseCreditsPerMin: 5.0,
      extraLangCreditsPerMin: 2.0,
      sttCreditsPerMin: 5.5,
      mtCreditsPer1kChars: 3.5,
      ttsCreditsPer1kChars: 4.0,
      listenerCreditsPer100Min: 0.5,
      aiSummaryProCredits: 15,
      aiSummaryBusinessCredits: 25,
      sttCogsUsdPerMin: 0.024,
      mtCogsUsdPer1kChars: 0.015,
      ttsCogsUsdPer1kChars: 0.016,
      fanoutCogsUsdPer100Min: 0.002,
      usdToVndRate: 25500,
      reason: "Update",
    });
    expect(mockedApiRequest).toHaveBeenCalledWith("/api/v1/admin/pricing", {
      method: "PUT",
      auth: true,
      body: expect.stringContaining('"baseCreditsPerMin":5'),
    });
    expect(mockedApiRequest).toHaveBeenCalledWith("/api/v1/admin/pricing", {
      method: "PUT",
      auth: true,
      body: expect.stringContaining('"extraLangCreditsPerMin":2'),
    });
  });

  it("calls ADM-04 transaction list, CSV export, reconcile, and refund endpoints", async () => {
    mockedApiRequest.mockResolvedValue({ items: [] } as never);
    mockedApiRequestBlob.mockResolvedValueOnce(new Blob(["csv"]));

    await listAdminTransactions({ provider: "VIETQR", status: "PENDING", page: 2 });
    expect(mockedApiRequest).toHaveBeenCalledWith(
      "/api/v1/admin/transactions?provider=VIETQR&status=PENDING&page=2",
      { method: "GET", auth: true }
    );

    await exportAdminTransactionsCsv({ q: "host@example.com" });
    expect(mockedApiRequestBlob).toHaveBeenCalledWith(
      "/api/v1/admin/transactions/export?q=host%40example.com",
      { method: "GET", auth: true }
    );

    await reconcileAdminTransaction("tx-1", {
      bankRefCode: "FT2601",
      reason: "Matched statement",
    });
    expect(mockedApiRequest).toHaveBeenCalledWith("/api/v1/admin/transactions/tx-1/reconcile", {
      method: "POST",
      auth: true,
      body: JSON.stringify({ bankRefCode: "FT2601", reason: "Matched statement" }),
    });

    await refundAdminTransaction("tx-2", { deductCredits: true, reason: "Refund" });
    expect(mockedApiRequest).toHaveBeenCalledWith("/api/v1/admin/transactions/tx-2/refund", {
      method: "POST",
      auth: true,
      body: JSON.stringify({ deductCredits: true, reason: "Refund" }),
    });
  });

  it("calls ADM-05 promo list, create, and update endpoints", async () => {
    mockedApiRequest.mockResolvedValue({ items: [] } as never);

    await listAdminPromos({ q: "VIP", isActive: true, page: 1 });
    expect(mockedApiRequest).toHaveBeenCalledWith(
      "/api/v1/admin/promos?q=VIP&isActive=true&page=1",
      { method: "GET", auth: true }
    );

    await createAdminPromo({
      code: "VIP50",
      creditAmount: 50,
      maxRedemptions: 100,
      expiresAt: null,
      isActive: true,
      reason: "Launch",
    });
    expect(mockedApiRequest).toHaveBeenCalledWith("/api/v1/admin/promos", {
      method: "POST",
      auth: true,
      body: expect.any(String),
    });

    await updateAdminPromo("promo-1", { isActive: false, reason: "Pause" });
    expect(mockedApiRequest).toHaveBeenCalledWith("/api/v1/admin/promos/promo-1", {
      method: "PATCH",
      auth: true,
      body: JSON.stringify({ isActive: false, reason: "Pause" }),
    });
  });

  it("calls ADM-06 live ops, kill-switch, banner, workers, and audit endpoints", async () => {
    mockedApiRequest.mockResolvedValue({ items: [] } as never);
    mockedApiRequestBlob.mockResolvedValueOnce(new Blob(["ID\n"]));

    await listAdminLiveRooms({ q: "OPS", page: 1 });
    expect(mockedApiRequest).toHaveBeenCalledWith("/api/v1/admin/rooms/live?q=OPS&page=1", {
      method: "GET",
      auth: true,
    });

    await forceEndAdminRoom("room-1", "Abuse");
    expect(mockedApiRequest).toHaveBeenCalledWith("/api/v1/admin/rooms/room-1/force-end", {
      method: "POST",
      auth: true,
      body: JSON.stringify({ reason: "Abuse" }),
    });

    await getAdminKillswitch();
    await updateAdminKillswitch({
      textOnlyGlobal: true,
      disabledProviders: [],
      disabledLanguages: [],
      reason: "Fallback",
    });
    await getAdminSystemBanner();
    await updateAdminSystemBanner({
      enabled: true,
      severity: "warning",
      messageVi: "Vi",
      messageEn: "En",
      expiresAt: null,
      clearExpiresAt: false,
      reason: "Maint",
    });
    await getAdminWorkerHealth();
    await listAdminAuditLogs({ action: "ROOM_FORCE_END", page: 2 });
    expect(mockedApiRequest).toHaveBeenCalledWith(
      "/api/v1/admin/audit-logs?action=ROOM_FORCE_END&page=2",
      { method: "GET", auth: true }
    );

    await exportAdminAuditLogsCsv({ action: "ROOM_FORCE_END" });
    expect(mockedApiRequestBlob).toHaveBeenCalledWith(
      "/api/v1/admin/audit-logs/export?action=ROOM_FORCE_END",
      { method: "GET", auth: true }
    );
  });
});
