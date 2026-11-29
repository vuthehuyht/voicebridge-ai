import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import {
  DashboardSessionProvider,
  useDashboardSession,
} from "./dashboard-session-context";
import type { AuthSession } from "@/lib/auth-storage";

function SessionConsumer() {
  const session = useDashboardSession();
  return (
    <div data-testid="consumer">
      {session ? session.user.email : "no-session"}
    </div>
  );
}

const FAKE_SESSION: AuthSession = {
  tokens: { accessToken: "tok", idToken: "idtok", expiresIn: 3600, tokenType: "Bearer" },
  user: {
    id: "host-1",
    email: "host@example.com",
    role: "HOST",
    status: "ACTIVE",
    fullName: "Host User",
    defaultSourceLang: "vi-VN",
    defaultTargetLangs: ["en-US"],
    timezone: "Asia/Ho_Chi_Minh",
  },
  expiresAt: Date.now() + 3_600_000,
};

describe("DashboardSessionProvider / useDashboardSession", () => {
  it("defaults to null for a consumer rendered outside the provider", () => {
    render(<SessionConsumer />);
    expect(screen.getByTestId("consumer")).toHaveTextContent("no-session");
  });

  it("exposes the provided session to descendants", () => {
    render(
      <DashboardSessionProvider session={FAKE_SESSION}>
        <SessionConsumer />
      </DashboardSessionProvider>
    );
    expect(screen.getByTestId("consumer")).toHaveTextContent("host@example.com");
  });

  it("exposes null when the provider itself is given a null session", () => {
    render(
      <DashboardSessionProvider session={null}>
        <SessionConsumer />
      </DashboardSessionProvider>
    );
    expect(screen.getByTestId("consumer")).toHaveTextContent("no-session");
  });
});
