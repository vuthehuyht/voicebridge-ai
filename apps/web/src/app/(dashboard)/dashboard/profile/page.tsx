"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, Loader2, RefreshCw, Wallet } from "lucide-react";
import { AvatarUploader } from "@/components/profile/avatar-uploader";
import { BillingInfoForm } from "@/components/profile/billing-info-form";
import { ChangePasswordForm } from "@/components/profile/change-password-form";
import { DeleteAccountSection } from "@/components/profile/delete-account-section";
import { ProfileBasicForm } from "@/components/profile/profile-basic-form";
import { apiErrorMessage } from "@/lib/api-base";
import { cancelPendingRefreshes, patchAuthSessionUser } from "@/lib/auth-refresh";
import { clearAuthSession } from "@/lib/auth-storage";
import { getCurrentLocale } from "@/lib/i18n/locale-store";
import { profileMessages } from "@/lib/i18n/messages/profile";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { translateFromDictionary } from "@/lib/i18n/translate";
import { type UserMe, getMe } from "@/lib/user-api";
import { formatCredits } from "@/lib/utils";

export default function ProfilePage() {
  const t = useDomainTranslator(profileMessages);
  const router = useRouter();
  const [user, setUser] = useState<UserMe | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const fetchProfile = useCallback(async () => {
    setIsLoading(true);
    setLoadError(null);
    try {
      const data = await getMe();
      setUser(data);
      patchAuthSessionUser({
        fullName: data.fullName,
        avatarUrl: data.avatarUrl,
        defaultSourceLang: data.defaultSourceLang,
        defaultTargetLangs: data.defaultTargetLangs,
        timezone: data.timezone,
      });
    } catch (err) {
      setLoadError(
        apiErrorMessage(
          err,
          translateFromDictionary(profileMessages, getCurrentLocale(), "profilePage.loadError")
        )
      );
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void fetchProfile();
  }, [fetchProfile]);

  const handleUserUpdated = (nextUser: UserMe) => {
    setUser(nextUser);
    patchAuthSessionUser({
      fullName: nextUser.fullName,
      avatarUrl: nextUser.avatarUrl,
      defaultSourceLang: nextUser.defaultSourceLang,
      defaultTargetLangs: nextUser.defaultTargetLangs,
      timezone: nextUser.timezone,
    });
  };

  const handleAvatarUpdated = (nextAvatarUrl: string) => {
    setUser((prev) => (prev ? { ...prev, avatarUrl: nextAvatarUrl } : prev));
    patchAuthSessionUser({ avatarUrl: nextAvatarUrl });
  };

  const formattedBalance = user?.wallet
    ? formatCredits(Number(user.wallet.balance))
    : null;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <Link
            href="/dashboard"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>{t("profilePage.backToStudio")}</span>
          </Link>
          <h1 className="mt-1.5 text-2xl font-bold tracking-tight text-foreground">
            {t("profilePage.title")}
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {t("profilePage.subtitle")}
          </p>
        </div>

        {formattedBalance && (
          <div className="inline-flex items-center gap-2.5 self-start rounded-2xl border border-indigo-200 bg-indigo-50/70 px-4 py-2.5 sm:self-auto">
            <Wallet className="h-4 w-4 text-indigo-600" />
            <div className="leading-tight">
              <p className="text-[11px] font-medium text-indigo-700/80">
                {t("profilePage.walletBalanceLabel")}
              </p>
              <p className="text-sm font-bold text-indigo-950">
                {formattedBalance}
              </p>
            </div>
          </div>
        )}
      </div>

      {isLoading && (
        <div
          data-testid="profile-loading"
          className="flex items-center justify-center gap-2 rounded-2xl border border-border bg-card py-16 text-sm text-muted-foreground"
        >
          <Loader2 className="h-5 w-5 animate-spin text-indigo-600" />
          <span>{t("profilePage.loading")}</span>
        </div>
      )}

      {!isLoading && loadError && (
        <div
          role="alert"
          className="flex flex-col items-start justify-between gap-3 rounded-2xl border border-destructive/30 bg-destructive/5 p-6 sm:flex-row sm:items-center"
        >
          <div>
            <p className="text-sm font-semibold text-destructive">
              {t("profilePage.loadErrorHeading")}
            </p>
            <p className="mt-0.5 text-xs text-muted-foreground">{loadError}</p>
          </div>
          <button
            type="button"
            onClick={() => void fetchProfile()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-background px-3.5 py-2 text-xs font-semibold text-foreground transition-colors hover:bg-muted"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>{t("profilePage.retryBtn")}</span>
          </button>
        </div>
      )}

      {!isLoading && user && (
        <div className="space-y-6">
          <AvatarUploader
            fullName={user.fullName}
            email={user.email}
            avatarUrl={user.avatarUrl}
            onAvatarUpdated={handleAvatarUpdated}
          />
          <ProfileBasicForm user={user} onUpdated={handleUserUpdated} />
          <BillingInfoForm user={user} onUpdated={handleUserUpdated} />
          <ChangePasswordForm
            onPasswordChanged={() => {
              cancelPendingRefreshes();
              clearAuthSession();
              router.replace("/login?passwordChanged=1");
            }}
          />
          <DeleteAccountSection
            email={user.email}
            walletBalance={formattedBalance}
            onAccountDeleted={() => {
              cancelPendingRefreshes();
              clearAuthSession();
              router.replace("/login?deleted=1");
            }}
          />
        </div>
      )}
    </div>
  );
}
