"use client";

import React, { useEffect, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { AdminSessionProvider } from "@/components/admin/admin-session-context";
import { AdminShell } from "@/components/admin/admin-shell";
import {
  getRefreshLeadDelayMs,
  silentRefreshSession,
  subscribeAuthSession,
} from "@/lib/auth-refresh";
import { type AuthSession, getAuthSession } from "@/lib/auth-storage";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { getMe, type UserMe } from "@/lib/user-api";

const REFRESH_LEAD_TIME_MS = 60_000;

export default function AdminLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const routerRef = useRef(router);
  routerRef.current = router;
  const isSafeAdminPath =
    pathname === "/admin" ||
    (typeof pathname === "string" &&
      pathname.startsWith("/admin/") &&
      !pathname.startsWith("/admin/login"));
  const adminLoginUrl = isSafeAdminPath
    ? `/admin/login?next=${encodeURIComponent(pathname)}`
    : "/admin/login";
  const adminLoginUrlRef = useRef(adminLoginUrl);
  adminLoginUrlRef.current = adminLoginUrl;
  const t = useDomainTranslator(adminMessages);

  const [session, setSession] = useState<AuthSession | null>(null);
  const [adminUser, setAdminUser] = useState<UserMe | null>(null);
  const [isReady, setIsReady] = useState(false);

  useEffect(() => {
    let cancelled = false;

    const unsubscribe = subscribeAuthSession((nextSession) => {
      if (cancelled) {
        return;
      }
      if (!nextSession) {
        setSession(null);
        setAdminUser(null);
        setIsReady(false);
        routerRef.current.replace(adminLoginUrlRef.current);
        return;
      }
      if (
        nextSession.user.role !== "ADMIN" ||
        nextSession.user.status !== "ACTIVE"
      ) {
        setSession(null);
        setAdminUser(null);
        setIsReady(false);
        routerRef.current.replace("/dashboard");
        return;
      }
      setSession(nextSession);
    });

    const verifyAdminAccess = async () => {
      let currentSession = getAuthSession();
      if (!currentSession) {
        currentSession = await silentRefreshSession();
      }
      if (cancelled) {
        return;
      }
      if (!currentSession) {
        routerRef.current.replace(adminLoginUrlRef.current);
        return;
      }

      try {
        const me = await getMe();
        if (cancelled) {
          return;
        }
        if (me.role !== "ADMIN" || me.status !== "ACTIVE") {
          routerRef.current.replace("/dashboard");
          return;
        }
        setSession(currentSession);
        setAdminUser(me);
        setIsReady(true);
      } catch {
        if (!cancelled) {
          routerRef.current.replace("/dashboard");
        }
      }
    };

    void verifyAdminAccess();

    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, []);

  useEffect(() => {
    const expiresAt = session?.expiresAt;
    if (!expiresAt) {
      return;
    }

    let cancelled = false;
    let retryTimerId: number | null = null;

    const triggerProactiveRefresh = async () => {
      if (retryTimerId !== null) {
        window.clearTimeout(retryTimerId);
        retryTimerId = null;
      }
      const refreshed = await silentRefreshSession();
      if (cancelled) {
        return;
      }
      if (!refreshed) {
        if (Date.now() >= expiresAt) {
          routerRef.current.replace(adminLoginUrlRef.current);
        } else {
          const retryDelayMs = Math.min(15_000, Math.max(1_000, expiresAt - Date.now()));
          retryTimerId = window.setTimeout(() => {
            void triggerProactiveRefresh();
          }, retryDelayMs);
        }
      }
    };

    const delayMs = getRefreshLeadDelayMs(expiresAt, REFRESH_LEAD_TIME_MS);
    const timerId = window.setTimeout(() => {
      void triggerProactiveRefresh();
    }, delayMs);

    const handleVisibilityChange = () => {
      if (
        document.visibilityState === "visible" &&
        Date.now() >= expiresAt - REFRESH_LEAD_TIME_MS
      ) {
        void triggerProactiveRefresh();
      }
    };

    document.addEventListener("visibilitychange", handleVisibilityChange);
    return () => {
      cancelled = true;
      window.clearTimeout(timerId);
      if (retryTimerId !== null) {
        window.clearTimeout(retryTimerId);
      }
      document.removeEventListener("visibilitychange", handleVisibilityChange);
    };
  }, [session?.expiresAt]);

  if (!isReady || !session || !adminUser) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
        <div className="rounded-2xl border border-border bg-white px-6 py-4 text-sm font-medium text-muted-foreground shadow-xs">
          {t("guard.checking")}
        </div>
      </div>
    );
  }

  return (
    <AdminSessionProvider value={{ session, adminUser }}>
      <AdminShell adminUser={adminUser}>{children}</AdminShell>
    </AdminSessionProvider>
  );
}
