import { apiRequest, apiRequestBlob } from "./api-client";
import type { PaymentProvider } from "./plan-api";

export interface WalletDetail {
  promoCredits: string;
  promoExpiresAt: string | null;
  planCredits: string;
  planCreditsExpiresAt: string | null;
  topupCredits: string;
  totalCredits: string;
  autoDegradeTts: boolean;
  autoTopupEnabled: boolean;
  autoTopupThresholdCredits: string | null;
  autoTopupPackCode: string | null;
  defaultPaymentMethodId: string | null;
}

export interface PromoRedeemResult {
  code: string;
  creditsGranted: string;
  promoExpiresAt: string | null;
  wallet: WalletDetail;
}

export interface TopupTransactionItem {
  id: string;
  transactionId: string;
  type: string;
  provider: string;
  status: string;
  amountUsd: string;
  creditsGranted: string;
  bonusCredits: string;
  bucket: string | null;
  planCode: string | null;
  packCode: string | null;
  receiptUrl: string | null;
  createdAt: string;
  completedAt: string | null;
}

export interface TopupHistoryResponse {
  items: TopupTransactionItem[];
  total: number;
  page: number;
  limit: number;
}

export interface UsageHistoryItem {
  id: string;
  eventType: string;
  referenceId: string | null;
  description: string;
  creditsDelta: string;
  bucketBreakdown: Record<string, string>;
  balanceAfter: string;
  createdAt: string;
}

export interface UsageHistoryResponse {
  items: UsageHistoryItem[];
  total: number;
  page: number;
  limit: number;
}

export interface SessionIntervalItem {
  intervalIndex: number;
  startTime: string;
  endTime: string;
  durationSeconds: string;
  audioSeconds: string;
  listenerSeconds: number;
  mtCharacterCount: number;
  ttsCharacterCount: number;
  creditsDeducted: string;
  deductedBreakdown: Record<string, string>;
}

export interface SessionBreakdownResponse {
  roomId: string;
  roomTitle: string;
  totalAudioSeconds: string;
  totalListenerSeconds: number;
  totalTranslatedChars: number;
  totalTtsChars: number;
  sttCredits: string;
  mtCredits: string;
  ttsCredits: string;
  listenerCredits: string;
  totalCredits: string;
  bucketBreakdown: Record<string, string>;
  intervals: SessionIntervalItem[];
}

export interface WalletCheckoutResponse {
  sessionId: string | null;
  checkoutUrl: string | null;
  transactionId: string;
  provider: string;
  amountUsd: string;
  creditsGranted: string;
  bonusCredits: string;
  txCode?: string | null;
  qrCodeDataUrl?: string | null;
  qrPayload?: string | null;
  amountVnd?: number | null;
  exchangeRate?: number | null;
  bankName?: string | null;
  bankBin?: string | null;
  accountNumber?: string | null;
  accountName?: string | null;
  expiresAt?: string | null;
}

export interface WalletTransactionStatus {
  transactionId: string;
  provider: string;
  type: string;
  status: string;
  amountUsd: string;
  amountVnd: number | null;
  creditsGranted: string;
  bonusCredits: string;
  expiresAt: string | null;
  completedAt: string | null;
}

export interface SetupIntentResponse {
  setupIntentId: string;
  clientSecret: string;
  customerId: string;
}

export interface PaymentMethodItem {
  id: string;
  brand: string;
  last4: string;
  expMonth: number;
  expYear: number;
  isDefault: boolean;
}

export interface PaymentMethodListResponse {
  items: PaymentMethodItem[];
  defaultPaymentMethodId: string | null;
}

function buildQuery(params: Record<string, string | number | undefined>): string {
  const qs = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") {
      qs.set(key, String(value));
    }
  }
  const encoded = qs.toString();
  return encoded ? `?${encoded}` : "";
}

/** Fetch the authenticated host's 3-bucket credit wallet (live Redis synced). */
export function getMyWallet(): Promise<WalletDetail> {
  return apiRequest<WalletDetail>("/api/v1/wallets/me", {
    method: "GET",
    auth: true,
  });
}

