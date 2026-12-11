import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { listAdminHosts } from "@/lib/admin-api";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import AdminHostsPage from "./page";

vi.mock("@/lib/admin-api", () => ({
  listAdminHosts: vi.fn(),
  getAdminAntiAbuseDomains: vi.fn().mockResolvedValue({ builtinDomains: [], customDomains: [] }),
  listAdminRateLimits: vi.fn().mockResolvedValue({ items: [] }),
  listAdminDeletedCooldowns: vi
    .fn()
    .mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 20 }),
}));

describe("AdminHostsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setCurrentLocale("en");
    vi.mocked(listAdminHosts).mockResolvedValue({
      items: [
        {
          id: "host-1",
          email: "alice@example.com",
          fullName: "Alice Nguyen",
          role: "HOST",
          status: "ACTIVE",
          planCode: "PRO",
          totalCredits: 520,
          createdAt: "2026-12-01T00:00:00Z",
        },
      ],
      total: 1,
      page: 1,
      pageSize: 20,
    });
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("loads host directory, filters by search/plan/status, and switches to anti-abuse tab", async () => {
    render(
      <I18nProvider>
        <AdminHostsPage />
      </I18nProvider>
    );

    expect(await screen.findByText("Alice Nguyen")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "360° View" })).toHaveAttribute(
      "href",
      "/admin/hosts/host-1"
    );

    fireEvent.change(screen.getByPlaceholderText("Search by email, name, or Host ID..."), {
      target: { value: "alice" },
    });
    fireEvent.change(screen.getByLabelText("Plan filter"), { target: { value: "PRO" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));

    await waitFor(() => {
      expect(listAdminHosts).toHaveBeenLastCalledWith({
        search: "alice",
        planCode: "PRO",
        status: "",
        page: 1,
        pageSize: 20,
      });
    });

    fireEvent.click(screen.getByRole("button", { name: "Anti-Abuse" }));
    expect(await screen.findByText("Disposable Email Blocklist")).toBeInTheDocument();
  });
});
