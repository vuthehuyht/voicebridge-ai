import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { QuickTopupModal } from "./quick-topup-modal";
import { saveAuthSession, clearAuthSession } from "@/lib/auth-storage";

function loginHost() {
  saveAuthSession(
    {
      tokens: { accessToken: "host-jwt", idToken: "id-jwt", expiresIn: 3600, tokenType: "Bearer" },
      user: {
        id: "host-1",
        email: "host@example.com",
        role: "HOST",
        status: "ACTIVE",
        fullName: "Host",
        avatarUrl: null,
        defaultSourceLang: "vi-VN",
        defaultTargetLangs: ["en-US"],
        timezone: "Asia/Ho_Chi_Minh",
      },
    },
    true
  );
}

function mockQuickTopupFetches(checkoutUrl: string) {
  vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
    const url = String(input);
    if (url.endsWith("/api/v1/credit-packs")) {
      return Promise.resolve(
        new Response(
          JSON.stringify({
            planCode: "PRO",
            topupBonusPct: 10,
            packs: [
              {
                code: "PACK_S",
                name: "Starter Pack",
                priceUsd: "10.00",
                baseCredits: "1000.00",
                bonusPct: 10,
                bonusCredits: "100.00",
                totalCredits: "1100.00",
                sortOrder: 1,
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );
    }
    if (url.endsWith("/api/v1/wallets/topup")) {
      return Promise.resolve(
        new Response(
          JSON.stringify({
            sessionId: "cs_test_1",
            checkoutUrl,
            transactionId: "tx_1",
            provider: "STRIPE",
            amountUsd: "10.00",
            creditsGranted: "1100.00",
            bonusCredits: "100.00",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );
    }
    return Promise.resolve(new Response("{}", { status: 404 }));
  });
}

describe("QuickTopupModal", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    clearAuthSession();
  });

  it("loads credit packs and opens Stripe Checkout in a new tab without closing the live room", async () => {
    loginHost();

    const openSpy = vi.spyOn(window, "open").mockImplementation(() => null);
    const onClose = vi.fn();

    mockQuickTopupFetches("https://checkout.stripe.com/pay/cs_test_1");

    render(<QuickTopupModal isOpen onClose={onClose} />);

    expect(await screen.findByText("Starter Pack")).toBeInTheDocument();
    expect(screen.getByText("+10% Bonus")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Nạp ngay/i }));

    await waitFor(() => {
      expect(openSpy).toHaveBeenCalledWith(
        "https://checkout.stripe.com/pay/cs_test_1",
        "_blank",
        "noopener,noreferrer"
      );
    });
    expect(onClose).toHaveBeenCalled();
  });

  it("refuses to open a checkout URL outside Stripe and keeps the modal open with an error", async () => {
    loginHost();
    const openSpy = vi.spyOn(window, "open").mockImplementation(() => null);
    const onClose = vi.fn();
    mockQuickTopupFetches("https://evil.example.com/phish");

    render(<QuickTopupModal isOpen onClose={onClose} />);
    fireEvent.click(await screen.findByRole("button", { name: /Nạp ngay/i }));

    expect(await screen.findByText(/Liên kết thanh toán không hợp lệ/)).toBeInTheDocument();
    expect(openSpy).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
  });
});
