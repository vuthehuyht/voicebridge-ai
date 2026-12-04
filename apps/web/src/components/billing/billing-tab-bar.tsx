"use client";

import React from "react";
import { Coins, Crown, History, ReceiptText, type LucideIcon } from "lucide-react";
import { billingMessages, type BillingMessageKey } from "@/lib/i18n/messages/billing";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { cn } from "@/lib/utils";

export type BillingTab = "plans" | "packs" | "topup-history" | "usage-history";

const BILLING_TABS: { id: BillingTab; labelKey: BillingMessageKey; icon: LucideIcon }[] = [
  { id: "plans", labelKey: "tabs.plans", icon: Crown },
  { id: "packs", labelKey: "tabs.packs", icon: Coins },
  { id: "topup-history", labelKey: "tabs.topupHistory", icon: ReceiptText },
  { id: "usage-history", labelKey: "tabs.usageHistory", icon: History },
];

interface BillingTabBarProps {
  activeTab: BillingTab;
  onChange: (tab: BillingTab) => void;
}

export function BillingTabBar({ activeTab, onChange }: BillingTabBarProps) {
  const t = useDomainTranslator(billingMessages);
  return (
    <div
      role="tablist"
      aria-label={t("tabs.ariaLabel")}
      className="inline-flex flex-wrap rounded-xl border border-border bg-card p-1 shadow-sm"
    >
      {BILLING_TABS.map(({ id, labelKey, icon: Icon }) => (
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
          <span>{t(labelKey)}</span>
        </button>
      ))}
    </div>
  );
}
