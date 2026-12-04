"use client";

import React, { Suspense, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { AudioTechHero } from "@/components/auth/audio-tech-hero";
import { LoginForm, type LoginFormData } from "@/components/auth/login-form";
import { ApiError, apiErrorMessage } from "@/lib/api-base";
import { ERROR_CODES } from "@/lib/errors/error-codes";
import { loginHost } from "@/lib/auth-api";
import { saveAuthSession } from "@/lib/auth-storage";
import { authMessages } from "@/lib/i18n/messages/auth";
import { useDomainTranslator } from "@/lib/i18n/provider";

function LoginPageContent() {
  const t = useDomainTranslator(authMessages);
  const router = useRouter();
  const searchParams = useSearchParams();
  const [serverError, setServerError] = useState<string | null>(null);
  const [unconfirmedEmail, setUnconfirmedEmail] = useState<string | null>(null);

  const isVerified = searchParams.get("verified") === "1";
  const isPasswordReset = searchParams.get("reset") === "success";
  const isAccountDeleted = searchParams.get("deleted") === "1";
  const initialEmail = searchParams.get("email") ?? "";
  const infoBanner = isVerified
    ? t("login.bannerVerified")
    : isPasswordReset
      ? t("login.bannerReset")
      : isAccountDeleted
        ? t("login.bannerDeleted")
        : null;

  const handleLoginSuccess = async (data: LoginFormData) => {
    setServerError(null);
    setUnconfirmedEmail(null);

    try {
      const response = await loginHost({
        email: data.email,
        password: data.password,
        rememberMe: Boolean(data.rememberMe),
      });

      saveAuthSession(
        {
          tokens: response.tokens,
          user: response.user,
        },
        Boolean(data.rememberMe)
      );

      router.push("/dashboard");
    } catch (error) {
      if (error instanceof ApiError && error.code === ERROR_CODES.USER_NOT_CONFIRMED) {
        setUnconfirmedEmail(data.email);
      }
      setServerError(apiErrorMessage(error, t("login.networkError")));
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 min-h-[560px]">
      {/* Left Column: Audio Technology Brand Hero with Live Waveform & Metrics */}
      <AudioTechHero variant="login" className="w-full" />

      {/* Right Column: Clean SaaS Login Form */}
      <div className="flex items-center justify-center bg-card px-6 pt-12 pb-6 sm:px-10 sm:pt-16 sm:pb-8">
        <LoginForm
          onSubmitSuccess={handleLoginSuccess}
          serverError={serverError}
          serverErrorAction={
            unconfirmedEmail ? (
              <Link
                href={`/verify-otp?email=${encodeURIComponent(unconfirmedEmail)}`}
                className="inline-block font-semibold underline underline-offset-2 hover:opacity-80"
              >
                {t("login.verifyOtpNowLink")}
              </Link>
            ) : undefined
          }
          infoBanner={infoBanner}
          initialEmail={initialEmail}
        />
      </div>
    </div>
  );
}

export default function LoginPage() {
  const t = useDomainTranslator(authMessages);
  return (
    <Suspense
      fallback={
        <div className="grid grid-cols-1 lg:grid-cols-2 min-h-[560px]">
          <AudioTechHero variant="login" className="w-full" />
          <div className="flex items-center justify-center p-6 sm:p-10 bg-card text-sm text-muted-foreground">
            {t("login.loadingFallback")}
          </div>
        </div>
      }
    >
      <LoginPageContent />
    </Suspense>
  );
}
