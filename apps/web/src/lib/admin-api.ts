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

// ---------------------------------------------------------------------------
// ADM-02: Hosts 360°, Wallet Adjustment, B2B Subscription & Anti-Abuse
// ---------------------------------------------------------------------------

export type AdminHostStatus = "ACTIVE" | "SUSPENDED";
export type AdminWalletBucket = "PROMO" | "PLAN" | "TOPUP";

export interface AdminHostListItem {
  id: string;
  email: string;
  fullName: string;
  role: string;
  status: string;
  planCode: string | null;
  totalCredits: number;
  createdAt: string;
}

export interface AdminHostListResponse {
  items: AdminHostListItem[];
  total: number;
  page: number;
  pageSize: number;
}

export interface AdminHostProfileSummary {
  fullName: string;
  phoneNumber: string | null;
  timezone: string;
  companyName: string | null;
  taxCode: string | null;
  companyAddress: string | null;
  stripeCustomerId: string | null;
}

export interface AdminHostSubscriptionSummary {
  planCode: string;
  planName: string;
  status: string;
  paymentProvider: string;
  currentPeriodStart: string | null;
  currentPeriodEnd: string | null;
  cancelAtPeriodEnd: boolean;
}

export interface AdminHostWalletSummary {
  promoCredits: number;
  promoExpiresAt: string | null;
  planCredits: number;
  planCreditsExpiresAt: string | null;
  topupCredits: number;
  totalCredits: number;
  autoDegradeTts: boolean;
  autoTopupEnabled: boolean;
}

export interface AdminPromoGrantItem {
  id: string;
  initialCredits: number;
  remainingCredits: number;
  expiresAt: string;
  sourceReference: string | null;
  createdAt: string;
}

export interface AdminHostTransactionItem {
  id: string;
  transactionId: string;
  type: string;
  provider: string;
  amount: number;
  creditsGranted: number;
  bonusCredits: number;
  status: string;
  createdAt: string;
}

export interface AdminHostShareLinkItem {
  id: string;
  tokenHint: string;
  expiresAt: string;
  revokedAt: string | null;
  accessCount: number;
}

export interface AdminHostRoomItem {
  id: string;
  roomCode: string | null;
  title: string;
  mode: string;
  status: string;
  totalCreditsUsed: number;
  totalDurationSec: number;
  exportStatus: string | null;
  exportError: string | null;
  createdAt: string;
  shareLinks: AdminHostShareLinkItem[];
}

export interface AdminHostDetailResponse {
  id: string;
  email: string;
  role: string;
  status: string;
  createdAt: string;
  profile: AdminHostProfileSummary | null;
  subscription: AdminHostSubscriptionSummary | null;
  wallet: AdminHostWalletSummary | null;
  promoGrants: AdminPromoGrantItem[];
  recentTransactions: AdminHostTransactionItem[];
  recentRooms: AdminHostRoomItem[];
}

export interface AdminHostStatusResponse {
  hostId: string;
  status: string;
  endedRoomIds: string[];
}

export interface AdminHostSubscriptionResponse {
  hostId: string;
  planCode: string;
  status: string;
  paymentProvider: string;
  currentPeriodStart: string;
  currentPeriodEnd: string;
  creditsGranted: number;
}

export interface AdminWalletAdjustResponse {
  hostId: string;
  bucket: AdminWalletBucket;
  creditsDelta: number;
  promoCredits: number;
  planCredits: number;
  topupCredits: number;
  totalCredits: number;
  ledgerId: string;
}

export interface AdminRetryExportResponse {
  roomId: string;
  exportStatus: string;
}

export interface AdminRevokeShareLinkResponse {
  linkId: string;
  roomId: string;
  revokedAt: string;
}

export interface AdminAntiAbuseDomainsResponse {
  builtinDomains: string[];
  customDomains: string[];
}

export interface AdminRateLimitIpItem {
  ip: string;
  attempts: number;
  maxAttempts: number;
  ttlSeconds: number;
}

export interface AdminRateLimitListResponse {
  items: AdminRateLimitIpItem[];
}

export interface AdminDeletedCooldownItem {
  id: string;
  emailHash: string;
  deletedAt: string;
  reRegisterAllowedAt: string;
  deletionCount: number;
  isActive: boolean;
}

export interface AdminDeletedCooldownListResponse {
  items: AdminDeletedCooldownItem[];
  total: number;
  page: number;
  pageSize: number;
}

export function listAdminHosts(
  params: {
    search?: string;
    planCode?: string;
    status?: string;
    page?: number;
    pageSize?: number;
  } = {}
): Promise<AdminHostListResponse> {
  const searchParams = new URLSearchParams();
  if (params.search?.trim()) searchParams.set("search", params.search.trim());
  if (params.planCode?.trim()) searchParams.set("planCode", params.planCode.trim());
  if (params.status?.trim()) searchParams.set("status", params.status.trim());
  if (params.page) searchParams.set("page", String(params.page));
  if (params.pageSize) searchParams.set("pageSize", String(params.pageSize));
  const query = searchParams.toString();
  return apiRequest<AdminHostListResponse>(
    query ? `/api/v1/admin/hosts?${query}` : "/api/v1/admin/hosts",
    { method: "GET", auth: true }
  );
}

