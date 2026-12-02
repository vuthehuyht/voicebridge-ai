"use client";

import React from "react";
import { Coins, Crown, History, ReceiptText, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";

export type BillingTab = "plans" | "packs" | "topup-history" | "usage-history";

const BILLING_TABS: { id: BillingTab; label: string; icon: LucideIcon }[] = [
  { id: "plans", label: "Gói dịch vụ", icon: Crown },
  { id: "packs", label: "Mua thêm Credit", icon: Coins },
  { id: "topup-history", label: "Lịch sử nạp tiền", icon: ReceiptText },
  { id: "usage-history", label: "Lịch sử sử dụng", icon: History },
];

interface BillingTabBarProps {
  activeTab: BillingTab;
  onChange: (tab: BillingTab) => void;
}

export function BillingTabBar({ activeTab, onChange }: BillingTabBarProps) {
  return (
    <div
      role="tablist"
      aria-label="Mục thanh toán và ví Credit"
      className="inline-flex flex-wrap rounded-xl border border-border bg-card p-1 shadow-sm"
    >
      {BILLING_TABS.map(({ id, label, icon: Icon }) => (
        <button
          key={id}
          type="button"
          role="tab"
          aria-selected={activeTab === id}
          onClick={() => onChange(id)}
          className={cn(
            "inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition-all",
            activeTab === id
              ? "bg-indigo-600 text-white shadow-sm"
              : "text-muted-foreground hover:text-foreground"
          )}
        >
          <Icon className="h-3.5 w-3.5" />
          <span>{label}</span>
        </button>
      ))}
    </div>
  );
}
