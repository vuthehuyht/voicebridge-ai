import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { updateAdminKillswitch, updateAdminSystemBanner } from "@/lib/admin-api";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { AdminSystemOpsTab } from "./admin-system-ops-tab";

vi.mock("@/lib/admin-api", () => ({
  updateAdminKillswitch: vi.fn(),
  updateAdminSystemBanner: vi.fn(),
}));

describe("AdminSystemOpsTab", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setCurrentLocale("en");
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("shows degraded Redis badge, validates kill-switch reason, and submits provider/lang toggles + cleared banner expiry", async () => {
    vi.mocked(updateAdminKillswitch).mockResolvedValue({
      textOnlyGlobal: false,
      disabledProviders: ["azure_speech"],
      disabledLanguages: ["vi-VN"],
      providerErrorCounts5xx: {},
      updatedAt: "2026-12-11T00:00:00Z",
      updatedBy: "adm-1",
      reason: "Azure 5xx",
    });
    vi.mocked(updateAdminSystemBanner).mockResolvedValue({
      enabled: false,
      severity: "info",
      messageVi: "",
      messageEn: "",
      expiresAt: null,
      updatedAt: "2026-12-11T00:00:00Z",
    });

    const onSuccessFeedback = vi.fn();
    render(
      <I18nProvider>
        <AdminSystemOpsTab
          workers={{
            failedTranscriptExports: 1,
            pendingBillingJournals: 0,
            inflightBillingJournals: 0,
            activeRoomsCount: 2,
            redisOk: false,
            checkedAt: "2026-12-11T00:00:00Z",
          }}
          initialKillswitch={{
            textOnlyGlobal: false,
            disabledProviders: [],
            disabledLanguages: [],
            providerErrorCounts5xx: {},
            updatedAt: null,
            updatedBy: null,
            reason: null,
          }}
          initialBanner={{
            enabled: true,
            severity: "warning",
            messageVi: "Bao tri",
            messageEn: "Maintenance",
            expiresAt: "2026-12-12T10:30:00Z",
            updatedAt: null,
          }}
          onSuccessFeedback={onSuccessFeedback}
        />
      </I18nProvider>
    );

    expect(screen.getByRole("status")).toHaveTextContent(/Redis degraded/i);

    // Validation on short reason
    fireEvent.click(screen.getByRole("button", { name: "Save Kill-switch" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/3 and 1000/i);
    expect(updateAdminKillswitch).not.toHaveBeenCalled();

    fireEvent.click(screen.getByLabelText("azure_speech"));
    fireEvent.click(screen.getByLabelText("vi-VN"));
    const reasonInputs = screen.getAllByLabelText("Audit reason (required)");
    fireEvent.change(reasonInputs[0], { target: { value: "Azure 5xx" } });
    fireEvent.click(screen.getByRole("button", { name: "Save Kill-switch" }));

    await waitFor(() => {
      expect(updateAdminKillswitch).toHaveBeenCalledWith({
        textOnlyGlobal: false,
        disabledProviders: ["azure_speech"],
        disabledLanguages: ["vi-VN"],
        reason: "Azure 5xx",
      });
    });
    // Success feedback is handed up untranslated so the parent banner follows locale switches.
    expect(onSuccessFeedback).toHaveBeenCalledTimes(1);
    const feedback = onSuccessFeedback.mock.calls[0][0] as (locale: "vi" | "en") => string;
    expect(feedback("en")).toBe("Operations configuration updated successfully.");
    expect(feedback("vi")).toBe("Đã cập nhật cấu hình vận hành thành công.");

    // Clearing banner expiry sends clearExpiresAt: true
    fireEvent.change(screen.getByLabelText("Auto-hide at (optional)"), { target: { value: "" } });
    fireEvent.change(reasonInputs[1], { target: { value: "Remove expiry" } });
    fireEvent.click(screen.getByRole("button", { name: "Save System Banner" }));

    await waitFor(() => {
      expect(updateAdminSystemBanner).toHaveBeenCalledWith(
        expect.objectContaining({
          expiresAt: null,
          clearExpiresAt: true,
          reason: "Remove expiry",
        })
      );
    });
  });
});
