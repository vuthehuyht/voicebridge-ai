import { apiRequest, apiRequestBlob } from "./api-client";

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

// ---------------------------------------------------------------------------
// ADM-03: Plans, Credit Packs & Dynamic Pricing Config
// ---------------------------------------------------------------------------

export interface AdminPlanItem {
  id: string;
  code: string;
  name: string;
  priceUsd: number;
  monthlyCredits: number;
  topupBonusPct: number;
  entitlements: Record<string, unknown>;
  stripePriceId: string | null;
  isActive: boolean;
  sortOrder: number;
  updatedAt: string;
}

export interface AdminPlanListResponse {
  items: AdminPlanItem[];
}

export interface AdminUpdatePlanPayload {
  name: string;
  priceUsd: number;
  monthlyCredits: number;
  topupBonusPct: number;
  stripePriceId: string | null;
  isActive: boolean;
  entitlements: Record<string, unknown>;
  reason: string;
}

export interface AdminCreditPackItem {
  id: string;
  code: string;
  name: string;
  priceUsd: number;
  baseCredits: number;
  stripePriceId: string | null;
  isActive: boolean;
  sortOrder: number;
  updatedAt: string;
}

export interface AdminCreditPackListResponse {
  items: AdminCreditPackItem[];
}

export interface AdminUpdateCreditPackPayload {
  name: string;
  priceUsd: number;
  baseCredits: number;
  stripePriceId: string | null;
  isActive: boolean;
  reason: string;
}

export interface AdminPricingConfigItem {
  id: string;
  version: number;
  isActive: boolean;
  baseCreditsPerMin: number;
  extraLangCreditsPerMin: number;
  sttCreditsPerMin: number;
  mtCreditsPer1kChars: number;
  ttsCreditsPer1kChars: number;
  listenerCreditsPer100Min: number;
  aiSummaryProCredits: number;
  aiSummaryBusinessCredits: number;
  sttCogsUsdPerMin: number;
  mtCogsUsdPer1kChars: number;
  ttsCogsUsdPer1kChars: number;
  fanoutCogsUsdPer100Min: number;
  usdToVndRate: number;
  effectiveFrom: string;
  createdBy: string | null;
  reason: string;
  createdAt: string;
}

export interface AdminPricingResponse {
  active: AdminPricingConfigItem | null;
  history: AdminPricingConfigItem[];
}

export interface AdminUpdatePricingPayload {
  baseCreditsPerMin?: number;
  extraLangCreditsPerMin?: number;
  sttCreditsPerMin: number;
  mtCreditsPer1kChars: number;
  ttsCreditsPer1kChars: number;
  listenerCreditsPer100Min: number;
  aiSummaryProCredits: number;
  aiSummaryBusinessCredits: number;
  sttCogsUsdPerMin: number;
  mtCogsUsdPer1kChars: number;
  ttsCogsUsdPer1kChars: number;
  fanoutCogsUsdPer100Min: number;
  usdToVndRate: number;
  reason: string;
}

export function listAdminPlans(): Promise<AdminPlanListResponse> {
  return apiRequest<AdminPlanListResponse>("/api/v1/admin/plans", {
    method: "GET",
    auth: true,
  });
}

export function updateAdminPlan(
  code: string,
  payload: AdminUpdatePlanPayload
): Promise<AdminPlanItem> {
  return apiRequest<AdminPlanItem>(`/api/v1/admin/plans/${encodeURIComponent(code)}`, {
    method: "PUT",
    auth: true,
    body: JSON.stringify(payload),
  });
}

export function listAdminCreditPacks(): Promise<AdminCreditPackListResponse> {
  return apiRequest<AdminCreditPackListResponse>("/api/v1/admin/credit-packs", {
    method: "GET",
    auth: true,
  });
}

export function updateAdminCreditPack(
  code: string,
  payload: AdminUpdateCreditPackPayload
): Promise<AdminCreditPackItem> {
  return apiRequest<AdminCreditPackItem>(
    `/api/v1/admin/credit-packs/${encodeURIComponent(code)}`,
    {
      method: "PUT",
      auth: true,
      body: JSON.stringify(payload),
    }
  );
}

export function getAdminPricing(historyLimit = 20): Promise<AdminPricingResponse> {
  const query = new URLSearchParams({ historyLimit: String(historyLimit) }).toString();
  return apiRequest<AdminPricingResponse>(`/api/v1/admin/pricing?${query}`, {
    method: "GET",
    auth: true,
  });
}

