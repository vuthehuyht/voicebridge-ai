"use client";

import React from "react";
import type { CreditPackListResponse, PlanEntitlements } from "@/lib/plan-api";
import type { WalletSummary } from "@/lib/user-api";
import type { WalletDetail } from "@/lib/wallet-api";
import { AutoDegradeToggle } from "./auto-degrade-toggle";
import { AutoTopupSection } from "./auto-topup-section";
import type { BillingFeedback } from "./billing-feedback";
import { CreditPackGrid } from "./credit-pack-grid";
import { PromoCodeForm } from "./promo-code-form";
import { WalletBucketsSummary } from "./wallet-buckets-summary";

interface CreditPacksTabProps {
  walletDetail: WalletDetail | null;
  /** /users/me wallet used for the bucket summary when the wallet detail failed to load. */
  fallbackWallet: WalletSummary | null;
  creditPacks: CreditPackListResponse | null;
  entitlements: PlanEntitlements | null;
  onWalletChange: (wallet: WalletDetail) => void;
  onBillingRefresh?: () => void;
  feedback: BillingFeedback;
}

export function CreditPacksTab({
  walletDetail,
  fallbackWallet,
  creditPacks,
  entitlements,
  onWalletChange,
  onBillingRefresh,
  feedback,
}: CreditPacksTabProps) {
  return (
    <div className="space-y-6">
      <WalletBucketsSummary wallet={walletDetail ?? fallbackWallet} />

      {creditPacks && (
        <CreditPackGrid
          creditPacks={creditPacks}
          onBillingRefresh={onBillingRefresh}
          feedback={feedback}
        />
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <PromoCodeForm onWalletChange={onWalletChange} feedback={feedback} />
        <AutoDegradeToggle
          walletDetail={walletDetail}
          isAllowed={Boolean(entitlements?.allowAutoDegradeTts)}
          onWalletChange={onWalletChange}
          feedback={feedback}
        />
      </div>

      <AutoTopupSection
        walletDetail={walletDetail}
        isAllowed={Boolean(entitlements?.allowAutoTopup)}
        onWalletChange={onWalletChange}
        feedback={feedback}
      />
    </div>
  );
}
