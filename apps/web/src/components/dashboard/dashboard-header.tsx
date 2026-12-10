"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AudioWaveform,
  ChevronDown,
  CreditCard,
  LogOut,
  Settings,
  ShieldAlert,
  User,
} from "lucide-react";
import { LanguageSwitcher } from "@/components/layout/language-switcher";
import { signOutSession } from "@/lib/auth-logout";
import { clearAuthSession } from "@/lib/auth-storage";
import { commonMessages } from "@/lib/i18n/messages/common";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { getPlanBadgeStyle } from "@/lib/plan-display";
import { cn } from "@/lib/utils";

interface DashboardHeaderProps {
  userName?: string | null;
  userEmail?: string;
  avatarUrl?: string | null;
  planCode?: string | null;
  isAdmin?: boolean;
  fullWidth?: boolean;
}

export function DashboardHeader({
  userName,
  userEmail,
  avatarUrl,
  planCode,
  isAdmin = false,
  fullWidth = false,
}: DashboardHeaderProps) {
  const router = useRouter();
  const t = useDomainTranslator(commonMessages);
  const planBadge = getPlanBadgeStyle(planCode);

  const displayName = userName?.trim() || userEmail || "Host";
  const avatarInitial = displayName.charAt(0).toUpperCase();

  const [isMenuOpen, setIsMenuOpen] = useState(false);
  const [isSigningOut, setIsSigningOut] = useState(false);
  const [logoutError, setLogoutError] = useState<string | null>(null);
  // A ref closes the double-submit window that state alone leaves open within one tick.
  const signingOutRef = useRef(false);
  const menuContainerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!isMenuOpen) {
      return;
    }

    const handlePointerDown = (event: MouseEvent) => {
      if (
        menuContainerRef.current &&
        !menuContainerRef.current.contains(event.target as Node)
      ) {
        setIsMenuOpen(false);
      }
    };

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setIsMenuOpen(false);
      }
    };

    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [isMenuOpen]);

  const handleLogout = async (global: boolean) => {
    if (signingOutRef.current) {
      return;
    }
    if (
      global &&
      !window.confirm(t("header.logoutAllConfirm"))
    ) {
      return;
    }
    signingOutRef.current = true;
    setIsSigningOut(true);
    setLogoutError(null);
    try {
      await signOutSession({ global });
    } catch (error) {
      // Keep the session: clearing locally while the HttpOnly cookie is alive would let silent
      // refresh sign the user straight back in.
      console.error("Logout failed", error);
      setLogoutError(t("header.logoutError"));
      signingOutRef.current = false;
      setIsSigningOut(false);
      return;
    }
    clearAuthSession();
    router.push("/login");
  };

  return (
    <header className="sticky top-0 z-30 border-b border-border bg-card/95 backdrop-blur-md">
      <div
        className={cn(
          "flex h-16 items-center justify-between px-4 sm:px-6",
          fullWidth ? "w-full" : "mx-auto max-w-7xl lg:px-8"
        )}
      >
        <Link href="/dashboard" className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-indigo-700 text-white shadow-sm shadow-indigo-600/25">
            <AudioWaveform className="h-5 w-5" />
          </div>
          <span className="hidden text-sm font-bold tracking-tight text-foreground sm:inline">
            VoiceBridge AI
          </span>
        </Link>

        <div ref={menuContainerRef} className="relative flex items-center gap-3">
          <LanguageSwitcher />
          <button
            type="button"
            aria-label={t("header.openMenuAria")}
            aria-haspopup="menu"
            aria-expanded={isMenuOpen}
            onClick={() => setIsMenuOpen((prev) => !prev)}
            className={cn(
              "flex items-center gap-2.5 rounded-full border border-border bg-background px-2.5 py-1.5 text-left transition-colors hover:bg-muted/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40 sm:px-3",
              isMenuOpen && "border-primary/40 bg-muted/60"
            )}
          >
            <span className="flex h-7 w-7 shrink-0 items-center justify-center overflow-hidden rounded-full bg-indigo-600/15 text-xs font-bold text-indigo-600">
              {avatarUrl ? (
                /* eslint-disable-next-line @next/next/no-img-element */
                <img
                  src={avatarUrl}
                  alt={displayName}
                  className="h-full w-full object-cover"
                />
              ) : (
                avatarInitial
              )}
            </span>
            <div className="hidden leading-tight md:block">
              <p className="max-w-[160px] truncate text-xs font-semibold text-foreground">
                {displayName}
              </p>
              {userEmail && userName && (
                <p className="max-w-[160px] truncate text-[11px] text-muted-foreground">
                  {userEmail}
                </p>
              )}
            </div>
            <ChevronDown
              className={cn(
                "h-3.5 w-3.5 text-muted-foreground transition-transform duration-150",
                isMenuOpen && "rotate-180 text-foreground"
              )}
            />
          </button>

          {isMenuOpen && (
            <div
              role="menu"
              aria-label={t("header.menuAria")}
              className="absolute right-0 top-full z-40 mt-2 w-64 origin-top-right rounded-xl border border-border bg-card p-1.5 shadow-lg shadow-slate-900/10"
            >
              <div className="border-b border-border/80 px-3 py-2.5">
                <div className="flex items-center gap-1.5">
                  <p className="truncate text-xs font-semibold text-foreground">
                    {displayName}
                  </p>
                  <span
                    className={cn(
                      "shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-bold",
                      planBadge.className
                    )}
                  >
                    {planBadge.label}
                  </span>
                </div>
                {userEmail && (
                  <p className="mt-0.5 truncate text-[11px] text-muted-foreground">
                    {userEmail}
                  </p>
                )}
              </div>

              <div className="py-1">
                <Link
                  href="/dashboard/profile"
                  role="menuitem"
                  onClick={() => setIsMenuOpen(false)}
                  className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium text-foreground transition-colors hover:bg-muted"
                >
                  <User className="h-3.5 w-3.5 text-muted-foreground" />
                  <span>{t("header.profile")}</span>
                </Link>

                <Link
                  href="/dashboard/settings"
                  role="menuitem"
                  onClick={() => setIsMenuOpen(false)}
                  className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium text-foreground transition-colors hover:bg-muted"
                >
                  <Settings className="h-3.5 w-3.5 text-muted-foreground" />
                  <span>{t("header.settings")}</span>
                </Link>

                <Link
                  href="/dashboard/billing"
                  role="menuitem"
                  onClick={() => setIsMenuOpen(false)}
                  className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium text-foreground transition-colors hover:bg-muted"
                >
                  <CreditCard className="h-3.5 w-3.5 text-muted-foreground" />
                  <span>{t("header.billing")}</span>
                </Link>

                {isAdmin && (
                  <Link
                    href="/admin"
                    role="menuitem"
                    onClick={() => setIsMenuOpen(false)}
                    className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-xs font-semibold text-indigo-700 transition-colors hover:bg-indigo-50"
                  >
                    <ShieldAlert className="h-3.5 w-3.5 text-indigo-600" />
                    <span>{t("header.adminPortal")}</span>
                  </Link>
                )}
              </div>

              <div className="border-t border-border/80 pt-1">
                {logoutError && (
                  <p
                    role="alert"
                    className="mx-2 mb-1 rounded-md bg-destructive/10 px-2.5 py-1.5 text-[11px] font-medium text-destructive"
                  >
                    {logoutError}
                  </p>
                )}

                <button
                  type="button"
                  role="menuitem"
                  onClick={() => void handleLogout(false)}
                  disabled={isSigningOut}
                  className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-xs font-semibold text-foreground transition-colors hover:bg-muted disabled:opacity-60"
                >
                  <LogOut className="h-3.5 w-3.5" />
                  <span>{t("header.logout")}</span>
                </button>

                <button
                  type="button"
                  role="menuitem"
                  onClick={() => void handleLogout(true)}
                  disabled={isSigningOut}
                  title={t("header.logoutAllTitle")}
                  className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium text-destructive transition-colors hover:bg-destructive/10 disabled:opacity-60"
                >
                  <ShieldAlert className="h-3.5 w-3.5" />
                  <span>{t("header.logoutAll")}</span>
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
