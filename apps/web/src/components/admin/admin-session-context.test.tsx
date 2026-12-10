import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AdminSessionProvider, useAdminSession } from "./admin-session-context";

function Consumer() {
  const ctx = useAdminSession();
  return (
    <div>
      <span>{ctx ? ctx.adminUser.email : "none"}</span>
      <span>{ctx ? ctx.adminUser.role : "no-role"}</span>
    </div>
  );
}

describe("AdminSessionContext", () => {
  it("provides null outside provider and admin value inside provider", () => {
    const { rerender } = render(<Consumer />);
    expect(screen.getByText("none")).toBeInTheDocument();

    rerender(
      <AdminSessionProvider
        value={{
          session: {
            tokens: { accessToken: "tok", idToken: "id", expiresIn: 3600, tokenType: "Bearer" },
            user: {
              id: "adm-1",
              email: "admin@example.com",
              role: "ADMIN",
              status: "ACTIVE",
              fullName: "Admin",
              defaultSourceLang: "vi-VN",
              defaultTargetLangs: ["en-US"],
              timezone: "UTC",
            },
          },
          adminUser: {
            id: "adm-1",
            email: "admin@example.com",
            role: "ADMIN",
            status: "ACTIVE",
            fullName: "Admin",
            phoneNumber: null,
            bio: null,
            avatarUrl: null,
            timezone: "UTC",
            defaultSourceLang: "vi-VN",
            defaultTargetLangs: ["en-US"],
            companyName: null,
            taxCode: null,
            companyAddress: null,
            preferences: {},
            wallet: null,
          },
        }}
      >
        <Consumer />
      </AdminSessionProvider>
    );
    expect(screen.getByText("admin@example.com")).toBeInTheDocument();
    expect(screen.getByText("ADMIN")).toBeInTheDocument();
  });
});
