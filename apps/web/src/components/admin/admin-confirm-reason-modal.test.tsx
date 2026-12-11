import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { AdminConfirmReasonModal } from "./admin-confirm-reason-modal";

describe("AdminConfirmReasonModal", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("validates minimum reason length and submits trimmed reason", async () => {
    setCurrentLocale("en");
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    const onClose = vi.fn();

    render(
      <I18nProvider>
        <AdminConfirmReasonModal
          isOpen={true}
          title="Suspend Host"
          description="This will revoke active sessions."
          onClose={onClose}
          onConfirm={onConfirm}
        />
      </I18nProvider>
    );

    const submitBtn = screen.getByRole("button", { name: "Confirm Action" });
    fireEvent.click(submitBtn);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Audit reason must be between 3 and 1000 characters."
    );
    expect(onConfirm).not.toHaveBeenCalled();

    const input = screen.getByLabelText("Audit reason (required)");
    fireEvent.change(input, { target: { value: "  Confirmed fraud chargeback  " } });
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(onConfirm).toHaveBeenCalledWith("Confirmed fraud chargeback");
    });
  });

  it("closes on Escape when not submitting", () => {
    setCurrentLocale("en");
    const onClose = vi.fn();
    render(
      <I18nProvider>
        <AdminConfirmReasonModal
          isOpen={true}
          title="Confirm"
          onClose={onClose}
          onConfirm={vi.fn()}
        />
      </I18nProvider>
    );

    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("displays serverError inside the modal", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <AdminConfirmReasonModal
          isOpen={true}
          title="Confirm"
          serverError="Backend rejected action"
          onClose={vi.fn()}
          onConfirm={vi.fn()}
        />
      </I18nProvider>
    );
    expect(screen.getByRole("alert")).toHaveTextContent("Backend rejected action");
  });
});
