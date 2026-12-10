import { beforeEach, describe, expect, it, vi } from "vitest";
import { getAdminOverview } from "./admin-api";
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
});