/** Toggle automatic TTS downgrade when remaining balance drops below 1 minute (PRO+). */
export function updateWalletSettings(autoDegradeTts: boolean): Promise<WalletDetail> {
  return apiRequest<WalletDetail>("/api/v1/wallets/me/settings", {
    method: "PATCH",
    auth: true,
    body: JSON.stringify({ autoDegradeTts }),
  });
}

/** Redeem a promotional credit code into the PROMO bucket. */
export function redeemPromoCode(code: string): Promise<PromoRedeemResult> {
  return apiRequest<PromoRedeemResult>("/api/v1/wallets/promo-redeem", {
    method: "POST",
    auth: true,
    body: JSON.stringify({ code }),
  });
}

/** Fetch paginated Top-up, Subscription, and Promo credit transactions. */
export function listTopupHistory(params?: {
  type?: string;
  provider?: string;
  status?: string;
  page?: number;
  limit?: number;
}): Promise<TopupHistoryResponse> {
  const query = buildQuery({
    type: params?.type,
    provider: params?.provider,
    status: params?.status,
    page: params?.page,
    limit: params?.limit,
  });
  return apiRequest<TopupHistoryResponse>(`/api/v1/wallets/me/topup-history${query}`, {
    method: "GET",
    auth: true,
  });
}

/** Fetch paginated immutable credit_ledger usage and grant events. */
export function listUsageHistory(params?: {
  eventType?: string;
  page?: number;
  limit?: number;
}): Promise<UsageHistoryResponse> {
  const query = buildQuery({
    eventType: params?.eventType,
    page: params?.page,
    limit: params?.limit,
  });
  return apiRequest<UsageHistoryResponse>(`/api/v1/wallets/me/usage-history${query}`, {
    method: "GET",
    auth: true,
  });
}

/** Fetch detailed per-second credit breakdown for one translation room. */
export function getSessionBreakdown(roomId: string): Promise<SessionBreakdownResponse> {
  return apiRequest<SessionBreakdownResponse>(
    `/api/v1/wallets/me/sessions/${encodeURIComponent(roomId)}/breakdown`,
    {
      method: "GET",
      auth: true,
    }
  );
}

/** Poll current status of a host-owned payment transaction (used by VietQR modal). */
export function getWalletTransactionStatus(
  transactionId: string
): Promise<WalletTransactionStatus> {
  return apiRequest<WalletTransactionStatus>(
    `/api/v1/wallets/transactions/${encodeURIComponent(transactionId)}`,
    {
      method: "GET",
      auth: true,
    }
  );
}

export interface CancelCheckoutResult {
  transactionId: string;
  status: string;
}

/** Release a Stripe checkout the host cancelled, so a promo slot it held is freed right away. */
export function cancelStripeCheckout(transactionId: string): Promise<CancelCheckoutResult> {
  return apiRequest<CancelCheckoutResult>(
    `/api/v1/wallets/transactions/${encodeURIComponent(transactionId)}/cancel-checkout`,
    {
      method: "POST",
      auth: true,
    }
  );
}

/** Price of one plan or credit pack under a STRIPE_DISCOUNT code; ineligible items keep full price. */
export interface StripePromoPreviewItem {
  itemCode: string;
  originalAmountUsd: string;
  discountAmountUsd: string;
  finalAmountUsd: string;
  eligible: boolean;
  /** Backend error code explaining why the code does not apply (e.g. PROMO_CODE_MIN_AMOUNT_NOT_MET). */
  reasonCode: string | null;
}

export interface StripePromoPreviewResponse {
  code: string;
  itemType: "SUBSCRIPTION" | "TOPUP";
  discountType: "PERCENT" | "AMOUNT_USD" | string;
  discountValue: string;
  duration: string | null;
  durationInMonths: number | null;
  items: StripePromoPreviewItem[];
}

/** Validate a STRIPE_DISCOUNT promo code and price it against every paid plan or credit pack. */
export function previewStripePromo(payload: {
  code: string;
  itemType: "SUBSCRIPTION" | "TOPUP";
}): Promise<StripePromoPreviewResponse> {
  return apiRequest<StripePromoPreviewResponse>("/api/v1/wallets/promo-preview", {
    method: "POST",
    auth: true,
    body: JSON.stringify({
      code: payload.code.trim().toUpperCase(),
      itemType: payload.itemType,
    }),
  });
}

