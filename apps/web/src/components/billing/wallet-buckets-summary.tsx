"use client";

import React from "react";
import type { WalletSummary } from "@/lib/user-api";
import type { WalletDetail } from "@/lib/wallet-api";
import { formatCredits, formatDateVi, parseDecimalNumber } from "@/lib/utils";

interface WalletBucketsSummaryProps {
  /** Full wallet detail when loaded, else the lighter /users/me wallet summary. */
  wallet: WalletDetail | WalletSummary | null;
}

export function WalletBucketsSummary({ wallet }: WalletBucketsSummaryProps) {
  if (!wallet) {
    return (
      <section className="rounded-2xl border border-border bg-card p-6 text-xs text-muted-foreground shadow-sm">
        Không thể hiển thị số dư ví Credit 3 ngăn lúc này. Vui lòng bấm Thử lại ở phía trên.
      </section>
    );
  }

  const totalCredits = parseDecimalNumber(
    "totalCredits" in wallet ? wallet.totalCredits : wallet.balance,
    0
  );
  const promoExpiry = formatDateVi(wallet.promoExpiresAt);
  const planExpiry = formatDateVi(wallet.planCreditsExpiresAt);

  return (
    <section className="rounded-2xl border border-border bg-card p-6 shadow-sm">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-base font-bold text-foreground">Tổng số dư ví Credit 3 ngăn</h2>
          <p className="text-xs text-muted-foreground">
            Thứ tự trừ nguyên tử: Khuyến mãi → Gói tháng → Nạp thêm (không hết hạn).
          </p>
        </div>
        <p className="text-2xl font-bold text-indigo-700 tabular-nums">
          {formatCredits(totalCredits)}
        </p>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="rounded-xl border border-amber-200 bg-amber-50/50 p-4">
          <p className="text-xs font-semibold text-amber-800">Ngăn 1 · Khuyến mãi</p>
          <p className="mt-1 text-lg font-bold text-foreground tabular-nums">
            {formatCredits(parseDecimalNumber(wallet.promoCredits, 0))}
          </p>
          <p className="mt-0.5 text-[11px] text-muted-foreground">
            {promoExpiry ? `Hết hạn: ${promoExpiry}` : "Chưa có hạn dùng"}
          </p>
        </div>

        <div className="rounded-xl border border-sky-200 bg-sky-50/50 p-4">
          <p className="text-xs font-semibold text-sky-800">Ngăn 2 · Gói tháng</p>
          <p className="mt-1 text-lg font-bold text-foreground tabular-nums">
            {formatCredits(parseDecimalNumber(wallet.planCredits, 0))}
          </p>
          <p className="mt-0.5 text-[11px] text-muted-foreground">
            {planExpiry ? `Reset vào: ${planExpiry}` : "Theo chu kỳ gói trả phí"}
          </p>
        </div>

        <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-4">
          <p className="text-xs font-semibold text-emerald-800">Ngăn 3 · Nạp thêm</p>
          <p className="mt-1 text-lg font-bold text-foreground tabular-nums">
            {formatCredits(parseDecimalNumber(wallet.topupCredits, 0))}
          </p>
          <p className="mt-0.5 text-[11px] text-muted-foreground">
            Bảo toàn 100%, không bao giờ hết hạn
          </p>
        </div>
      </div>
    </section>
  );
}
