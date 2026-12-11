import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AdminAuditLogItem } from "@/lib/admin-api";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { AdminAuditLogsTab } from "./admin-audit-logs-tab";

const mockLog: AdminAuditLogItem = {
  id: "log-1",
  adminId: "adm-1",
  adminEmail: "admin@example.com",
  action: "ROOM_FORCE_END",
  targetType: "ROOM",
  targetId: "room-1",
  reason: "Abuse shutdown",
  beforeJson: { status: "ACTIVE" },
  afterJson: { status: "ENDED" },
  ipAddress: "127.0.0.1",
  createdAt: "2026-12-11T00:00:00Z",
};

describe("AdminAuditLogsTab", () => {
  beforeEach(() => {
    setCurrentLocale("en");
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("renders empty state when no logs match", () => {
    render(
      <I18nProvider>
        <AdminAuditLogsTab
          logs={[]}
          page={1}
          total={0}
          totalPages={1}
          isLoading={false}
          isExporting={false}
          onApplyFilters={vi.fn()}
          onPageChange={vi.fn()}
          onExportCsv={vi.fn()}
          onInspectDiff={vi.fn()}
        />
      </I18nProvider>
    );

    expect(screen.getByText("No audit logs match the current filters.")).toBeInTheDocument();
  });

  it("submits filters, paginates, exports CSV, and opens diff modal", () => {
    const onApplyFilters = vi.fn();
    const onPageChange = vi.fn();
    const onExportCsv = vi.fn();
    const onInspectDiff = vi.fn();

    render(
      <I18nProvider>
        <AdminAuditLogsTab
          logs={[mockLog]}
          page={2}
          total={25}
          totalPages={3}
          isLoading={false}
          isExporting={false}
          onApplyFilters={onApplyFilters}
          onPageChange={onPageChange}
          onExportCsv={onExportCsv}
          onInspectDiff={onInspectDiff}
        />
      </I18nProvider>
    );

    fireEvent.change(screen.getByPlaceholderText("Search action, target, email, or reason..."), {
      target: { value: "Abuse" },
    });
    fireEvent.change(screen.getByPlaceholderText("Filter action (e.g. ROOM_FORCE_END)"), {
      target: { value: "ROOM_FORCE_END" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(onApplyFilters).toHaveBeenCalledWith({
      q: "Abuse",
      action: "ROOM_FORCE_END",
      dateFrom: "",
      dateTo: "",
    });

    fireEvent.click(screen.getByRole("button", { name: "Previous" }));
    expect(onPageChange).toHaveBeenCalledWith(1);

    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(onPageChange).toHaveBeenCalledWith(3);

    fireEvent.click(screen.getByRole("button", { name: "Export Audit CSV" }));
    expect(onExportCsv).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "View Diff" }));
    expect(onInspectDiff).toHaveBeenCalledWith(mockLog);
  });
});
