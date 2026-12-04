"use client";

import React from "react";
import { useRouter } from "next/navigation";
import { SecurityBrandHero } from "@/components/auth/security-brand-hero";
import { ForgotPasswordForm } from "@/components/auth/forgot-password-form";
import { authMessages } from "@/lib/i18n/messages/auth";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { getSupportEmail } from "@/lib/support-email";

export default function ForgotPasswordPage() {
  const t = useDomainTranslator(authMessages);
  const router = useRouter();

  const handleForgotPasswordSuccess = (email: string) => {
    const searchParams = new URLSearchParams({ email });
    router.push(`/reset-password?${searchParams.toString()}`);
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 min-h-[520px]">
      {/* Left Column: Security Information */}
      <SecurityBrandHero
        icon="🔐"
        title={t("forgot.heroTitle")}
        description={t("forgot.heroDesc")}
        footerText={
          <span>
            {t("forgot.heroFooterPrefix")}{" "}
            <span className="text-slate-300">{getSupportEmail()}</span>
          </span>
        }
        className="w-full"
      />

      {/* Right Column: Forgot Password Form */}
      <div className="flex items-center justify-center p-6 sm:p-10 bg-card">
        <ForgotPasswordForm onSubmitSuccess={handleForgotPasswordSuccess} />
      </div>
    </div>
  );
}
