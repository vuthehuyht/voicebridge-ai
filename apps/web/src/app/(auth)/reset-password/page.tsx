"use client";

import React, { Suspense, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { SecurityBrandHero } from "@/components/auth/security-brand-hero";
import {
  ResetPasswordForm,
  type ResetPasswordFormData,
} from "@/components/auth/reset-password-form";
import { ApiError, apiErrorMessage } from "@/lib/api-base";
import { forgotPassword, resetPassword } from "@/lib/auth-api";
import { ERROR_CODES } from "@/lib/errors/error-codes";
import { readRetryAfterSeconds } from "@/lib/errors/error-messages";
import { authMessages, type AuthMessageKey } from "@/lib/i18n/messages/auth";
import { useDomainTranslator } from "@/lib/i18n/provider";

function getResetErrorMessage(
  err: unknown,
  t: ReturnType<typeof useDomainTranslator<AuthMessageKey>>
): string {
  if (err instanceof ApiError && err.code === ERROR_CODES.VALIDATION_ERROR) {
    return t("reset.validationError");
  }
  return apiErrorMessage(err, t("reset.networkError"));
}

function ResetPasswordContent() {
  const t = useDomainTranslator(authMessages);
  const router = useRouter();
  const searchParams = useSearchParams();
  const email = (searchParams.get("email") ?? "").trim().toLowerCase();
  const [serverError, setServerError] = useState<string | null>(null);
  const [infoBanner, setInfoBanner] = useState<string | null>(null);

  const handleResetSubmit = async (data: ResetPasswordFormData) => {
    if (!email) {
      setServerError(t("reset.missingEmailError"));
      return;
    }

    setServerError(null);
    setInfoBanner(null);

    try {
      await resetPassword({
        email,
        otpCode: data.otp,
        newPassword: data.password,
      });
      const params = new URLSearchParams({ reset: "success", email });
      router.push(`/login?${params.toString()}`);
    } catch (err) {
      setServerError(getResetErrorMessage(err, t));
    }
  };

  const handleResendOtp = async (): Promise<number | void> => {
    if (!email) {
      setServerError(t("reset.missingEmailError"));
      return;
    }

    setServerError(null);
    setInfoBanner(null);

    try {
      await forgotPassword({ email });
      setInfoBanner(t("reset.resentBanner"));
      return 60;
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) {
        const retryAfter = readRetryAfterSeconds(err.details) ?? 60;
        setServerError(
          apiErrorMessage(
            err,
            t("reset.rateLimitFallback", { seconds: retryAfter })
          )
        );
        return retryAfter;
      }
      setServerError(getResetErrorMessage(err, t));
      // Send failed: do not make the user wait 60s before they can retry.
      return 0;
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 min-h-[520px]">
      {/* Left Column: Email Verification Info */}
      <SecurityBrandHero
        icon="✉️"
        title={t("reset.heroTitle")}
        description={
          email ? (
            <span>
              {t("reset.heroDescWithEmailPrefix")}{" "}
              <strong className="text-white">{email}</strong>
              {t("reset.heroDescWithEmailSuffix")}
            </span>
          ) : (
            <span>{t("reset.heroDescNoEmail")}</span>
          )
        }
        footerText={
          <span>
            {t("reset.heroFooterPrefix")}{" "}
            <strong className="text-slate-300">{t("reset.heroFooterMinutes")}</strong>.
          </span>
        }
        className="w-full"
      />

      {/* Right Column: Reset Password with OTP Form */}
      <div className="flex items-center justify-center p-6 sm:p-10 bg-card">
        {email ? (
          <ResetPasswordForm
            onSubmitSuccess={handleResetSubmit}
            onResendOtp={handleResendOtp}
            serverError={serverError}
            infoBanner={infoBanner}
          />
        ) : (
          <div className="w-full max-w-[440px] mx-auto space-y-4 text-left">
            <h2 className="text-2xl font-bold tracking-tight text-foreground">
              {t("reset.missingEmailTitle")}
            </h2>
            <p className="text-sm text-muted-foreground">{t("reset.missingEmailDesc")}</p>
            <Link
              href="/forgot-password"
              className="inline-flex h-10 items-center justify-center rounded-lg bg-primary px-4 text-sm font-semibold text-primary-foreground shadow-sm hover:opacity-95"
            >
              {t("reset.backToForgotBtn")}
            </Link>
          </div>
        )}
      </div>
    </div>
  );
}

export default function ResetPasswordPage() {
  const t = useDomainTranslator(authMessages);
  return (
    <Suspense
      fallback={
        <div className="min-h-[520px] flex items-center justify-center bg-card text-muted-foreground text-sm">
          {t("reset.loadingFallback")}
        </div>
      }
    >
      <ResetPasswordContent />
    </Suspense>
  );
}
