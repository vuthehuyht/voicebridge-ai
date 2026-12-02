import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { type WalletDetail, updateWalletSettings } from "@/lib/wallet-api";
import { AutoDegradeToggle } from "./auto-degrade-toggle";

vi.mock("@/lib/wallet-api", () => ({ updateWalletSettings: vi.fn() }));

const WALLET = { autoDegradeTts: false } as WalletDetail;

function makeFeedback() {
  return { showError: vi.fn(), showStatus: vi.fn(), clear: vi.fn(), clearError: vi.fn() };
}

describe("AutoDegradeToggle", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("is locked behind PRO+ and never calls the API", () => {
    render(
      <AutoDegradeToggle
        walletDetail={WALLET}
        isAllowed={false}
        onWalletChange={vi.fn()}
        feedback={makeFeedback()}
      />
    );

    expect(screen.getByText("PRO+")).toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "Tự động hạ cấp TTS" })).toBeDisabled();
  });

  it("toggles the setting and reports the new state", async () => {
    const updated = { autoDegradeTts: true } as WalletDetail;
    vi.mocked(updateWalletSettings).mockResolvedValue(updated);
    const onWalletChange = vi.fn();
    const feedback = makeFeedback();
    render(
      <AutoDegradeToggle
        walletDetail={WALLET}
        isAllowed
        onWalletChange={onWalletChange}
        feedback={feedback}
      />
    );

    fireEvent.click(screen.getByRole("switch", { name: "Tự động hạ cấp TTS" }));

    await waitFor(() => expect(onWalletChange).toHaveBeenCalledWith(updated));
    expect(updateWalletSettings).toHaveBeenCalledWith(true);
    expect(feedback.showStatus).toHaveBeenCalledWith(
      expect.stringContaining("Đã bật tự động hạ cấp TTS")
    );
  });
});
