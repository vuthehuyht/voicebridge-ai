import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { AdminModalShell, isValidAuditReason } from "./admin-modal-shell";

describe("AdminModalShell", () => {
  beforeEach(() => {
    setCurrentLocale("en");
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("validates audit reason length boundaries", () => {
    expect(isValidAuditReason("ab")).toBe(false);
    expect(isValidAuditReason("  abc  ")).toBe(true);
    expect(isValidAuditReason("x".repeat(1001))).toBe(false);
  });

  it("portals the overlay to document.body so a space-y parent cannot offset it", () => {
    render(
      <I18nProvider>
        <div className="space-y-6" data-testid="page">
          <section>Page content</section>
          <AdminModalShell
            isOpen
            titleId="portal-title"
            title="Portal Modal"
            submitLabel="Save"
            onClose={vi.fn()}
            onSubmit={vi.fn()}
          >
            <div>Body</div>
          </AdminModalShell>
        </div>
      </I18nProvider>
    );

    const overlay = screen.getByRole("dialog");
    expect(overlay.parentElement).toBe(document.body);
    expect(screen.getByTestId("page")).not.toContainElement(overlay);
    // Tailwind v3 has no backdrop-blur-xs; it silently produced no blur.
    expect(overlay).toHaveClass("backdrop-blur-sm");
  });

  it("renders title, error, submit, and blocks Escape while submitting", () => {
    const onClose = vi.fn();
    const onSubmit = vi.fn((e: React.FormEvent) => e.preventDefault());

    const { rerender } = render(
      <I18nProvider>
        <AdminModalShell
          isOpen
          titleId="shell-title"
          title="Test Modal"
          submitLabel="Save"
          error="Something failed"
          onClose={onClose}
          onSubmit={onSubmit}
        >
          <div>Body</div>
        </AdminModalShell>
      </I18nProvider>
    );

    expect(screen.getByRole("dialog")).toHaveAttribute("aria-labelledby", "shell-title");
    expect(screen.getByRole("alert")).toHaveTextContent("Something failed");

    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(onSubmit).toHaveBeenCalledTimes(1);

    const cancelButtons = screen.getAllByRole("button", { name: "Cancel" });
    expect(cancelButtons).toHaveLength(2);
    fireEvent.click(cancelButtons[0]);
    fireEvent.click(cancelButtons[1]);
    expect(onClose).toHaveBeenCalledTimes(3);

    rerender(
      <I18nProvider>
        <AdminModalShell
          isOpen
          titleId="shell-title"
          title="Test Modal"
          description="Extra context"
          submitLabel="Save"
          isSubmitting
          onClose={onClose}
          onSubmit={onSubmit}
        >
          <div>Body</div>
        </AdminModalShell>
      </I18nProvider>
    );

    expect(screen.getByText("Extra context")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Processing..." })).toBeDisabled();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(3);

    rerender(
      <I18nProvider>
        <AdminModalShell
          isOpen={false}
          titleId="shell-title"
          title="Test Modal"
          submitLabel="Save"
          onClose={onClose}
          onSubmit={onSubmit}
        >
          <div>Body</div>
        </AdminModalShell>
      </I18nProvider>
    );

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(3);
  });
});