export function updateAdminPricing(
  payload: AdminUpdatePricingPayload
): Promise<AdminPricingResponse> {
  return apiRequest<AdminPricingResponse>("/api/v1/admin/pricing", {
    method: "PUT",
    auth: true,
    body: JSON.stringify(payload),
  });
}

export interface AdminTransactionVatInfo {
  companyName: string | null;
  taxCode: string | null;
  address: string | null;
}

export interface AdminTransactionItem {
  id: string;
  transactionId: string;
  hostId: string;
  hostEmail: string;
  hostFullName: string | null;
  type: string;
  provider: string;
  status: string;
  amountUsd: number;
  creditsGranted: number;
  bonusCredits: number;
  bucket: string | null;
  bankRefCode: string | null;
  refundId: string | null;
  creditsClawedBack: number | null;
  /** Open manual-review markers left by the VietQR webhook (money not or not fully credited). */
  reviewFlags: AdminTransactionReviewFlag[];
  createdAt: string;
  completedAt: string | null;
  vatInfo: AdminTransactionVatInfo | null;
}

export const ADMIN_TRANSACTION_REVIEW_FLAGS = [
  "LATE_TRANSFER",
  "AMOUNT_MISMATCH",
  "OVERPAID",
  "DUPLICATE_TRANSFER",
  "HOST_DELETED",
  "STRIPE_CANCEL_PENDING",
  "PROMO_REUSED",
] as const;

export type AdminTransactionReviewFlag = (typeof ADMIN_TRANSACTION_REVIEW_FLAGS)[number];

export interface AdminTransactionListResponse {
  items: AdminTransactionItem[];
  total: number;
  page: number;
  pageSize: number;
  totalPages: number;
}

export interface AdminTransactionActionResponse {
  transaction: AdminTransactionItem;
  creditsDelta: number;
  walletTotalCredits: number;
}

export interface AdminTransactionsQuery {
  provider?: string;
  status?: string;
  type?: string;
  q?: string;
  dateFrom?: string;
  dateTo?: string;
  page?: number;
  pageSize?: number;
}

function buildTransactionsQueryString(params: AdminTransactionsQuery = {}): string {
  const search = new URLSearchParams();
  if (params.provider?.trim()) search.set("provider", params.provider.trim());
  if (params.status?.trim()) search.set("status", params.status.trim());
  if (params.type?.trim()) search.set("type", params.type.trim());
  if (params.q?.trim()) search.set("q", params.q.trim());
  if (params.dateFrom?.trim()) search.set("dateFrom", params.dateFrom.trim());
  if (params.dateTo?.trim()) search.set("dateTo", params.dateTo.trim());
  if (params.page) search.set("page", String(params.page));
  if (params.pageSize) search.set("pageSize", String(params.pageSize));
  return search.toString();
}

export function listAdminTransactions(
  params: AdminTransactionsQuery = {}
): Promise<AdminTransactionListResponse> {
  const query = buildTransactionsQueryString(params);
  return apiRequest<AdminTransactionListResponse>(
    query ? `/api/v1/admin/transactions?${query}` : "/api/v1/admin/transactions",
    { method: "GET", auth: true }
  );
}

export function exportAdminTransactionsCsv(params: AdminTransactionsQuery = {}): Promise<Blob> {
  const query = buildTransactionsQueryString(params);
  return apiRequestBlob(
    query ? `/api/v1/admin/transactions/export?${query}` : "/api/v1/admin/transactions/export",
    { method: "GET", auth: true }
  );
}

export function reconcileAdminTransaction(
  txId: string,
  payload: { bankRefCode: string; reason: string }
): Promise<AdminTransactionActionResponse> {
  return apiRequest<AdminTransactionActionResponse>(
    `/api/v1/admin/transactions/${encodeURIComponent(txId)}/reconcile`,
    { method: "POST", auth: true, body: JSON.stringify(payload) }
  );
}

export function refundAdminTransaction(
  txId: string,
  payload: { deductCredits: boolean; reason: string }
): Promise<AdminTransactionActionResponse> {
  return apiRequest<AdminTransactionActionResponse>(
    `/api/v1/admin/transactions/${encodeURIComponent(txId)}/refund`,
    { method: "POST", auth: true, body: JSON.stringify(payload) }
  );
}

export interface AdminPromoCampaignStats {
  totalCreditsGranted: number;
  consumedCredits: number;
  activeRemainingCredits: number;
  expiredCredits: number;
  utilizationRatePct: number;
}

export type AdminPromoType = "CREDIT_GRANT" | "STRIPE_DISCOUNT";
export type AdminDiscountType = "PERCENT" | "AMOUNT_USD";
export type AdminPromoAppliesTo = "SUBSCRIPTION" | "TOPUP" | "BOTH";
export type AdminStripeCouponDuration = "once" | "repeating";

