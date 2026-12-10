import { apiRequest } from "./api-client";

export type AdminPeriod = "day" | "week" | "month" | "custom";

export interface AdminRevenueByProvider {
  stripeUsd: number;
  vietqrUsd: number;
}

export interface AdminRevenueOverview {
  totalUsd: number;
  subscriptionUsd: number;
  topupUsd: number;
  refundUsd: number;
  byProvider: AdminRevenueByProvider;
  transactionCount: number;
}

export interface AdminCreditOverview {
  granted: number;
  consumed: number;
  expired: number;
  netDelta: number;
}

export interface AdminCogsOverview {
  sttUsd: number;
  mtUsd: number;
  ttsUsd: number;
  fanoutUsd: number;
  summaryUsd: number;
  totalUsd: number;
}

export interface AdminMarginOverview {
  grossProfitUsd: number;
  grossMarginPct: number | null;
  warningThresholdPct: number;
  isLowMarginAlert: boolean;
}

export interface AdminOperationsOverview {
  activeRoomsCount: number;
  totalListenersOnline: number | null;
  dau: number;
  mau: number;
  totalActiveHosts: number;
}

export interface AdminOverviewResponse {
  period: AdminPeriod;
  startDate: string;
  endDate: string;
  revenue: AdminRevenueOverview;
  credits: AdminCreditOverview;
  cogs: AdminCogsOverview;
  margin: AdminMarginOverview;
  operations: AdminOperationsOverview;
}

export interface AdminOverviewParams {
  period?: AdminPeriod;
  startDate?: string;
  endDate?: string;
}

export function getAdminOverview(
  params: AdminOverviewParams = {}
): Promise<AdminOverviewResponse> {
  const search = new URLSearchParams();
  if (params.period) {
    search.set("period", params.period);
  }
  if (params.startDate) {
    search.set("startDate", params.startDate);
  }
  if (params.endDate) {
    search.set("endDate", params.endDate);
  }
  const query = search.toString();
  const path = query
    ? `/api/v1/admin/stats/overview?${query}`
    : "/api/v1/admin/stats/overview";

  return apiRequest<AdminOverviewResponse>(path, {
    method: "GET",
    auth: true,
  });
}
