"use client";

import React, { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ShieldCheck } from "lucide-react";
import { LanguageSwitcher } from "@/components/layout/language-switcher";
import { apiErrorMessage } from "@/lib/api-base";
import { loginAdmin } from "@/lib/auth-api";
import { silentRefreshSession } from "@/lib/auth-refresh";
import { getAuthSession, saveAuthSession } from "@/lib/auth-storage";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { useDomainTranslator } from "@/lib/i18n/provider";

function resolveSafeAdminNext(rawNext: string | null): string {
  if (!rawNext) return "/admin";
  const isAdminPath =
    rawNext === "/admin" ||
    rawNext.startsWith("/admin/") ||
    rawNext.startsWith("/admin?");
  if (!isAdminPath || rawNext.includes("\\") || rawNext.startsWith("/admin/login")) {
    return "/admin";
  }
  return rawNext;
}

function AdminLoginContent() {
  const t = useDomainTranslator(adminMessages);
  const router = useRouter();
  const searchParams = useSearchParams();
  const safeNext = resolveSafeAdminNext(searchParams.get("next"));

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [rememberMe, setRememberMe] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const redirectIfAlreadyAdmin = async () => {
      let current = getAuthSession();
      if (!current) {
        current = await silentRefreshSession();
      }
      if (!cancelled && current?.user.role === "ADMIN" && current.user.status === "ACTIVE") {
        router.replace(safeNext);
      }
    };
    void redirectIfAlreadyAdmin();
    return () => {
      cancelled = true;
    };
  }, [router, safeNext]);

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) return;
    if (!email.trim() || !password) {
      setErrorMsg(t("login.requiredFields"));
      return;
    }
    setErrorMsg(null);
    setIsSubmitting(true);
    try {
      const response = await loginAdmin({
        email: email.trim(),
        password,
        rememberMe,
      });
      if (response.user.role !== "ADMIN" || response.user.status !== "ACTIVE") {
        setErrorMsg(t("login.accessDenied"));
        return;
      }
      saveAuthSession(
        {
          tokens: response.tokens,
          user: response.user,
        },
        rememberMe
      );
      router.replace(safeNext);
    } catch (error) {
      setErrorMsg(apiErrorMessage(error, t("login.networkError")));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-slate-50 px-4 py-10">
      <div className="w-full max-w-md rounded-2xl border border-border bg-white p-6 shadow-sm">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-slate-900 text-white">
              <ShieldCheck className="h-5 w-5" />
            </span>
            <span className="rounded-full bg-indigo-100 px-2.5 py-0.5 text-[10px] font-bold tracking-wide text-indigo-700">
              {t("shell.roleBadge")}
            </span>
          </div>
          <LanguageSwitcher />
        </div>

        <h1 className="mt-4 text-xl font-bold text-slate-900">{t("login.title")}</h1>
        <p className="mt-1 text-xs text-muted-foreground">{t("login.subtitle")}</p>

        <form noValidate onSubmit={(e) => void handleSubmit(e)} className="mt-5 space-y-4">
          <div>
            <label htmlFor="admin-email" className="block text-xs font-semibold text-slate-700">
              {t("login.emailLabel")}
            </label>
            <input
              id="admin-email"
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              disabled={isSubmitting}
              className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor="admin-password" className="block text-xs font-semibold text-slate-700">
              {t("login.passwordLabel")}
            </label>
            <input
              id="admin-password"
              type="password"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={isSubmitting}
              className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <label className="flex items-center gap-2 text-xs text-slate-700">
            <input
              type="checkbox"
              checked={rememberMe}
              onChange={(e) => setRememberMe(e.target.checked)}
              disabled={isSubmitting}
              className="rounded border-border"
            />
            <span>{t("login.rememberMe")}</span>
          </label>

          {errorMsg && (
            <p
              role="alert"
              className="rounded-xl border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs font-medium text-destructive"
            >
              {errorMsg}
            </p>
          )}

          <button
            type="submit"
            disabled={isSubmitting}
            className="w-full rounded-xl bg-slate-900 px-4 py-2.5 text-xs font-semibold text-white transition-colors hover:bg-slate-800 disabled:opacity-60"
          >
            {isSubmitting ? t("login.submitting") : t("login.submit")}
          </button>
        </form>

        <div className="mt-5 border-t border-border pt-4 text-center">
          <Link
            href="/login"
            className="text-xs font-medium text-muted-foreground hover:text-slate-900"
          >
            {t("login.backToHostLogin")}
          </Link>
        </div>
      </div>
    </div>
  );
}

export default function AdminLoginPage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-slate-50" />}>
      <AdminLoginContent />
    </Suspense>
  );
}