export interface AdminPromoItem {
  id: string;
  code: string;
  promoType: AdminPromoType | string;
  creditAmount: number;
  discountType: AdminDiscountType | string | null;
  discountValue: number | null;
  appliesTo: AdminPromoAppliesTo | string | null;
  minAmountUsd: number | null;
  duration: AdminStripeCouponDuration | string | null;
  durationInMonths: number | null;
  stripeCouponId: string | null;
  stripePromotionCodeId: string | null;
  maxRedemptions: number;
  redemptionsCount: number;
  expiresAt: string | null;
  isActive: boolean;
  createdAt: string;
  stats: AdminPromoCampaignStats;
}

export interface AdminPromoListResponse {
  items: AdminPromoItem[];
  total: number;
  page: number;
  pageSize: number;
  totalPages: number;
}

export interface AdminPromosQuery {
  q?: string;
  isActive?: boolean;
  page?: number;
  pageSize?: number;
}

export interface AdminCreatePromoPayload {
  code: string;
  promoType?: AdminPromoType;
  creditAmount?: number;
  discountType?: AdminDiscountType;
  discountValue?: number;
  appliesTo?: AdminPromoAppliesTo;
  minAmountUsd?: number | null;
  duration?: AdminStripeCouponDuration;
  durationInMonths?: number | null;
  maxRedemptions: number;
  expiresAt: string | null;
  isActive: boolean;
  reason: string;
}

export interface AdminUpdatePromoPayload {
  creditAmount?: number;
  maxRedemptions?: number;
  expiresAt?: string | null;
  clearExpiresAt?: boolean;
  isActive?: boolean;
  reason: string;
}

export function listAdminPromos(params: AdminPromosQuery = {}): Promise<AdminPromoListResponse> {
  const search = new URLSearchParams();
  if (params.q?.trim()) search.set("q", params.q.trim());
  if (typeof params.isActive === "boolean") search.set("isActive", String(params.isActive));
  if (params.page) search.set("page", String(params.page));
  if (params.pageSize) search.set("pageSize", String(params.pageSize));
  const query = search.toString();
  return apiRequest<AdminPromoListResponse>(
    query ? `/api/v1/admin/promos?${query}` : "/api/v1/admin/promos",
    { method: "GET", auth: true }
  );
}

export function createAdminPromo(payload: AdminCreatePromoPayload): Promise<AdminPromoItem> {
  return apiRequest<AdminPromoItem>("/api/v1/admin/promos", {
    method: "POST",
    auth: true,
    body: JSON.stringify(payload),
  });
}

export function updateAdminPromo(
  promoId: string,
  payload: AdminUpdatePromoPayload
): Promise<AdminPromoItem> {
  return apiRequest<AdminPromoItem>(`/api/v1/admin/promos/${encodeURIComponent(promoId)}`, {
    method: "PATCH",
    auth: true,
    body: JSON.stringify(payload),
  });
}

export interface AdminLiveRoomItem {
  id: string;
  roomCode: string;
  title: string;
  hostId: string;
  hostEmail: string;
  status: string;
  sourceLang: string;
  targetLangs: string[];
  listenerCount: number;
  ttsLanguages: string[];
  startedAt: string | null;
  durationSeconds: number;
}

export interface AdminLiveRoomListResponse {
  items: AdminLiveRoomItem[];
  total: number;
  page: number;
  pageSize: number;
  totalPages: number;
}

export interface AdminForceEndRoomResponse {
  roomId: string;
  roomCode: string;
  status: string;
  endedAt: string | null;
}

export interface AdminKillswitchStateResponse {
  textOnlyGlobal: boolean;
  disabledProviders: string[];
  disabledLanguages: string[];
  providerErrorCounts5xx: Record<string, number>;
  updatedAt: string | null;
  updatedBy: string | null;
  reason: string | null;
}

export interface SystemBannerResponse {
  enabled: boolean;
  severity: "info" | "warning" | "critical" | string;
  messageVi: string;
  messageEn: string;
  expiresAt: string | null;
  updatedAt: string | null;
}

export interface AdminWorkerHealthResponse {
  failedTranscriptExports: number;
  pendingBillingJournals: number;
  inflightBillingJournals: number;
  activeRoomsCount: number;
  redisOk: boolean;
  checkedAt: string;
}

export interface AdminAuditLogItem {
  id: string;
  adminId: string | null;
  adminEmail: string | null;
  action: string;
  targetType: string;
  targetId: string;
  reason: string;
  beforeJson: Record<string, unknown> | null;
  afterJson: Record<string, unknown> | null;
  ipAddress: string | null;
  createdAt: string;
}

