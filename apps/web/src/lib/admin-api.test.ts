import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  adjustAdminHostWallet,
  assignAdminHostSubscription,
  clearAdminDeletedCooldown,
  clearAdminRateLimit,
  getAdminAntiAbuseDomains,
  getAdminHostDetail,
  getAdminOverview,
  listAdminDeletedCooldowns,
  listAdminHosts,
  listAdminRateLimits,
  retryAdminRoomExport,
  revokeAdminShareLink,
  updateAdminAntiAbuseDomains,
  updateAdminHostStatus,
} from "./admin-api";
import { apiRequest } from "./api-client";

vi.mock("./api-client", () => ({
  apiRequest: vi.fn(),
}));

const mockedApiRequest = vi.mocked(apiRequest);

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
});
