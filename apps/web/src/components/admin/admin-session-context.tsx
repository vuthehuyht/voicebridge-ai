"use client";

import React, { createContext, useContext } from "react";
import type { AuthSession } from "@/lib/auth-storage";
import type { UserMe } from "@/lib/user-api";

export interface AdminSessionValue {
  session: AuthSession;
  adminUser: UserMe;
}

const AdminSessionContext = createContext<AdminSessionValue | null>(null);

export function AdminSessionProvider({
  value,
  children,
}: {
  value: AdminSessionValue | null;
  children: React.ReactNode;
}) {
  return (
    <AdminSessionContext.Provider value={value}>
      {children}
    </AdminSessionContext.Provider>
  );
}

export function useAdminSession(): AdminSessionValue | null {
  return useContext(AdminSessionContext);
}
