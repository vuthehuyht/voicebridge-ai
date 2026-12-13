"use client";

import React, { useCallback, useEffect, useState } from "react";
import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { RefreshCw } from "lucide-react";
import type { CreateRoomFormPayload } from "@/components/dashboard/create-room-card";
import type { WalletBuckets } from "@/components/dashboard/wallet-card";
import { VietQrPaymentModal } from "@/components/billing/vietqr-payment-modal";
import { useDashboardSession } from "@/components/dashboard/dashboard-session-context";
import {
  CreateRoomCardSkeleton,
  RecentRoomsListSkeleton,
  WalletCardSkeleton,
} from "@/components/dashboard/dashboard-skeleton";
import type { RecentRoomItem } from "@/components/dashboard/recent-rooms-list";
import { apiErrorMessage } from "@/lib/api-base";
import { getCurrentLocale } from "@/lib/i18n/locale-store";
import { dashboardMessages } from "@/lib/i18n/messages/dashboard";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { translateFromDictionary } from "@/lib/i18n/translate";
import {
  DEFAULT_FREE_ENTITLEMENTS,
  PLAN_CODE,
  ROOM_MODE,
  type CreditPackItem,
  type PlanEntitlements,
  listCreditPacks,
} from "@/lib/plan-api";
import { sortCreditPacksByOrder } from "@/lib/plan-display";
import { type RoomItem, createRoom, listRooms } from "@/lib/room-api";
import { redirectToStripeCheckout } from "@/lib/stripe-checkout";
import { getMe } from "@/lib/user-api";
import { formatCredits, parseDecimalNumber } from "@/lib/utils";
import { createWalletTopupCheckout, type WalletCheckoutResponse } from "@/lib/wallet-api";

const WalletCard = dynamic(
  () => import("@/components/dashboard/wallet-card").then((mod) => mod.WalletCard),
  { loading: () => <WalletCardSkeleton /> }
);

const CreateRoomCard = dynamic(
  () =>
    import("@/components/dashboard/create-room-card").then((mod) => mod.CreateRoomCard),
  { loading: () => <CreateRoomCardSkeleton /> }
);

const RecentRoomsList = dynamic(
  () =>
    import("@/components/dashboard/recent-rooms-list").then(
      (mod) => mod.RecentRoomsList
    ),
  { loading: () => <RecentRoomsListSkeleton /> }
);

const INITIAL_PREVIEW_ROOMS: RecentRoomItem[] = [
  {
    id: "rm-9104",
    code: "RM-9104",
    title: "Client Sync APAC",
    mode: "1-on-1",
    langs: "EN -> VI",
    status: "LIVE",
    duration: "12m 00s",
    cost: "90 Cr",
  },
  {
    id: "rm-8492",
    code: "RM-8492",
    title: "Tech Summit 2026 Keynote",
    mode: "Broadcast",
    langs: "VI -> EN, JA, KO (+2)",
    status: "ENDED",
    duration: "45m 10s",
    cost: "678 Cr",
  },
];

const EMPTY_BUCKETS: WalletBuckets = {
  promoCredits: 0,
  promoExpiresAt: null,
  planCredits: 0,
  planCreditsExpiresAt: null,
  topupCredits: 0,
};

function roomControlPath(roomId: string): string {
  return `/dashboard/rooms/${encodeURIComponent(roomId)}`;
}

function roomHistoryPath(roomId: string): string {
  return `${roomControlPath(roomId)}/history`;
}

function mapRoomToRecentItem(room: RoomItem): RecentRoomItem {
  const sourceShort = room.sourceLang.split("-")[0].toUpperCase();
  const targetPreview = room.targetLangs
    .slice(0, 2)
    .map((code) => code.split("-")[0].toUpperCase())
    .join(", ");
  const extraCount =
    room.targetLangs.length > 2 ? ` (+${room.targetLangs.length - 2})` : "";
  const mins = Math.floor(room.totalDurationSec / 60);
  const secs = room.totalDurationSec % 60;
  return {
    id: room.roomId,
    code: room.roomCode,
    title: room.title,
    mode: room.mode === ROOM_MODE.BROADCAST ? "Broadcast" : "1-on-1",
    langs: `${sourceShort} -> ${targetPreview}${extraCount}`,
    status: room.status === "ENDED" || room.status === "CLOSED" ? "ENDED" : "LIVE",
    duration: `${String(mins).padStart(2, "0")}m ${String(secs).padStart(2, "0")}s`,
    cost: formatCredits(parseDecimalNumber(room.totalCreditsUsed, 0)),
  };
}

