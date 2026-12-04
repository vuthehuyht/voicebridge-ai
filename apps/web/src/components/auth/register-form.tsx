"use client";

import React, { useState } from "react";
import Link from "next/link";
import { Eye, EyeOff, Loader2 } from "lucide-react";
import { authMessages } from "@/lib/i18n/messages/auth";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { cn } from "@/lib/utils";
import { PasswordMeter } from "./password-meter";
import { SocialSsoButtons } from "./social-sso-buttons";

export interface RegisterFormData {
  fullName: string;
  email: string;
  password: string;
}

interface RegisterFormProps {
  onSubmitSuccess?: (data: RegisterFormData) => void | Promise<void>;
  serverError?: string | null;
  className?: string;
}

export function RegisterForm({
  onSubmitSuccess,
  serverError,
  className,
}: RegisterFormProps) {
  const t = useDomainTranslator(authMessages);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [agreeTerms, setAgreeTerms] = useState(false);

  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [ssoNotice, setSsoNotice] = useState<string | null>(null);

  // Validation error states
  const [errors, setErrors] = useState<{
    fullName?: string;
    email?: string;
    password?: string;
    confirmPassword?: string;
    agreeTerms?: string;
  }>({});

  const validate = (): boolean => {
    const newErrors: typeof errors = {};

    const trimmedName = fullName.trim();
    if (!trimmedName) {
      newErrors.fullName = t("register.errFullNameRequired");
    } else if (trimmedName.length < 2 || trimmedName.length > 100) {
      newErrors.fullName = t("register.errFullNameLength");
    }

    if (!email.trim()) {
      newErrors.email = t("register.errEmailRequired");
    } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
      newErrors.email = t("register.errEmailInvalid");
    }

    if (!password) {
      newErrors.password = t("register.errPasswordRequired");
    } else if (password !== password.trim()) {
      newErrors.password = t("register.errPasswordSpaces");
    } else if (!/^[\x20-\x7E]+$/.test(password)) {
      newErrors.password = t("register.errPasswordAscii");
    } else if (password.length < 8) {
      newErrors.password = t("register.errPasswordMinLength");
    } else if (
      !/[A-Z]/.test(password) ||
      !/[a-z]/.test(password) ||
      !/[0-9]/.test(password) ||
      !/[!@#$%^&*(),.?":{}|<>\-_+=~`[\]\\;/']/.test(password)
    ) {
      newErrors.password = t("register.errPasswordComplexity");
    }

    if (!confirmPassword) {
      newErrors.confirmPassword = t("register.errConfirmRequired");
    } else if (confirmPassword !== password) {
      newErrors.confirmPassword = t("register.errConfirmMismatch");
    }

    if (!agreeTerms) {
      newErrors.agreeTerms = t("register.errAgreeTerms");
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
          fullName: fullName.trim(),
          email: email.trim().toLowerCase(),
          password,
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
          {t("register.title")}
        </h2>
        <p className="text-sm text-muted-foreground">{t("register.subtitle")}</p>
      </div>

      {/* Social SSO Authentication */}
      <SocialSsoButtons
        onGoogleClick={() => {
          setSsoNotice(t("register.ssoGoogleNotice"));
        }}
        onAppleClick={() => {
          setSsoNotice(t("register.ssoAppleNotice"));
        }}
      />
      {ssoNotice && (
        <p role="status" className="text-xs font-medium text-muted-foreground text-center">
          {ssoNotice}
        </p>
      )}

      {/* Elegant Divider */}
      <div className="relative flex items-center justify-center">
        <div className="w-full border-t border-border" />
        <span className="absolute bg-card px-3 text-xs text-muted-foreground">
          {t("register.divider")}
        </span>
      </div>

      {/* Form Fields */}
      <form onSubmit={handleSubmit} className="space-y-4" noValidate>
        {/* Full Name */}
        <div className="space-y-1.5 text-left">
          <label
            htmlFor="fullName"
            className="block text-xs font-semibold text-foreground"
          >
            {t("register.fullNameLabel")}
          </label>
          <input
            id="fullName"
            name="fullName"
            type="text"
            autoComplete="name"
            placeholder={t("register.fullNamePlaceholder")}
            value={fullName}
            onChange={(e) => {
              setFullName(e.target.value);
              if (errors.fullName) setErrors((prev) => ({ ...prev, fullName: undefined }));
            }}
            className={cn(
              "flex h-10 w-full rounded-lg border bg-background px-3.5 py-2 text-sm text-foreground shadow-sm transition-colors",
              "placeholder:text-muted-foreground/60 focus-visible:outline-none focus-visible:ring-2",
              errors.fullName
                ? "border-destructive focus-visible:ring-destructive/20"
                : "border-border focus-visible:border-primary focus-visible:ring-primary/20"
            )}
          />
          {errors.fullName && (
            <p className="text-xs font-medium text-destructive">{errors.fullName}</p>
          )}
        </div>

        {/* Email */}
        <div className="space-y-1.5 text-left">
          <label
            htmlFor="email"
            className="block text-xs font-semibold text-foreground"
          >
            {t("register.emailLabel")}
          </label>
          <input
            id="email"
            name="email"
            type="email"
            autoComplete="email"
            placeholder="name@example.com"
            value={email}
            onChange={(e) => {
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
          <label
            htmlFor="password"
            className="block text-xs font-semibold text-foreground"
          >
            {t("register.passwordLabel")}
          </label>
          <div className="relative">
            <input
              id="password"
              name="password"
              type={showPassword ? "text" : "password"}
              autoComplete="new-password"
              placeholder={t("register.passwordPlaceholder")}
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
              aria-label={
                showPassword ? t("register.hidePasswordAria") : t("register.showPasswordAria")
              }
            >
              {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>
          </div>
          {errors.password && (
            <p className="text-xs font-medium text-destructive">{errors.password}</p>
          )}
          {/* Password strength meter */}
          <PasswordMeter password={password} className="pt-1" />
        </div>

        {/* Confirm Password */}
        <div className="space-y-1.5 text-left">
          <label
            htmlFor="confirmPassword"
            className="block text-xs font-semibold text-foreground"
          >
            {t("register.confirmPasswordLabel")}
          </label>
          <div className="relative">
            <input
              id="confirmPassword"
              name="confirmPassword"
              type={showConfirmPassword ? "text" : "password"}
              autoComplete="new-password"
              placeholder={t("register.confirmPasswordPlaceholder")}
              value={confirmPassword}
              onChange={(e) => {
                setConfirmPassword(e.target.value);
                if (errors.confirmPassword) {
                  setErrors((prev) => ({ ...prev, confirmPassword: undefined }));
                }
              }}
              className={cn(
                "flex h-10 w-full rounded-lg border bg-background px-3.5 pr-10 py-2 text-sm text-foreground shadow-sm transition-colors",
                "placeholder:text-muted-foreground/60 focus-visible:outline-none focus-visible:ring-2",
                errors.confirmPassword
                  ? "border-destructive focus-visible:ring-destructive/20"
                  : "border-border focus-visible:border-primary focus-visible:ring-primary/20"
              )}
            />
            <button
              type="button"
              onClick={() => setShowConfirmPassword(!showConfirmPassword)}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
              aria-label={
                showConfirmPassword
                  ? t("register.hideConfirmPasswordAria")
                  : t("register.showConfirmPasswordAria")
              }
            >
              {showConfirmPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>
          </div>
          {errors.confirmPassword && (
            <p className="text-xs font-medium text-destructive">{errors.confirmPassword}</p>
          )}
        </div>

        {/* Terms Agreement Checkbox */}
        <div className="space-y-1 text-left pt-1">
          <div className="flex items-start gap-2.5 text-xs text-muted-foreground">
            <input
              type="checkbox"
              id="agreeTerms"
              checked={agreeTerms}
              onChange={(e) => {
                setAgreeTerms(e.target.checked);
                if (errors.agreeTerms) setErrors((prev) => ({ ...prev, agreeTerms: undefined }));
              }}
              className="mt-0.5 h-4 w-4 rounded border-border text-primary focus:ring-primary/20"
            />
            <label htmlFor="agreeTerms" className="cursor-pointer">
              {t("register.termsPrefix")}{" "}
              <Link href="/terms" className="font-semibold text-primary underline underline-offset-2">
                {t("register.termsLink")}
              </Link>{" "}
              {t("register.termsMiddle")}{" "}
              <Link href="/privacy" className="font-semibold text-primary underline underline-offset-2">
                {t("register.privacyLink")}
              </Link>{" "}
              {t("register.termsSuffix")}
            </label>
          </div>
          {errors.agreeTerms && (
            <p className="text-xs font-medium text-destructive">{errors.agreeTerms}</p>
          )}
        </div>

        {serverError && (
          <div
            role="alert"
            className="rounded-lg border border-destructive/30 bg-destructive/10 px-3.5 py-2.5 text-xs font-medium text-destructive"
          >
            {serverError}
          </div>
        )}

        {/* Submit Button */}
        <button
          type="submit"
          disabled={isLoading}
          className="flex h-11 w-full items-center justify-center rounded-lg bg-gradient-to-r from-indigo-600 to-indigo-700 px-4 text-sm font-semibold text-white shadow-md shadow-indigo-600/25 transition-all hover:opacity-95 hover:shadow-lg disabled:cursor-not-allowed disabled:opacity-60"
        >
          {isLoading ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            t("register.submitBtn")
          )}
        </button>
      </form>

      {/* Redirect to Login */}
      <div className="text-center text-sm text-muted-foreground">
        {t("register.haveAccountPrefix")}{" "}
        <Link
          href="/login"
          className="font-semibold text-primary hover:underline underline-offset-2"
        >
          {t("register.loginNowLink")}
        </Link>
      </div>
    </div>
  );
}
