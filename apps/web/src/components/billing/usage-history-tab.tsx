"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { apiErrorMessage } from "@/lib/api-base";
import { cn, formatCredits, formatDateTimeVi, parseDecimalNumber } from "@/lib/utils";
import {
  type SessionBreakdownResponse,
  type UsageHistoryItem,
  getSessionBreakdown,
  listUsageHistory,
} from "@/lib/wallet-api";
import type { BillingFeedback } from "./billing-feedback";
import { SessionBreakdownModal } from "./session-breakdown-modal";

interface UsageHistoryTabProps {
  /** Bumped by the page's Retry button to refetch. */
  reloadNonce: number;
  feedback: BillingFeedback;
}

export function UsageHistoryTab({ reloadNonce, feedback }: UsageHistoryTabProps) {
  const [items, setItems] = useState<UsageHistoryItem[]>([]);
  const [filterEvent, setFilterEvent] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [breakdown, setBreakdown] = useState<SessionBreakdownResponse | null>(null);
  const [isLoadingBreakdown, setIsLoadingBreakdown] = useState(false);
  const { showError } = feedback;

  useEffect(() => {
    let cancelled = false;
    const fetchUsage = async () => {
      setIsLoading(true);
      try {
        const res = await listUsageHistory({
          eventType: filterEvent || undefined,
          page: 1,
          limit: 25,
        });
        if (!cancelled) {
          setItems(res.items);
        }
      } catch (err) {
        if (!cancelled) {
          showError(apiErrorMessage(err, "Không thể tải lịch sử sử dụng Credit."));
        }
      } finally {
        if (!cancelled) {
          setIsLoading(false);
        }
      }
    };
    void fetchUsage();
    return () => {
      cancelled = true;
    };
  }, [filterEvent, reloadNonce, showError]);

  const closeBreakdown = useCallback(() => setBreakdown(null), []);

  const handleOpenBreakdown = async (roomId: string) => {
    setIsLoadingBreakdown(true);
    feedback.clearError();
    try {
      setBreakdown(await getSessionBreakdown(roomId));
    } catch (error) {
      feedback.showError(apiErrorMessage(error, "Không thể tải bảng kê đối soát phiên dịch."));
    } finally {
      setIsLoadingBreakdown(false);
    }
  };

  return (
    <>
      <section className="rounded-2xl border border-border bg-card p-6 shadow-sm">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-base font-bold text-foreground">Lịch sử Sử dụng Credit</h2>
            <p className="text-xs text-muted-foreground">
              Sổ cái bất biến ghi nhận chi tiết từng đợt cấp, khấu trừ phiên dịch và hết hạn
              Credit.
            </p>
          </div>
          <select
            aria-label="Lọc sự kiện sổ cái"
            value={filterEvent}
            onChange={(e) => setFilterEvent(e.target.value)}
            className="h-9 rounded-lg border border-border bg-background px-3 text-xs text-foreground"
          >
            <option value="">Tất cả sự kiện</option>
            <option value="ROOM_USAGE">Phiên dịch (ROOM_USAGE)</option>
            <option value="AI_SUMMARY">AI Summary</option>
            <option value="GRANT_PLAN">Cấp gói tháng</option>
            <option value="GRANT_TOPUP">Nạp thêm Credit</option>
            <option value="GRANT_PROMO">Khuyến mãi</option>
            <option value="CREDIT_EXPIRED">Hết hạn Credit</option>
          </select>
        </div>

        {isLoading ? (
          <div className="flex items-center justify-center py-12 text-xs text-muted-foreground">
            <Loader2 className="mr-2 h-4 w-4 animate-spin" />
            Đang tải sổ cái Credit...
          </div>
        ) : items.length === 0 ? (
          <p className="py-10 text-center text-xs text-muted-foreground">
            Chưa có biến động Credit nào.
          </p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border text-[11px] uppercase text-muted-foreground">
                <tr>
                  <th className="py-2.5 pr-4">Thời gian</th>
                  <th className="py-2.5 pr-4">Sự kiện</th>
                  <th className="py-2.5 pr-4">Mô tả</th>
                  <th className="py-2.5 pr-4 text-right">Biến động</th>
                  <th className="py-2.5 pr-4 text-right">Số dư sau</th>
                  <th className="py-2.5 text-right">Chi tiết</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {items.map((entry) => {
                  const delta = parseDecimalNumber(entry.creditsDelta);
                  const roomId = entry.eventType === "ROOM_USAGE" ? entry.referenceId : null;
                  return (
                    <tr key={entry.id}>
                      <td className="py-3 pr-4 text-muted-foreground">
                        {formatDateTimeVi(entry.createdAt)}
                      </td>
                      <td className="py-3 pr-4">
                        <span className="rounded bg-muted px-2 py-0.5 text-[10px] font-semibold text-foreground">
                          {entry.eventType}
                        </span>
                      </td>
                      <td className="py-3 pr-4 text-foreground">{entry.description}</td>
                      <td
                        className={cn(
                          "py-3 pr-4 text-right tabular-nums font-semibold",
                          delta >= 0 ? "text-emerald-700" : "text-destructive"
                        )}
                      >
                        {delta >= 0 ? "+" : ""}
                        {formatCredits(delta)}
                      </td>
                      <td className="py-3 pr-4 text-right tabular-nums font-medium">
                        {formatCredits(parseDecimalNumber(entry.balanceAfter))}
                      </td>
                      <td className="py-3 text-right">
                        {roomId ? (
                          <button
                            type="button"
                            disabled={isLoadingBreakdown}
                            onClick={() => void handleOpenBreakdown(roomId)}
                            className="rounded-lg border border-border px-2.5 py-1 text-[11px] font-semibold text-indigo-700 hover:bg-indigo-50"
                          >
                            Đối soát
                          </button>
                        ) : (
                          <span className="text-muted-foreground">—</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {breakdown && <SessionBreakdownModal breakdown={breakdown} onClose={closeBreakdown} />}
    </>
  );
}