export default function DashboardPage() {
  const t = useDomainTranslator(dashboardMessages);
  const router = useRouter();
  const session = useDashboardSession();
  const displayName =
    session?.user.fullName?.trim() || session?.user.email || "Host";

  // Fail-closed defaults (0 Cr, FREE entitlements) until GET /api/v1/users/me resolves.
  const [balance, setBalance] = useState<number>(0);
  const [buckets, setBuckets] = useState<WalletBuckets>(EMPTY_BUCKETS);
  const [planCode, setPlanCode] = useState<string>(PLAN_CODE.FREE);
  const [planName, setPlanName] = useState<string>("Free");
  const [topupBonusPct, setTopupBonusPct] = useState<number>(0);
  const [entitlements, setEntitlements] = useState<PlanEntitlements>(
    DEFAULT_FREE_ENTITLEMENTS
  );
  const [creditPacks, setCreditPacks] = useState<CreditPackItem[] | undefined>(undefined);
  const [autoTopUp, setAutoTopUp] = useState<boolean>(false);
  const [isAccountLoading, setIsAccountLoading] = useState<boolean>(
    Boolean(session?.tokens.accessToken)
  );
  const [accountError, setAccountError] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState<number>(0);
  const [rooms, setRooms] = useState<RecentRoomItem[]>(INITIAL_PREVIEW_ROOMS);
  const [notice, setNotice] = useState<string | null>(null);
  const [vietqrSession, setVietqrSession] = useState<WalletCheckoutResponse | null>(null);
  const [vietqrPackCode, setVietqrPackCode] = useState<string | null>(null);
  const [isRegeneratingVietqr, setIsRegeneratingVietqr] = useState<boolean>(false);

  const handleRetryAccount = useCallback(() => {
    setReloadNonce((prev) => prev + 1);
  }, []);

  useEffect(() => {
    if (!session?.tokens.accessToken) {
      setIsAccountLoading(false);
      return;
    }

    let cancelled = false;
    const loadAccountSnapshot = async () => {
      setIsAccountLoading(true);
      setAccountError(null);
      try {
        const [me, packsResp, roomsResp] = await Promise.all([
          getMe(),
          listCreditPacks().catch(() => null),
          listRooms({ limit: 20 }).catch(() => null),
        ]);
        if (cancelled) {
          return;
        }
        if (roomsResp) {
          setRooms(roomsResp.items.map(mapRoomToRecentItem));
        }
        if (me.wallet) {
          setBalance(
            parseDecimalNumber(me.wallet.totalCredits ?? me.wallet.balance, 0)
          );
          setBuckets({
            promoCredits: parseDecimalNumber(me.wallet.promoCredits, 0),
            promoExpiresAt: me.wallet.promoExpiresAt ?? null,
            planCredits: parseDecimalNumber(me.wallet.planCredits, 0),
            planCreditsExpiresAt: me.wallet.planCreditsExpiresAt ?? null,
            topupCredits: parseDecimalNumber(me.wallet.topupCredits, 0),
          });
          setAutoTopUp(me.wallet.autoTopupEnabled);
        }
        if (me.subscription) {
          setPlanCode(me.subscription.planCode);
          setPlanName(me.subscription.planName);
        }
        if (me.entitlements) {
          setEntitlements(me.entitlements);
        }
        if (packsResp) {
          setTopupBonusPct(packsResp.topupBonusPct);
          setCreditPacks(sortCreditPacksByOrder(packsResp.packs));
        }
      } catch (error) {
        if (cancelled) {
          return;
        }
        setAccountError(
          apiErrorMessage(
            error,
            translateFromDictionary(dashboardMessages, getCurrentLocale(), "page.syncAccountError")
          )
        );
      } finally {
        if (!cancelled) {
          setIsAccountLoading(false);
        }
      }
    };

    void loadAccountSnapshot();
    return () => {
      cancelled = true;
    };
  }, [session?.tokens.accessToken, reloadNonce]);

  const handleTopUpConfirm = async (
    credits: number,
    method: "stripe" | "vietqr",
    packCode: string
  ) => {
    setNotice(null);
    const provider = method === "vietqr" ? "VIETQR" : "STRIPE";
    try {
      const checkout = await createWalletTopupCheckout(packCode, { provider });
      if (provider === "VIETQR" || checkout.provider === "VIETQR") {
        setVietqrPackCode(packCode);
        setVietqrSession(checkout);
        return;
      }
      setNotice(
        t("page.topupQueuedNotice", {
          amount: formatCredits(credits),
        })
      );
      if (checkout.checkoutUrl) {
        redirectToStripeCheckout(checkout.checkoutUrl);
      }
    } catch (error) {
      setNotice(apiErrorMessage(error, t("page.topupCheckoutError")));
    }
  };

  const handleRegenerateVietqr = async () => {
    if (!vietqrPackCode || isRegeneratingVietqr) {
      return;
    }
    setIsRegeneratingVietqr(true);
    try {
      const checkout = await createWalletTopupCheckout(vietqrPackCode, { provider: "VIETQR" });
      setVietqrSession(checkout);
    } catch (error) {
      setNotice(apiErrorMessage(error, t("page.topupCheckoutError")));
    } finally {
      setIsRegeneratingVietqr(false);
    }
  };

  const handleToggleAutoTopUp = (nextValue: boolean) => {
    setAutoTopUp(nextValue);
    setNotice(
      t("page.autoTopupNotice", {
        status: nextValue ? t("page.statusOn") : t("page.statusOff"),
      })
    );
  };

  const handleCreateRoom = async (payload: CreateRoomFormPayload) => {
    const resolvedTitle = payload.title.trim() || t("page.defaultRoomTitle");
    try {
      const created = await createRoom({
        title: resolvedTitle,
        mode: payload.mode,
        sourceLang: payload.sourceLang,
        targetLangs: payload.targetLangs,
        passcode: payload.passcode ?? null,
        allowListenerDownload: payload.allowTranscriptDownload,
      });
      // The Host lands in the room's IDLE lobby (Mic Check + QR share) instead of the dashboard.
      router.push(roomControlPath(created.roomId));
    } catch (error) {
      setNotice(apiErrorMessage(error, t("page.createRoomError")));
    }
  };

  const handleRoomAction = (room: RecentRoomItem) => {
    router.push(room.status === "ENDED" ? roomHistoryPath(room.id) : roomControlPath(room.id));
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-foreground">
            {t("page.greeting", { name: displayName })}
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">{t("page.subtitle")}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2 self-start">
          <div className="inline-flex items-center gap-2 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3.5 py-1.5 text-xs font-semibold text-emerald-700">
            <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-500" />
            <span>AWS Realtime Pipeline · &lt; 500ms</span>
          </div>
        </div>
      </div>

      {accountError && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs font-medium text-destructive"
        >
          <span>{accountError}</span>
          <button
            type="button"
            onClick={handleRetryAccount}
            className="inline-flex items-center gap-1.5 rounded-lg border border-destructive/30 bg-background px-3 py-1.5 text-xs font-semibold text-destructive hover:bg-destructive/5"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>{t("page.retryBtn")}</span>
          </button>
        </div>
      )}

      {notice && (
        <div
          role="status"
          className="flex items-center justify-between gap-4 rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-3 text-xs font-medium text-indigo-800"
        >
          <span>{notice}</span>
          <button
            type="button"
            onClick={() => setNotice(null)}
            className="shrink-0 font-semibold text-indigo-700 hover:underline"
          >
            {t("page.closeBtn")}
          </button>
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="lg:col-span-4">
          {isAccountLoading ? (
            <WalletCardSkeleton />
          ) : (
            <WalletCard
              balance={balance}
              buckets={buckets}
              planCode={planCode}
              planName={planName}
              topupBonusPct={topupBonusPct}
              creditPacks={creditPacks}
              allowBroadcast={entitlements.allowedRoomModes.includes(ROOM_MODE.BROADCAST)}
              allowAutoTopup={entitlements.allowAutoTopup}
              autoTopUp={autoTopUp}
              onToggleAutoTopUp={handleToggleAutoTopUp}
              onTopUpConfirm={handleTopUpConfirm}
              onViewBilling={() => router.push("/dashboard/billing")}
            />
          )}
        </div>

        <div className="lg:col-span-8">
          {isAccountLoading ? (
            <CreateRoomCardSkeleton />
          ) : (
            <CreateRoomCard
              initialSourceLang={session?.user.defaultSourceLang}
              initialTargetLangs={session?.user.defaultTargetLangs}
              planCode={planCode}
              entitlements={entitlements}
              onCreateRoom={handleCreateRoom}
            />
          )}
        </div>
      </div>

      <RecentRoomsList rooms={rooms} onRoomAction={handleRoomAction} />

      <VietQrPaymentModal
        session={vietqrSession}
        onClose={() => {
          setVietqrSession(null);
          setVietqrPackCode(null);
        }}
        onPaid={() => {
          setReloadNonce((prev) => prev + 1);
        }}
        onRegenerate={vietqrPackCode ? () => void handleRegenerateVietqr() : undefined}
        isRegenerating={isRegeneratingVietqr}
      />
    </div>
  );
}