/** The preview row for one card, or undefined when no code is applied or the item is unknown. */
export function findPromoPreviewItem(
  preview: StripePromoPreviewResponse | null,
  itemCode: string
): StripePromoPreviewItem | undefined {
  return preview?.items.find((item) => item.itemCode === itemCode);
}

/** The promo code to send with a checkout: only for items the preview marked eligible. */
export function checkoutPromoCode(
  preview: StripePromoPreviewResponse | null,
  itemCode: string
): string | undefined {
  return findPromoPreviewItem(preview, itemCode)?.eligible ? preview?.code : undefined;
}

/** Create a Stripe or VietQR Checkout Session for a fixed top-up Credit Pack (PACK_S/M/L). */
export function createWalletTopupCheckout(
  packCode: string,
  options?: {
    provider?: PaymentProvider;
    promoCode?: string;
    successUrl?: string;
    cancelUrl?: string;
  }
): Promise<WalletCheckoutResponse> {
  return apiRequest<WalletCheckoutResponse>("/api/v1/wallets/topup", {
    method: "POST",
    auth: true,
    body: JSON.stringify({
      packCode,
      provider: options?.provider ?? "STRIPE",
      ...(options?.promoCode?.trim() ? { promoCode: options.promoCode.trim().toUpperCase() } : {}),
      ...(options?.successUrl ? { successUrl: options.successUrl } : {}),
      ...(options?.cancelUrl ? { cancelUrl: options.cancelUrl } : {}),
    }),
  });
}

/** Create a Stripe SetupIntent for saving an off-session card (BUSINESS+). */
export function createPaymentMethodSetupIntent(): Promise<SetupIntentResponse> {
  return apiRequest<SetupIntentResponse>("/api/v1/wallets/me/payment-methods/setup-intent", {
    method: "POST",
    auth: true,
  });
}

/** Confirm and set a vaulted Stripe PaymentMethod as default (BUSINESS+). */
export function confirmPaymentMethod(paymentMethodId: string): Promise<PaymentMethodItem> {
  return apiRequest<PaymentMethodItem>("/api/v1/wallets/me/payment-methods/confirm", {
    method: "POST",
    auth: true,
    body: JSON.stringify({ paymentMethodId }),
  });
}

/** List saved Stripe payment cards for a BUSINESS+ host. */
export function listPaymentMethods(): Promise<PaymentMethodListResponse> {
  return apiRequest<PaymentMethodListResponse>("/api/v1/wallets/me/payment-methods", {
    method: "GET",
    auth: true,
  });
}

/** Detach a saved Stripe payment card (disables Auto Top-up if default). */
export function deletePaymentMethod(paymentMethodId: string): Promise<void> {
  return apiRequest<void>(
    `/api/v1/wallets/me/payment-methods/${encodeURIComponent(paymentMethodId)}`,
    {
      method: "DELETE",
      auth: true,
    }
  );
}

/** Enable, disable, or update Auto Top-up threshold and credit pack (BUSINESS+). */
export function updateAutoTopup(payload: {
  enabled: boolean;
  thresholdCredits?: string;
  packCode?: string;
  paymentMethodId?: string;
}): Promise<WalletDetail> {
  return apiRequest<WalletDetail>("/api/v1/wallets/auto-topup", {
    method: "PUT",
    auth: true,
    body: JSON.stringify(payload),
  });
}

/** Download per-second session usage breakdown as UTF-8 BOM CSV. */
export function downloadSessionBreakdownCsv(roomId: string): Promise<Blob> {
  return apiRequestBlob(
    `/api/v1/wallets/me/sessions/${encodeURIComponent(roomId)}/breakdown?format=csv`,
    {
      method: "GET",
      auth: true,
    }
  );
}

/** Download a PDF payment receipt or Business VAT invoice as a binary Blob (with silent refresh). */
export function downloadTransactionReceipt(
  transactionId: string,
  options?: { vat?: boolean }
): Promise<Blob> {
  const query = options?.vat ? "?vat=true" : "";
  return apiRequestBlob(
    `/api/v1/wallets/transactions/${encodeURIComponent(transactionId)}/receipt${query}`,
    {
      method: "GET",
      auth: true,
    }
  );
}
