import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { HostSubscriptionModal } from "./host-subscription-modal";

describe("HostSubscriptionModal", () => {
  beforeEach(() => {
    setCurrentLocale("en");
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("validates duration, audit reason, Escape key, and submits manual B2B plan payload", () => {
    const onConfirm = vi.fn();
    const onClose = vi.fn();
    render(
      <I18nProvider>
        <HostSubscriptionModal
          isOpen
          currentPlanCode="PRO"
          serverError="Backend error"
          onClose={onClose}
          onConfirm={onConfirm}
        />
      </I18nProvider>
    );

    expect(screen.getByRole("alert")).toHaveTextContent("Backend error");
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);

    fireEvent.change(screen.getByLabelText("Plan"), { target: { value: "ENTERPRISE" } });
    fireEvent.change(screen.getByLabelText("Duration (days)"), { target: { value: "-5" } });
    fireEvent.click(screen.getByRole("button", { name: "Assign B2B Plan" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/between 1 and 3650 days/i);

    fireEvent.change(screen.getByLabelText("Duration (days)"), { target: { value: "90" } });
    fireEvent.click(screen.getByRole("button", { name: "Assign B2B Plan" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/3 and 1000 characters/i);

    fireEvent.change(screen.getByLabelText("Audit reason (3–1000 characters)"), {
      target: { value: "Annual contract #42" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Assign B2B Plan" }));

    expect(onConfirm).toHaveBeenCalledWith({
      planCode: "ENTERPRISE",
      durationDays: 90,
      grantMonthlyCredits: true,
      reason: "Annual contract #42",
    });
  });
});
