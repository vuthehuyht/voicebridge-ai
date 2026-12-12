"use client";

import React, { useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  ArrowLeft,
  BarChart3,
  CreditCard,
  Layers,
  LogOut,
  ShieldCheck,
  Tag,
  Users,
} from "lucide-react";
import { LanguageSwitcher } from "@/components/layout/language-switcher";
import { signOutSession } from "@/lib/auth-logout";
import { clearAuthSession } from "@/lib/auth-storage";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { useDomainTranslator } from "@/lib/i18n/provider";
import type { UserMe } from "@/lib/user-api";
import { cn } from "@/lib/utils";

interface AdminNavItem {
  href: string;
  labelKey:
    | "nav.overview"
    | "nav.hosts"
    | "nav.plansPricing"
    | "nav.payments"
    | "nav.promos"
    | "nav.operations";
  icon: React.ComponentType<{ className?: string }>;
  enabled: boolean;
}

const ADMIN_NAV_ITEMS: AdminNavItem[] = [
  { href: "/admin", labelKey: "nav.overview", icon: BarChart3, enabled: true },
  { href: "/admin/hosts", labelKey: "nav.hosts", icon: Users, enabled: true },
  { href: "/admin/plans-pricing", labelKey: "nav.plansPricing", icon: Layers, enabled: true },
  { href: "/admin/payments", labelKey: "nav.payments", icon: CreditCard, enabled: true },
  { href: "/admin/promos", labelKey: "nav.promos", icon: Tag, enabled: true },
  { href: "/admin/operations", labelKey: "nav.operations", icon: Activity, enabled: true },
];

export function AdminShell({
  adminUser,
  children,
}: {
  adminUser: UserMe;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const t = useDomainTranslator(adminMessages);
  const [isSigningOut, setIsSigningOut] = useState(false);
  const [signOutError, setSignOutError] = useState<string | null>(null);

  const handleSignOut = async () => {
    if (isSigningOut) return;
    setIsSigningOut(true);
    setSignOutError(null);
    try {
      await signOutSession();
    } catch {
      setSignOutError(t("shell.signOutError"));
      setIsSigningOut(false);
      return;
    }
    clearAuthSession();
    router.replace("/admin/login");
  };

  return (
    <div className="flex min-h-screen flex-col bg-slate-50">
      <header className="sticky top-0 z-30 border-b border-border/80 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3 sm:px-6 lg:px-8">
          <div className="flex items-center gap-3">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-slate-900 text-white">
              <ShieldCheck className="h-5 w-5" />
            </span>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-sm font-bold text-slate-900">
                  {t("shell.brandTitle")}
                </span>
                <span className="rounded-full bg-indigo-100 px-2 py-0.5 text-[10px] font-bold tracking-wide text-indigo-700">
                  {t("shell.roleBadge")}
                </span>
              </div>
              <p className="text-xs text-muted-foreground">{adminUser.email}</p>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <LanguageSwitcher />
            <Link
              href="/dashboard"
              className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-white px-3 py-1.5 text-xs font-semibold text-foreground transition-colors hover:bg-muted"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              <span>{t("shell.backToDashboard")}</span>
            </Link>
            <button
              type="button"
              onClick={() => void handleSignOut()}
              disabled={isSigningOut}
              className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-white px-3 py-1.5 text-xs font-semibold text-rose-700 transition-colors hover:bg-rose-50 disabled:opacity-60"
            >
              <LogOut className="h-3.5 w-3.5" />
              <span>{t("shell.signOut")}</span>
            </button>
          </div>
        </div>
        {signOutError && (
          <div className="mx-auto max-w-7xl px-4 pb-3 sm:px-6 lg:px-8">
            <p
              role="alert"
              className="rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs font-medium text-destructive"
            >
              {signOutError}
            </p>
          </div>
        )}
      </header>

      <div className="mx-auto flex w-full max-w-7xl flex-1 flex-col gap-6 px-4 py-6 sm:px-6 lg:flex-row lg:px-8">
        <nav aria-label={t("shell.navLabel")} className="w-full shrink-0 lg:w-60">
          <ul className="grid grid-cols-2 gap-1.5 sm:grid-cols-3 lg:grid-cols-1">
            {ADMIN_NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const isActive =
                item.href === "/admin"
                  ? pathname === "/admin"
                  : pathname?.startsWith(item.href);

              if (!item.enabled) {
                return (
                  <li key={item.href}>
                    <span
                      aria-disabled="true"
                      className="flex items-center justify-between gap-2 rounded-xl border border-transparent px-3 py-2 text-xs font-medium text-muted-foreground/70"
                    >
                      <span className="flex items-center gap-2 truncate">
                        <Icon className="h-4 w-4 shrink-0" />
                        <span className="truncate">{t(item.labelKey)}</span>
                      </span>
                      <span className="shrink-0 rounded bg-slate-200/80 px-1.5 py-0.5 text-[10px] font-semibold text-slate-600">
                        {t("shell.comingSoon")}
                      </span>
                    </span>
                  </li>
                );
              }

              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    className={cn(
                      "flex items-center gap-2 rounded-xl border px-3 py-2 text-xs font-semibold transition-colors",
                      isActive
                        ? "border-indigo-200 bg-indigo-50 text-indigo-700"
                        : "border-transparent text-slate-700 hover:bg-white hover:text-slate-900"
                    )}
                  >
                    <Icon className="h-4 w-4 shrink-0" />
                    <span className="truncate">{t(item.labelKey)}</span>
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>

        <main className="min-w-0 flex-1">{children}</main>
      </div>
    </div>
  );
}
