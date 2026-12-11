import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AdminAuditLogItem } from "@/lib/admin-api";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { AuditLogDiffModal } from "./audit-log-diff-modal";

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

describe("AuditLogDiffModal", () => {
  beforeEach(() => {
    setCurrentLocale("en");
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("renders beforeJson and afterJson diff and closes on button click", () => {
    const onClose = vi.fn();
    render(
      <I18nProvider>
        <AuditLogDiffModal log={mockLog} onClose={onClose} />
      </I18nProvider>
    );

    expect(screen.getByText(/ROOM_FORCE_END/)).toBeInTheDocument();
    expect(screen.getByText(/"ACTIVE"/)).toBeInTheDocument();
    expect(screen.getByText(/"ENDED"/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
