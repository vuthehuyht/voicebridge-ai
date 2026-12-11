import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  clearAdminDeletedCooldown,
  clearAdminRateLimit,
  getAdminAntiAbuseDomains,
  listAdminDeletedCooldowns,
  listAdminRateLimits,
  updateAdminAntiAbuseDomains,
} from "@/lib/admin-api";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { HostAntiAbusePanel } from "./host-anti-abuse-panel";

vi.mock("@/lib/admin-api", () => ({
  getAdminAntiAbuseDomains: vi.fn(),
  updateAdminAntiAbuseDomains: vi.fn(),
  listAdminRateLimits: vi.fn(),
  clearAdminRateLimit: vi.fn(),
  listAdminDeletedCooldowns: vi.fn(),
  clearAdminDeletedCooldown: vi.fn(),
}));

describe("HostAntiAbusePanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setCurrentLocale("en");
    vi.mocked(getAdminAntiAbuseDomains).mockResolvedValue({
      builtinDomains: ["mailinator.com"],
      customDomains: ["spam.example"],
    });
    vi.mocked(listAdminRateLimits).mockResolvedValue({
      items: [{ ip: "198.51.100.9", attempts: 4, maxAttempts: 5, ttlSeconds: 600 }],
    });
    vi.mocked(listAdminDeletedCooldowns).mockResolvedValue({
      items: [
        {
          id: "cd-1",
          emailHash: "abcdef1234567890abcdef",
          deletedAt: "2026-12-09T00:00:00Z",
          reRegisterAllowedAt: "2026-12-16T00:00:00Z",
          deletionCount: 1,
          isActive: true,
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

  it("renders domains, rate limits, cooldowns, and submits confirm-reason actions", async () => {
    vi.mocked(updateAdminAntiAbuseDomains).mockResolvedValue({
      builtinDomains: ["mailinator.com"],
      customDomains: ["spam.example", "bad.xyz"],
    });
    vi.mocked(clearAdminRateLimit).mockResolvedValue(undefined);
    vi.mocked(clearAdminDeletedCooldown).mockResolvedValue(undefined);

    render(
      <I18nProvider>
        <HostAntiAbusePanel />
      </I18nProvider>
    );

    expect(await screen.findByText("spam.example")).toBeInTheDocument();
    expect(screen.getByText("198.51.100.9")).toBeInTheDocument();

    // Add domain flow
    fireEvent.change(screen.getByPlaceholderText("e.g. tempmail.example"), {
      target: { value: "bad.xyz" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add domain" }));
    fireEvent.change(screen.getByPlaceholderText(/Enter a clear reason/i), {
      target: { value: "Block spam domain" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Confirm Action" }));

    await waitFor(() => {
      expect(updateAdminAntiAbuseDomains).toHaveBeenCalledWith({
        addDomains: ["bad.xyz"],
        reason: "Block spam domain",
      });
    });

    // Unblock IP flow
    fireEvent.click(screen.getByRole("button", { name: "Unblock IP" }));
    fireEvent.change(screen.getByPlaceholderText(/Enter a clear reason/i), {
      target: { value: "Office NAT false positive" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Confirm Action" }));

    await waitFor(() => {
      expect(clearAdminRateLimit).toHaveBeenCalledWith(
        "198.51.100.9",
        "Office NAT false positive"
      );
    });

    // Clear cooldown flow
    fireEvent.click(screen.getByRole("button", { name: "Clear Cooldown" }));
    fireEvent.change(screen.getByPlaceholderText(/Enter a clear reason/i), {
      target: { value: "Customer support request" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Confirm Action" }));

    await waitFor(() => {
      expect(clearAdminDeletedCooldown).toHaveBeenCalledWith("cd-1", "Customer support request");
    });

    // Targeted reloads: domains never re-fetched after initial load; rateLimits only re-fetched once on unblock
    expect(getAdminAntiAbuseDomains).toHaveBeenCalledTimes(1);
    expect(listAdminRateLimits).toHaveBeenCalledTimes(2);
  });

  it("searches deleted cooldowns by email without re-fetching domains or rate limits", async () => {
    render(
      <I18nProvider>
        <HostAntiAbusePanel />
      </I18nProvider>
    );

    expect(await screen.findByText("spam.example")).toBeInTheDocument();

    fireEvent.change(screen.getByPlaceholderText("Lookup by exact email..."), {
      target: { value: "oops@example.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Lookup" }));

    await waitFor(() => {
      expect(listAdminDeletedCooldowns).toHaveBeenLastCalledWith({
        email: "oops@example.com",
        activeOnly: true,
      });
    });

    expect(getAdminAntiAbuseDomains).toHaveBeenCalledTimes(1);
    expect(listAdminRateLimits).toHaveBeenCalledTimes(1);
    expect(screen.getByText("spam.example")).toBeInTheDocument();
  });

  it("closes modal on unblockIp refresh failure and preserves cooldownEmail on Retry", async () => {
    vi.mocked(clearAdminRateLimit).mockResolvedValueOnce(undefined);
    vi.mocked(listAdminRateLimits)
      .mockResolvedValueOnce({
        items: [{ ip: "198.51.100.9", attempts: 4, maxAttempts: 5, ttlSeconds: 600 }],
      })
      .mockRejectedValueOnce(new Error("Redis timeout"));

    render(
      <I18nProvider>
        <HostAntiAbusePanel />
      </I18nProvider>
    );

    expect(await screen.findByText("198.51.100.9")).toBeInTheDocument();

    // Set cooldownEmail filter first
    fireEvent.change(screen.getByPlaceholderText("Lookup by exact email..."), {
      target: { value: "keep@example.com" },
    });

    // Unblock IP -> mutation succeeds, refresh fails -> modal closes and error banner shows Retry
    fireEvent.click(screen.getByRole("button", { name: "Unblock IP" }));
    fireEvent.change(screen.getByPlaceholderText(/Enter a clear reason/i), {
      target: { value: "False positive" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Confirm Action" }));

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("Unable to load anti-abuse data.");

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => {
      expect(listAdminDeletedCooldowns).toHaveBeenLastCalledWith({
        email: "keep@example.com",
        activeOnly: true,
      });
    });
  });
});