export interface AdminAuditLogListResponse {
  items: AdminAuditLogItem[];
  total: number;
  page: number;
  pageSize: number;
  totalPages: number;
}

export interface AdminAuditLogsQuery {
  adminId?: string;
  action?: string;
  targetType?: string;
  q?: string;
  dateFrom?: string;
  dateTo?: string;
  page?: number;
  pageSize?: number;
}

function buildAuditLogsQuery(params: AdminAuditLogsQuery = {}): string {
  const search = new URLSearchParams();
  if (params.adminId?.trim()) search.set("adminId", params.adminId.trim());
  if (params.action?.trim()) search.set("action", params.action.trim());
  if (params.targetType?.trim()) search.set("targetType", params.targetType.trim());
  if (params.q?.trim()) search.set("q", params.q.trim());
  if (params.dateFrom?.trim()) search.set("dateFrom", params.dateFrom.trim());
  if (params.dateTo?.trim()) search.set("dateTo", params.dateTo.trim());
  if (params.page) search.set("page", String(params.page));
  if (params.pageSize) search.set("pageSize", String(params.pageSize));
  return search.toString();
}

export function listAdminLiveRooms(
  params: { q?: string; page?: number; pageSize?: number } = {}
): Promise<AdminLiveRoomListResponse> {
  const search = new URLSearchParams();
  if (params.q?.trim()) search.set("q", params.q.trim());
  if (params.page) search.set("page", String(params.page));
  if (params.pageSize) search.set("pageSize", String(params.pageSize));
  const query = search.toString();
  return apiRequest<AdminLiveRoomListResponse>(
    query ? `/api/v1/admin/rooms/live?${query}` : "/api/v1/admin/rooms/live",
    { method: "GET", auth: true }
  );
}

export function forceEndAdminRoom(
  roomId: string,
  reason: string
): Promise<AdminForceEndRoomResponse> {
  return apiRequest<AdminForceEndRoomResponse>(
    `/api/v1/admin/rooms/${encodeURIComponent(roomId)}/force-end`,
    { method: "POST", auth: true, body: JSON.stringify({ reason }) }
  );
}

export function getAdminKillswitch(): Promise<AdminKillswitchStateResponse> {
  return apiRequest<AdminKillswitchStateResponse>("/api/v1/admin/ai-providers/killswitch", {
    method: "GET",
    auth: true,
  });
}

export function updateAdminKillswitch(payload: {
  textOnlyGlobal: boolean;
  disabledProviders: string[];
  disabledLanguages: string[];
  reason: string;
}): Promise<AdminKillswitchStateResponse> {
  return apiRequest<AdminKillswitchStateResponse>("/api/v1/admin/ai-providers/killswitch", {
    method: "PUT",
    auth: true,
    body: JSON.stringify(payload),
  });
}

export function getAdminSystemBanner(): Promise<SystemBannerResponse> {
  return apiRequest<SystemBannerResponse>("/api/v1/admin/system/banner", {
    method: "GET",
    auth: true,
  });
}

export function updateAdminSystemBanner(payload: {
  enabled: boolean;
  severity: "info" | "warning" | "critical";
  messageVi: string;
  messageEn: string;
  expiresAt: string | null;
  clearExpiresAt: boolean;
  reason: string;
}): Promise<SystemBannerResponse> {
  return apiRequest<SystemBannerResponse>("/api/v1/admin/system/banner", {
    method: "PUT",
    auth: true,
    body: JSON.stringify(payload),
  });
}

export function getAdminWorkerHealth(): Promise<AdminWorkerHealthResponse> {
  return apiRequest<AdminWorkerHealthResponse>("/api/v1/admin/system/workers", {
    method: "GET",
    auth: true,
  });
}

export function listAdminAuditLogs(
  params: AdminAuditLogsQuery = {}
): Promise<AdminAuditLogListResponse> {
  const query = buildAuditLogsQuery(params);
  return apiRequest<AdminAuditLogListResponse>(
    query ? `/api/v1/admin/audit-logs?${query}` : "/api/v1/admin/audit-logs",
    { method: "GET", auth: true }
  );
}

export function exportAdminAuditLogsCsv(
  params: Omit<AdminAuditLogsQuery, "page" | "pageSize"> = {}
): Promise<Blob> {
  const query = buildAuditLogsQuery(params);
  return apiRequestBlob(
    query ? `/api/v1/admin/audit-logs/export?${query}` : "/api/v1/admin/audit-logs/export",
    { method: "GET", auth: true }
  );
}
