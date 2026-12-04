"use client";

import React, { useState } from "react";
import Link from "next/link";
import { ArrowLeft, Loader2 } from "lucide-react";
import { ApiError, apiErrorMessage } from "@/lib/api-base";
import { forgotPassword } from "@/lib/auth-api";
import { authMessages, type AuthMessageKey } from "@/lib/i18n/messages/auth";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { cn } from "@/lib/utils";

interface ForgotPasswordFormProps {
  onSubmitSuccess?: (email: string) => void;
  className?: string;
}

function getApiErrorMessage(err: unknown, t: ReturnType<typeof useDomainTranslator<AuthMessageKey>>): string {
  if (err instanceof ApiError && err.status === 422) {
    return t("forgot.errEmailInvalid");
  }
  return apiErrorMessage(err, t("forgot.networkError"));
}

export function ForgotPasswordForm({
  onSubmitSuccess,
  className,
}: ForgotPasswordFormProps) {
  const t = useDomainTranslator(authMessages);
  const [email, setEmail] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | undefined>();

  const validate = (): boolean => {
    if (!email.trim()) {
      setError(t("forgot.errEmailRequired"));
      return false;
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
      setError(t("forgot.errEmailInvalid"));
      return false;
    }
    setError(undefined);
    return true;
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (isLoading || !validate()) {
      return;
    }

    const normalizedEmail = email.trim().toLowerCase();
    setIsLoading(true);
    setError(undefined);

    try {
      const response = await forgotPassword({ email: normalizedEmail });
      if (onSubmitSuccess) {
        onSubmitSuccess(response.email);
      }
    } catch (err) {
      setError(getApiErrorMessage(err, t));
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className={cn("w-full max-w-[440px] mx-auto space-y-6", className)}>
      <div className="space-y-4 text-left">
        <Link
          href="/login"
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-muted-foreground transition-colors hover:text-foreground"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          <span>{t("forgot.backToLogin")}</span>
        </Link>

        <div className="space-y-1.5">
          <h2 className="text-2xl font-bold tracking-tight text-foreground">
            {t("forgot.title")}
          </h2>
          <p className="text-sm text-muted-foreground leading-relaxed">
            {t("forgot.subtitle")}
          </p>
        </div>
      </div>

      <form onSubmit={handleSubmit} className="space-y-5" noValidate>
        <div className="space-y-1.5 text-left">
          <label
            htmlFor="email"
            className="block text-xs font-semibold text-foreground"
          >
            {t("forgot.emailLabel")}
          </label>
          <input
            id="email"
            name="email"
            type="email"
            autoComplete="email"
            placeholder="host@company.com"
            aria-invalid={Boolean(error)}
            aria-describedby={error ? "forgot-password-error" : undefined}
            value={email}
            onChange={(e) => {
              setEmail(e.target.value);
              if (error) setError(undefined);
            }}
            className={cn(
              "flex h-11 w-full rounded-lg border bg-background px-3.5 py-2 text-sm text-foreground shadow-sm transition-colors",
              "placeholder:text-muted-foreground/60 focus-visible:outline-none focus-visible:ring-2",
              error
                ? "border-destructive focus-visible:ring-destructive/20"
                : "border-border focus-visible:border-primary focus-visible:ring-primary/20"
            )}
          />
          {error && (
            <p
              id="forgot-password-error"
              role="alert"
              className="text-xs font-medium text-destructive"
            >
              {error}
            </p>
          )}
        </div>

        <button
          type="submit"
          disabled={isLoading}
          className="flex h-11 w-full items-center justify-center rounded-lg bg-gradient-to-r from-indigo-600 to-indigo-700 px-4 text-sm font-semibold text-white shadow-md shadow-indigo-600/25 transition-all hover:opacity-95 hover:shadow-lg disabled:cursor-not-allowed disabled:opacity-60"
        >
          {isLoading ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            t("forgot.submitBtn")
          )}
        </button>
      </form>
    </div>
  );
}
