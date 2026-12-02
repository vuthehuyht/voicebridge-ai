"use client";

import React, { useState } from "react";
import { Lock, ShieldCheck } from "lucide-react";
import { apiErrorMessage } from "@/lib/api-base";
import { cn } from "@/lib/utils";
import { type WalletDetail, updateWalletSettings } from "@/lib/wallet-api";
import type { BillingFeedback } from "./billing-feedback";

interface AutoDegradeToggleProps {
  walletDetail: WalletDetail | null;
  /** PRO+ entitlement; the switch stays visible but disabled below PRO. */
  isAllowed: boolean;
  onWalletChange: (wallet: WalletDetail) => void;
  feedback: BillingFeedback;
}

export function AutoDegradeToggle({
  walletDetail,
  isAllowed,
  onWalletChange,
  feedback,
}: AutoDegradeToggleProps) {
  const [isSaving, setIsSaving] = useState(false);
  const isEnabled = Boolean(walletDetail?.autoDegradeTts);

  const handleToggle = async () => {
    if (!walletDetail) {
      return;
    }
    setIsSaving(true);
    feedback.clear();
    try {
      const updated = await updateWalletSettings(!walletDetail.autoDegradeTts);
      onWalletChange(updated);
      feedback.showStatus(
        updated.autoDegradeTts
          ? "Đã bật tự động hạ cấp TTS sang Text-only khi ví còn dưới 1 phút."
          : "Đã tắt tự động hạ cấp TTS."
      );
    } catch (error) {
      feedback.showError(apiErrorMessage(error, "Không thể cập nhật cài đặt bảo vệ ví lúc này."));
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <section className="rounded-2xl border border-border bg-card p-5 shadow-sm">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-emerald-600" />
          <h2 className="text-sm font-bold text-foreground">Bảo vệ chi phí (Auto Degrade TTS)</h2>
        </div>
        {!isAllowed && (
          <span className="inline-flex items-center gap-1 rounded bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-700">
            <Lock className="h-3 w-3" />
            PRO+
          </span>
        )}
      </div>
      <p className="mt-1 text-xs text-muted-foreground">
        Tự động hạ từ giọng nói TTS xuống chỉ phụ đề văn bản khi số dư ví còn dưới 1 phút để kéo
        dài thời lượng cuộc họp.
      </p>
      <div className="mt-4 flex items-center justify-between">
        <span className="text-xs font-semibold text-foreground">
          Trạng thái: {isEnabled ? "Đang bật" : "Đang tắt"}
        </span>
        <button
          type="button"
          role="switch"
          aria-label="Tự động hạ cấp TTS"
          aria-checked={isEnabled}
          disabled={!isAllowed || isSaving || !walletDetail}
          onClick={() => void handleToggle()}
          className={cn(
            "relative inline-flex h-6 w-11 shrink-0 rounded-full border-2 border-transparent transition-colors disabled:cursor-not-allowed disabled:opacity-50",
            isEnabled ? "bg-indigo-600" : "bg-slate-200"
          )}
        >
          <span
            className={cn(
              "pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow transition",
              isEnabled ? "translate-x-5" : "translate-x-0"
            )}
          />
        </button>
      </div>
    </section>
  );
}
