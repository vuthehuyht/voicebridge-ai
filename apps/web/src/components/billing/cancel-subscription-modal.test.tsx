import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@/lib/api-base";
import { cancelMySubscription, type SubscriptionDetail } from "@/lib/plan-api";
import { CancelSubscriptionModal } from "./cancel-subscription-modal";

vi.mock("@/lib/plan-api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/plan-api")>()),
  cancelMySubscription: vi.fn(),
}));

function renderModal() {
  const props = {
    planName: "Pro",
    periodEndFormatted: "01/12/2026",
    onClose: vi.fn(),
    onCancelled: vi.fn(),
    onBeforeCancel: vi.fn(),
  };
  render(<CancelSubscriptionModal {...props} />);
  return props;
}

describe("CancelSubscriptionModal", () => {
  afterEach(() => {
    vi.mocked(cancelMySubscription).mockReset();
  });

  it("focuses the keep-plan button and closes on Escape", () => {
    const props = renderModal();

    expect(screen.getByRole("button", { name: "Giữ lại gói" })).toHaveFocus();
    expect(screen.getByText("01/12/2026")).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });

    expect(props.onClose).toHaveBeenCalledTimes(1);
  });

  it("clears page banners, then reports the updated subscription", async () => {
    const updated = { planCode: "PRO", cancelAtPeriodEnd: true } as SubscriptionDetail;
    vi.mocked(cancelMySubscription).mockResolvedValue(updated);
    const props = renderModal();

    fireEvent.click(screen.getByRole("button", { name: "Xác nhận hủy gia hạn" }));

    await waitFor(() => expect(props.onCancelled).toHaveBeenCalledWith(updated));
    expect(props.onBeforeCancel).toHaveBeenCalledTimes(1);
  });

  it("shows the API error inside the modal and re-enables its buttons", async () => {
    vi.mocked(cancelMySubscription).mockRejectedValue(
      new ApiError(400, "BAD_REQUEST", "Không thể hủy.")
    );
    const props = renderModal();

    fireEvent.click(screen.getByRole("button", { name: "Xác nhận hủy gia hạn" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Yêu cầu không hợp lệ. Vui lòng kiểm tra lại thông tin."
    );
    expect(screen.getByRole("button", { name: "Giữ lại gói" })).toBeEnabled();
    expect(props.onCancelled).not.toHaveBeenCalled();
  });
});
