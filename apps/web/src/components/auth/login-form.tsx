"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Eye, EyeOff, Loader2 } from "lucide-react";
import { authMessages } from "@/lib/i18n/messages/auth";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { cn } from "@/lib/utils";
import { SocialSsoButtons } from "./social-sso-buttons";

export interface LoginFormData {
  email: string;
  password: string;
  rememberMe?: boolean;
}

interface LoginFormProps {
  onSubmitSuccess?: (data: LoginFormData) => void | Promise<void>;
  serverError?: string | null;
  serverErrorAction?: React.ReactNode;
  infoBanner?: string | null;
  initialEmail?: string;
  className?: string;
}

export function LoginForm({
  onSubmitSuccess,
  serverError,
  serverErrorAction,
  infoBanner,
  initialEmail = "",
  className,
}: LoginFormProps) {
  const t = useDomainTranslator(authMessages);
  const [email, setEmail] = useState(initialEmail);
  const [hasEditedEmail, setHasEditedEmail] = useState(false);

  useEffect(() => {
    if (initialEmail && !hasEditedEmail) {
      setEmail(initialEmail);
    }
  }, [initialEmail, hasEditedEmail]);
  const [password, setPassword] = useState("");
  const [rememberMe, setRememberMe] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [ssoNotice, setSsoNotice] = useState<string | null>(null);

  // Validation error states
  const [errors, setErrors] = useState<{
    email?: string;
    password?: string;
  }>({});

  const validate = (): boolean => {
    const newErrors: typeof errors = {};

    if (!email.trim()) {
      newErrors.email = t("login.errEmailRequired");
    } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
      newErrors.email = t("login.errEmailInvalid");
    }

    if (!password) {
      newErrors.password = t("login.errPasswordRequired");
    }

    setErrors(newErrors);
    return Object.keys(newErrors).length === 0;
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (!validate()) {
      return;
    }

    setIsLoading(true);

    try {
      if (onSubmitSuccess) {
        await onSubmitSuccess({
          email: email.trim().toLowerCase(),
          password,
          rememberMe,
        });
      }
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className={cn("w-full max-w-[440px] mx-auto space-y-6", className)}>
      <div className="space-y-1 text-left">
        <h2 className="text-2xl font-bold tracking-tight text-foreground">
          {t("login.title")}
        </h2>
        <p className="text-sm text-muted-foreground">{t("login.subtitle")}</p>
      </div>

      {/* Info / Server Error Banners */}
      {infoBanner && (
        <div
          role="status"
          className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3.5 py-2.5 text-xs font-medium text-emerald-700 dark:text-emerald-300"
        >
          {infoBanner}
        </div>
      )}

      {serverError && (
        <div
          role="alert"
          className="space-y-1.5 rounded-lg border border-destructive/30 bg-destructive/10 px-3.5 py-2.5 text-xs font-medium text-destructive"
        >
          <p>{serverError}</p>
          {serverErrorAction && <div>{serverErrorAction}</div>}
        </div>
      )}

      {/* Social SSO Authentication */}
      <SocialSsoButtons
        mode="login"
        onGoogleClick={() => {
          setSsoNotice(t("login.ssoNotice"));
        }}
        onAppleClick={() => {
          setSsoNotice(t("login.ssoNotice"));
        }}
      />

      {ssoNotice && (
        <p role="status" className="text-center text-xs font-medium text-amber-600 dark:text-amber-400">
          {ssoNotice}
        </p>
      )}

      {/* Elegant Divider */}
      <div className="relative flex items-center justify-center">
        <div className="w-full border-t border-border" />
        <span className="absolute bg-card px-3 text-xs uppercase tracking-wider text-muted-foreground">
          {t("login.divider")}
        </span>
      </div>

      {/* Form Fields */}
      <form onSubmit={handleSubmit} className="space-y-4" noValidate>
        {/* Email */}
        <div className="space-y-1.5 text-left">
          <label
            htmlFor="email"
            className="block text-xs font-semibold text-foreground"
          >
            {t("login.emailLabel")}
          </label>
          <input
            id="email"
            name="email"
            type="email"
            autoComplete="email"
            placeholder="name@example.com"
            value={email}
            onChange={(e) => {
              setHasEditedEmail(true);
              setEmail(e.target.value);
              if (errors.email) setErrors((prev) => ({ ...prev, email: undefined }));
            }}
            className={cn(
              "flex h-10 w-full rounded-lg border bg-background px-3.5 py-2 text-sm text-foreground shadow-sm transition-colors",
              "placeholder:text-muted-foreground/60 focus-visible:outline-none focus-visible:ring-2",
              errors.email
                ? "border-destructive focus-visible:ring-destructive/20"
                : "border-border focus-visible:border-primary focus-visible:ring-primary/20"
            )}
          />
          {errors.email && (
            <p className="text-xs font-medium text-destructive">{errors.email}</p>
          )}
        </div>

        {/* Password */}
        <div className="space-y-1.5 text-left">
          <div className="flex items-center justify-between">
            <label
              htmlFor="password"
              className="block text-xs font-semibold text-foreground"
            >
              {t("login.passwordLabel")}
            </label>
            <Link
              href="/forgot-password"
              className="text-xs font-medium text-primary hover:underline underline-offset-2"
            >
              {t("login.forgotPasswordLink")}
            </Link>
          </div>
          <div className="relative">
            <input
              id="password"
              name="password"
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
              placeholder="••••••••"
              value={password}
              onChange={(e) => {
                setPassword(e.target.value);
                if (errors.password) setErrors((prev) => ({ ...prev, password: undefined }));
              }}
              className={cn(
                "flex h-10 w-full rounded-lg border bg-background px-3.5 pr-10 py-2 text-sm text-foreground shadow-sm transition-colors",
                "placeholder:text-muted-foreground/60 focus-visible:outline-none focus-visible:ring-2",
                errors.password
                  ? "border-destructive focus-visible:ring-destructive/20"
                  : "border-border focus-visible:border-primary focus-visible:ring-primary/20"
              )}
            />
            <button
              type="button"
              onClick={() => setShowPassword(!showPassword)}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
              aria-label={showPassword ? t("login.hidePasswordAria") : t("login.showPasswordAria")}
            >
              {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>
          </div>
          {errors.password && (
            <p className="text-xs font-medium text-destructive">{errors.password}</p>
          )}
        </div>

        {/* Remember Me Option */}
        <div className="flex items-center justify-between pt-0.5">
          <div className="flex items-center gap-2 text-xs text-muted-foreground">
            <input
              type="checkbox"
              id="rememberMe"
              checked={rememberMe}
              onChange={(e) => setRememberMe(e.target.checked)}
              className="h-4 w-4 rounded border-border text-primary focus:ring-primary/20"
            />
            <label htmlFor="rememberMe" className="cursor-pointer">
              {t("login.rememberMe")}
            </label>
          </div>
        </div>

        {/* Submit Button */}
        <button
          type="submit"
          disabled={isLoading}
          className="flex h-11 w-full items-center justify-center rounded-lg bg-gradient-to-r from-indigo-600 to-indigo-700 px-4 text-sm font-semibold text-white shadow-md shadow-indigo-600/25 transition-all hover:opacity-95 hover:shadow-lg disabled:cursor-not-allowed disabled:opacity-60"
        >
          {isLoading ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            t("login.submitBtn")
          )}
        </button>
      </form>

      {/* Redirect to Register */}
      <div className="text-center text-sm text-muted-foreground">
        {t("login.noAccountPrefix")}{" "}
        <Link
          href="/register"
          className="font-semibold text-primary hover:underline underline-offset-2"
        >
          {t("login.registerLink")}
        </Link>
      </div>
    </div>
  );
}