export function getAdminHostDetail(hostId: string): Promise<AdminHostDetailResponse> {
  return apiRequest<AdminHostDetailResponse>(
    `/api/v1/admin/hosts/${encodeURIComponent(hostId)}`,
    { method: "GET", auth: true }
  );
}

export function updateAdminHostStatus(
  hostId: string,
  payload: { status: AdminHostStatus; reason: string }
): Promise<AdminHostStatusResponse> {
  return apiRequest<AdminHostStatusResponse>(
    `/api/v1/admin/hosts/${encodeURIComponent(hostId)}/status`,
    { method: "POST", auth: true, body: JSON.stringify(payload) }
  );
}

export function assignAdminHostSubscription(
  hostId: string,
  payload: {
    planCode: string;
    durationDays: number;
    grantMonthlyCredits: boolean;
    reason: string;
  }
): Promise<AdminHostSubscriptionResponse> {
  return apiRequest<AdminHostSubscriptionResponse>(
    `/api/v1/admin/hosts/${encodeURIComponent(hostId)}/subscription`,
    { method: "POST", auth: true, body: JSON.stringify(payload) }
  );
}

export function adjustAdminHostWallet(
  hostId: string,
  payload: {
    bucket: AdminWalletBucket;
    creditsDelta: number;
    expiresDays?: number;
    reason: string;
  }
): Promise<AdminWalletAdjustResponse> {
  return apiRequest<AdminWalletAdjustResponse>(
    `/api/v1/admin/wallets/${encodeURIComponent(hostId)}/adjust`,
    { method: "POST", auth: true, body: JSON.stringify(payload) }
  );
}

export function retryAdminRoomExport(
  roomId: string,
  reason: string
): Promise<AdminRetryExportResponse> {
  return apiRequest<AdminRetryExportResponse>(
    `/api/v1/admin/rooms/${encodeURIComponent(roomId)}/retry-export`,
    { method: "POST", auth: true, body: JSON.stringify({ reason }) }
  );
}

export function revokeAdminShareLink(
  linkId: string,
  reason: string
): Promise<AdminRevokeShareLinkResponse> {
  const query = new URLSearchParams({ reason }).toString();
  return apiRequest<AdminRevokeShareLinkResponse>(
    `/api/v1/admin/share-links/${encodeURIComponent(linkId)}?${query}`,
    { method: "DELETE", auth: true }
  );
}

export function getAdminAntiAbuseDomains(): Promise<AdminAntiAbuseDomainsResponse> {
  return apiRequest<AdminAntiAbuseDomainsResponse>("/api/v1/admin/anti-abuse/domains", {
    method: "GET",
    auth: true,
  });
}

export function updateAdminAntiAbuseDomains(payload: {
  addDomains?: string[];
  removeDomains?: string[];
  reason: string;
}): Promise<AdminAntiAbuseDomainsResponse> {
  return apiRequest<AdminAntiAbuseDomainsResponse>("/api/v1/admin/anti-abuse/domains", {
    method: "PUT",
    auth: true,
    body: JSON.stringify(payload),
  });
}

export function listAdminRateLimits(): Promise<AdminRateLimitListResponse> {
  return apiRequest<AdminRateLimitListResponse>("/api/v1/admin/anti-abuse/rate-limits", {
    method: "GET",
    auth: true,
  });
}

export function clearAdminRateLimit(ip: string, reason: string): Promise<void> {
  const query = new URLSearchParams({ reason }).toString();
  return apiRequest<void>(
    `/api/v1/admin/anti-abuse/rate-limits/${encodeURIComponent(ip)}?${query}`,
    { method: "DELETE", auth: true }
  );
}

export function listAdminDeletedCooldowns(
  params: { email?: string; activeOnly?: boolean; page?: number; pageSize?: number } = {}
): Promise<AdminDeletedCooldownListResponse> {
  const searchParams = new URLSearchParams();
  if (params.email?.trim()) searchParams.set("email", params.email.trim());
  if (typeof params.activeOnly === "boolean") {
    searchParams.set("activeOnly", String(params.activeOnly));
  }
  if (params.page) searchParams.set("page", String(params.page));
  if (params.pageSize) searchParams.set("pageSize", String(params.pageSize));
  const query = searchParams.toString();
  return apiRequest<AdminDeletedCooldownListResponse>(
    query
      ? `/api/v1/admin/anti-abuse/deleted-cooldowns?${query}`
      : "/api/v1/admin/anti-abuse/deleted-cooldowns",
    { method: "GET", auth: true }
  );
}

export function clearAdminDeletedCooldown(recordId: string, reason: string): Promise<void> {
  const query = new URLSearchParams({ reason }).toString();
  return apiRequest<void>(
    `/api/v1/admin/anti-abuse/deleted-cooldowns/${encodeURIComponent(recordId)}?${query}`,
    { method: "DELETE", auth: true }
  );
}
