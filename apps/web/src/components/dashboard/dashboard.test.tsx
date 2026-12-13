import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import DashboardLayout from "@/app/(dashboard)/layout";
import DashboardPage from "@/app/(dashboard)/dashboard/page";
import { getAuthSession, saveAuthSession } from "@/lib/auth-storage";
import { DEFAULT_FREE_ENTITLEMENTS } from "@/lib/plan-api";

const pushMock = vi.fn();
const replaceMock = vi.fn();
const routerMock = { push: pushMock, replace: replaceMock };

vi.mock("next/navigation", () => ({
  useRouter: () => routerMock,
  usePathname: () => "/dashboard",
}));

function buildAccountMeResponse(options?: { free?: boolean }) {
  const isFree = options?.free ?? false;
  return new Response(
    JSON.stringify({
      id: isFree ? "user-free" : "user-1",
      email: isFree ? "free@example.com" : "host@example.com",
      role: "HOST",
      status: "ACTIVE",
      fullName: isFree ? "Free Host" : "Nguyen Van A",
      wallet: {
        balance: "200.00",
        totalCredits: "200.00",
        promoCredits: "200.00",
        promoExpiresAt: "2026-12-20T00:00:00Z",
        planCredits: "0.00",
        planCreditsExpiresAt: null,
        topupCredits: "0.00",
        autoDegradeTts: true,
        autoTopupEnabled: false,
      },
      subscription: isFree
        ? {
            planCode: "FREE",
            planName: "Free",
            status: "ACTIVE",
            paymentProvider: "SYSTEM",
            currentPeriodEnd: null,
            cancelAtPeriodEnd: false,
          }
        : {
            planCode: "ENTERPRISE",
            planName: "Enterprise",
            status: "ACTIVE",
            paymentProvider: "STRIPE",
            currentPeriodEnd: "2026-12-20T00:00:00Z",
            cancelAtPeriodEnd: false,
          },
      entitlements: isFree
        ? DEFAULT_FREE_ENTITLEMENTS
        : {
            ...DEFAULT_FREE_ENTITLEMENTS,
            allowedRoomModes: ["1_ON_1", "BROADCAST"],
            maxTargetLangs: 10,
            maxListeners: 1000,
            maxRoomDurationMinutes: null,
            allowTts: true,
            allowListenerDownload: true,
            allowAutoTopup: true,
          },
    }),
    { status: 200, headers: { "Content-Type": "application/json" } }
  );
}

function buildCreditPacksResponse(planCode = "ENTERPRISE") {
  return new Response(
    JSON.stringify({
      planCode,
      topupBonusPct: 0,
      packs: [
        {
          code: "PACK_S",
          name: "Starter Pack",
          priceUsd: "10.00",
          baseCredits: "1000.00",
          bonusPct: 0,
          bonusCredits: "0.00",
          totalCredits: "1000.00",
          sortOrder: 1,
        },
        {
          code: "PACK_M",
          name: "Growth Pack",
          priceUsd: "30.00",
          baseCredits: "3000.00",
          bonusPct: 0,
          bonusCredits: "0.00",
          totalCredits: "3000.00",
          sortOrder: 2,
        },
        {
          code: "PACK_L",
          name: "Scale Pack",
          priceUsd: "100.00",
          baseCredits: "10000.00",
          bonusPct: 0,
          bonusCredits: "0.00",
          totalCredits: "10000.00",
          sortOrder: 3,
        },
      ],
    }),
    { status: 200, headers: { "Content-Type": "application/json" } }
  );
}

function stubDashboardFetches(handlers?: {
  refresh?: () => Promise<Response>;
  logout?: (init?: RequestInit) => Promise<Response>;
  me?: () => Promise<Response>;
  packs?: () => Promise<Response>;
  topup?: (init?: RequestInit) => Promise<Response>;
  txStatus?: () => Promise<Response>;
}) {
  return vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
    const url = String(input);
    if (url.endsWith("/api/v1/auth/refresh")) {
      return handlers?.refresh
        ? handlers.refresh()
        : Promise.resolve(new Response(null, { status: 401 }));
    }
    if (url.endsWith("/api/v1/auth/logout")) {
      return handlers?.logout
        ? handlers.logout(init)
        : Promise.resolve(new Response(null, { status: 204 }));
    }
    if (url.endsWith("/api/v1/users/me")) {
      return handlers?.me
        ? handlers.me()
        : Promise.resolve(buildAccountMeResponse());
    }
    if (url.endsWith("/api/v1/credit-packs")) {
      return handlers?.packs
        ? handlers.packs()
        : Promise.resolve(buildCreditPacksResponse());
    }
    if (url.includes("/api/v1/rooms") && url.includes("/qr")) {
      return Promise.resolve(new Response("<svg></svg>", { status: 200, headers: { "Content-Type": "image/svg+xml" } }));
    }
    if (url.includes("/api/v1/rooms") && init?.method === "POST") {
      const body = init.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
      return Promise.resolve(
        new Response(
          JSON.stringify({
            roomId: "rm_created_1",
            roomCode: "849-201",
            hostId: "user-1",
            title: String(body.title ?? "Phiên dịch mới"),
            mode: String(body.mode ?? "BROADCAST"),
            status: "IDLE",
            sourceLang: String(body.sourceLang ?? "vi-VN"),
            targetLangs: Array.isArray(body.targetLangs) ? body.targetLangs : ["en-US"],
            maxListeners: 1000,
            activeListeners: 0,
            hasPasscode: Boolean(body.passcode),
            allowListenerDownload: Boolean(body.allowListenerDownload),
            maxDurationMinutes: null,
            joinUrl: "http://localhost:3000/r/849-201",
            estimatedBurnRatePerMinCredits: "8.30",
            duplexRouting: { enabled: false, pair: [], burnRateMultiplier: 1 },
            totalCreditsUsed: "0.00",
            totalDurationSec: 0,
            transcriptStatus: "NONE",
            summaryStatus: "NONE",
            startedAt: null,
            endedAt: null,
            createdAt: "2026-11-28T00:00:00Z",
          }),
          { status: 201, headers: { "Content-Type": "application/json" } }
        )
      );
    }
    if (url.includes("/api/v1/wallets/topup") && init?.method === "POST") {
      return handlers?.topup
        ? handlers.topup(init)
        : Promise.resolve(
            new Response(
              JSON.stringify({
                sessionId: null,
                checkoutUrl: null,
                transactionId: "TR123456",
                provider: "VIETQR",
                amountUsd: "30.00",
                creditsGranted: "3000.00",
                bonusCredits: "0.00",
                txCode: "TR123456",
                qrCodeDataUrl: "data:image/png;base64,iVBORw0KGgo=",
                qrPayload: "000201",
                amountVnd: 765000,
                exchangeRate: 25500,
                bankName: "TPBank",
                bankBin: "970423",
                accountNumber: "0000000001",
                accountName: "Tai khoan test",
                expiresAt: "2026-12-13T03:00:00Z",
              }),
              { status: 201, headers: { "Content-Type": "application/json" } }
            )
          );
    }
    if (url.includes("/api/v1/wallets/transactions/")) {
      return handlers?.txStatus
        ? handlers.txStatus()
        : Promise.resolve(
            new Response(
              JSON.stringify({
                transactionId: "TR123456",
                provider: "VIETQR",
                type: "TOP_UP",
                status: "PENDING",
                amountUsd: "30.00",
                amountVnd: 765000,
                creditsGranted: "3000.00",
                bonusCredits: "0.00",
                expiresAt: "2026-12-13T03:00:00Z",
                completedAt: null,
              }),
              { status: 200, headers: { "Content-Type": "application/json" } }
            )
          );
    }
    if (url.includes("/api/v1/rooms")) {
      return Promise.resolve(
        new Response(JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );
    }
    return Promise.reject(new Error(`Unexpected unmocked fetch URL: ${url}`));
  });
}

describe("Host Dashboard (SCR-02)", () => {
  beforeEach(() => {
    pushMock.mockReset();
    replaceMock.mockReset();
    window.localStorage.clear();
    window.sessionStorage.clear();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("shows dashboard skeleton while session recovery is in flight", async () => {
    let resolveRefresh!: (response: Response) => void;
    stubDashboardFetches({
      refresh: () =>
        new Promise<Response>((resolve) => {
          resolveRefresh = resolve;
        }),
    });

    render(
      <DashboardLayout>
        <DashboardPage />
      </DashboardLayout>
    );

    expect(screen.getByTestId("dashboard-skeleton")).toBeInTheDocument();

    resolveRefresh(
      new Response(
        JSON.stringify({
          tokens: {
            accessToken: "recovered-acc",
            idToken: "recovered-id",
            refreshToken: null,
            expiresIn: 3600,
            tokenType: "Bearer",
          },
          user: {
            id: "user-1",
            email: "host@example.com",
            role: "HOST",
            status: "ACTIVE",
            fullName: "Skeleton Host",
            defaultSourceLang: "vi-VN",
            defaultTargetLangs: ["en-US"],
            timezone: "Asia/Ho_Chi_Minh",
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    await waitFor(() => {
      expect(
        screen.getByRole("heading", { name: /xin chào, skeleton host/i })
      ).toBeInTheDocument();
    });
    expect(screen.queryByTestId("dashboard-skeleton")).toBeNull();
  });

  it("redirects to /login when there is no active auth session and silent refresh fails", async () => {
    stubDashboardFetches({
      refresh: () =>
        Promise.resolve(
          new Response(JSON.stringify({ error: { code: "UNAUTHORIZED", message: "Missing" } }), {
            status: 401,
            headers: { "Content-Type": "application/json" },
          })
        ),
    });

    render(
      <DashboardLayout>
        <DashboardPage />
      </DashboardLayout>
    );

    await waitFor(() => {
      expect(replaceMock).toHaveBeenCalledWith("/login");
    });
  });

  it("recovers expired session via silent refresh on dashboard mount", async () => {
    const fetchMock = stubDashboardFetches({
      refresh: () =>
        Promise.resolve(
          new Response(
            JSON.stringify({
              tokens: {
                accessToken: "recovered-acc",
                idToken: "recovered-id",
                refreshToken: null,
                expiresIn: 3600,
                tokenType: "Bearer",
              },
              user: {
                id: "user-1",
                email: "host@example.com",
                role: "HOST",
                status: "ACTIVE",
                fullName: "Recovered Host",
                defaultSourceLang: "vi-VN",
                defaultTargetLangs: ["en-US"],
                timezone: "Asia/Ho_Chi_Minh",
              },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        ),
    });

    render(
      <DashboardLayout>
        <DashboardPage />
      </DashboardLayout>
    );

    await waitFor(() => {
      expect(
        screen.getByRole("heading", { name: /xin chào, recovered host/i })
      ).toBeInTheDocument();
    });
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/api/v1/auth/refresh",
      expect.objectContaining({ method: "POST", credentials: "include" })
    );
    expect(replaceMock).not.toHaveBeenCalled();
  });

  it("proactively refreshes access token 60s before expiry", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-11-18T12:00:00Z"));

    saveAuthSession(
      {
        tokens: {
          accessToken: "acc-initial",
          idToken: "id-initial",
          expiresIn: 3600,
          tokenType: "Bearer",
        },
        user: {
          id: "user-1",
          email: "host@example.com",
          role: "HOST",
          status: "ACTIVE",
          fullName: "Nguyen Van A",
          defaultSourceLang: "vi-VN",
          defaultTargetLangs: ["en-US"],
          timezone: "Asia/Ho_Chi_Minh",
        },
      },
      true
    );

    const fetchMock = stubDashboardFetches({
      refresh: () =>
        Promise.resolve(
          new Response(
            JSON.stringify({
              tokens: {
                accessToken: "acc-proactive",
                idToken: "id-proactive",
                refreshToken: null,
                expiresIn: 3600,
                tokenType: "Bearer",
              },
              user: {
                id: "user-1",
                email: "host@example.com",
                role: "HOST",
                status: "ACTIVE",
                fullName: "Nguyen Van A",
                defaultSourceLang: "vi-VN",
                defaultTargetLangs: ["en-US"],
                timezone: "Asia/Ho_Chi_Minh",
              },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        ),
    });

    render(
      <DashboardLayout>
        <DashboardPage />
      </DashboardLayout>
    );

    expect(
      screen.getByRole("heading", { name: /xin chào, nguyen van a/i })
    ).toBeInTheDocument();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(3540 * 1000);
    });

    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/api/v1/auth/refresh",
      expect.objectContaining({ method: "POST", credentials: "include" })
    );
    expect(getAuthSession()?.tokens.accessToken).toBe("acc-proactive");
  });

  it("retries proactive refresh after transient network failure while token is still valid", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-11-18T12:00:00Z"));

    saveAuthSession(
      {
        tokens: {
          accessToken: "acc-initial",
          idToken: "id-initial",
          expiresIn: 3600,
          tokenType: "Bearer",
        },
        user: {
          id: "user-1",
          email: "host@example.com",
          role: "HOST",
          status: "ACTIVE",
          fullName: "Nguyen Van A",
          defaultSourceLang: "vi-VN",
          defaultTargetLangs: ["en-US"],
          timezone: "Asia/Ho_Chi_Minh",
        },
      },
      true
    );

    let refreshAttempts = 0;
    const fetchMock = stubDashboardFetches({
      refresh: () => {
        refreshAttempts += 1;
        if (refreshAttempts === 1) {
          return Promise.reject(new Error("Transient blip"));
        }
        return Promise.resolve(
          new Response(
            JSON.stringify({
              tokens: {
                accessToken: "acc-recovered-retry",
                idToken: "id-recovered-retry",
                refreshToken: null,
                expiresIn: 3600,
                tokenType: "Bearer",
              },
              user: {
                id: "user-1",
                email: "host@example.com",
                role: "HOST",
                status: "ACTIVE",
                fullName: "Nguyen Van A",
                defaultSourceLang: "vi-VN",
                defaultTargetLangs: ["en-US"],
                timezone: "Asia/Ho_Chi_Minh",
              },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      },
    });

    render(
      <DashboardLayout>
        <DashboardPage />
      </DashboardLayout>
    );

    await act(async () => {
      await vi.advanceTimersByTimeAsync(3540 * 1000);
    });
    expect(
      fetchMock.mock.calls.filter(([url]) => String(url).endsWith("/api/v1/auth/refresh"))
    ).toHaveLength(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(15 * 1000);
    });
    expect(
      fetchMock.mock.calls.filter(([url]) => String(url).endsWith("/api/v1/auth/refresh"))
    ).toHaveLength(2);
    expect(getAuthSession()?.tokens.accessToken).toBe("acc-recovered-retry");
  });

  it("refreshes on visibilitychange when tab returns near token expiry", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-11-18T12:00:00Z"));

    saveAuthSession(
      {
        tokens: {
          accessToken: "acc-initial",
          idToken: "id-initial",
          expiresIn: 3600,
          tokenType: "Bearer",
        },
        user: {
          id: "user-1",
          email: "host@example.com",
          role: "HOST",
          status: "ACTIVE",
          fullName: "Nguyen Van A",
          defaultSourceLang: "vi-VN",
          defaultTargetLangs: ["en-US"],
          timezone: "Asia/Ho_Chi_Minh",
        },
      },
      true
    );

    const fetchMock = stubDashboardFetches({
      refresh: () =>
        Promise.resolve(
          new Response(
            JSON.stringify({
              tokens: {
                accessToken: "acc-visibility",
                idToken: "id-visibility",
                refreshToken: null,
                expiresIn: 3600,
                tokenType: "Bearer",
              },
              user: {
                id: "user-1",
                email: "host@example.com",
                role: "HOST",
                status: "ACTIVE",
                fullName: "Nguyen Van A",
                defaultSourceLang: "vi-VN",
                defaultTargetLangs: ["en-US"],
                timezone: "Asia/Ho_Chi_Minh",
              },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        ),
    });

    render(
      <DashboardLayout>
        <DashboardPage />
      </DashboardLayout>
    );

    vi.setSystemTime(new Date("2026-11-18T12:59:30Z"));
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      get: () => "visible",
    });

    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });

    expect(
      fetchMock.mock.calls.filter(([url]) => String(url).endsWith("/api/v1/auth/refresh"))
    ).toHaveLength(1);
    expect(getAuthSession()?.tokens.accessToken).toBe("acc-visibility");
  });

  it("renders dashboard sections, supports top-up modal and room creation for authenticated host", async () => {
    saveAuthSession(
      {
        tokens: {
          accessToken: "acc-1",
          idToken: "id-1",
          refreshToken: "ref-1",
          expiresIn: 3600,
          tokenType: "Bearer",
        },
        user: {
          id: "user-1",
          email: "host@example.com",
          role: "HOST",
          status: "ACTIVE",
          fullName: "Nguyen Van A",
          defaultSourceLang: "vi-VN",
          defaultTargetLangs: ["en-US", "ja-JP"],
          timezone: "Asia/Ho_Chi_Minh",
        },
      },
      true
    );

    const fetchMock = stubDashboardFetches();

    render(
      <DashboardLayout>
        <DashboardPage />
      </DashboardLayout>
    );

    await waitFor(() => {
      expect(
        screen.getByRole("heading", { name: /xin chào, nguyen van a/i })
      ).toBeInTheDocument();
    });
    expect(screen.getByText("VoiceBridge AI")).toBeInTheDocument();
    expect(screen.queryByText("Host Studio")).not.toBeInTheDocument();

    expect(await screen.findByTestId("wallet-balance")).toHaveTextContent("200 Cr");
    expect(await screen.findByText(/đã chọn 2\/10 ngôn ngữ đích/i)).toBeInTheDocument();

    // Open Top-Up modal, choose VietQR 3.000 Cr pack (PACK_M), and open dynamic VietQR modal
    fireEvent.click(screen.getByRole("button", { name: /nạp tiền nhanh/i }));
    fireEvent.click(screen.getByRole("button", { name: /chuyển khoản vietqr/i }));
    fireEvent.click(screen.getByRole("button", { name: /3\.000 Cr/ }));
    fireEvent.click(screen.getByRole("button", { name: /xác nhận nạp 3\.000 Cr/i }));

    await waitFor(() => {
      expect(screen.getByText("TR123456")).toBeInTheDocument();
    });
    const topupCall = fetchMock.mock.calls.find(([url]) =>
      String(url).endsWith("/api/v1/wallets/topup")
    );
    expect(topupCall).toBeDefined();
    expect(JSON.parse(String(topupCall?.[1]?.body))).toMatchObject({
      packCode: "PACK_M",
      provider: "VIETQR",
    });
    // Balance must NOT be optimistically credited before SePay confirms payment
    expect(screen.getByTestId("wallet-balance")).toHaveTextContent("200 Cr");
    fireEvent.click(screen.getByRole("button", { name: /đóng hộp thoại vietqr/i }));

    // Create a new room
    fireEvent.change(screen.getByLabelText(/tên phòng họp/i), {
      target: { value: "Hội nghị Đối tác Q4" },
    });
    fireEvent.click(screen.getByRole("button", { name: /tạo & mở phòng dịch ngay/i }));

    // "Tạo & mở phòng" lands the Host in the new room's lobby.
    await waitFor(() => {
      expect(pushMock).toHaveBeenCalledWith("/dashboard/rooms/rm_created_1");
    });

    // Open account dropdown menu and verify enabled /dashboard/billing href
    fireEvent.click(screen.getByRole("button", { name: /mở menu tài khoản/i }));
    expect(screen.getByRole("menuitem", { name: /hồ sơ cá nhân/i })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: /cài đặt/i })).toBeInTheDocument();
    expect(
      screen.getByRole("menuitem", { name: /thanh toán & gói credit/i })
    ).toHaveAttribute("href", "/dashboard/billing");

    // Logout revokes the session on the backend, clears local state and redirects to /login
    fireEvent.click(screen.getByRole("menuitem", { name: /^đăng xuất$/i }));
    await waitFor(() => {
      expect(pushMock).toHaveBeenCalledWith("/login");
    });
    const logoutCall = fetchMock.mock.calls.find(([url]) =>
      String(url).endsWith("/api/v1/auth/logout")
    );
    expect(logoutCall).toBeDefined();
    expect(logoutCall?.[1]?.body).toBe(JSON.stringify({ globalSignOut: false }));
    expect(new Headers(logoutCall?.[1]?.headers).get("Authorization")).toBe("Bearer acc-1");
    expect(window.localStorage.length).toBe(0);
  });

  it("renders 3-bucket wallet, enforces FREE entitlements on CreateRoomCard, and links to /dashboard/billing", async () => {
    saveAuthSession(
      {
        tokens: {
          accessToken: "acc-free",
          idToken: "id-free",
          expiresIn: 3600,
          tokenType: "Bearer",
        },
        user: {
          id: "user-free",
          email: "free@example.com",
          role: "HOST",
          status: "ACTIVE",
          fullName: "Free Host",
          defaultSourceLang: "vi-VN",
          defaultTargetLangs: ["en-US", "ja-JP"],
          timezone: "Asia/Ho_Chi_Minh",
        },
      },
      true
    );

    stubDashboardFetches({
      me: () => Promise.resolve(buildAccountMeResponse({ free: true })),
      packs: () => Promise.resolve(buildCreditPacksResponse("FREE")),
    });

    render(
      <DashboardLayout>
        <DashboardPage />
      </DashboardLayout>
    );

    expect(await screen.findByTestId("wallet-plan-badge")).toHaveTextContent("Gói Free");
    expect(screen.getByTestId("bucket-promo")).toHaveTextContent("200 Cr");
    expect(await screen.findByText(/đã chọn 1\/1 ngôn ngữ đích/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /broadcast/i })).toBeDisabled();
    expect(screen.getByRole("switch", { name: "Auto Top-up" })).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: /nâng gói & billing/i }));
    expect(pushMock).toHaveBeenCalledWith("/dashboard/billing");
  });

  it("fails closed to 0 Cr and FREE entitlements with Retry when GET /api/v1/users/me fails", async () => {
    saveAuthSession(
      {
        tokens: {
          accessToken: "acc-err",
          idToken: "id-err",
          expiresIn: 3600,
          tokenType: "Bearer",
        },
        user: {
          id: "user-1",
          email: "host@example.com",
          role: "HOST",
          status: "ACTIVE",
          fullName: "Offline Host",
          defaultSourceLang: "vi-VN",
          defaultTargetLangs: ["en-US", "ja-JP"],
          timezone: "Asia/Ho_Chi_Minh",
        },
      },
      true
    );

    let meAttempts = 0;
    stubDashboardFetches({
      me: () => {
        meAttempts += 1;
        if (meAttempts === 1) {
          return Promise.reject(new Error("Network down"));
        }
        return Promise.resolve(buildAccountMeResponse());
      },
    });

    render(
      <DashboardLayout>
        <DashboardPage />
      </DashboardLayout>
    );

    expect(
      await screen.findByText(/không thể đồng bộ thông tin ví credit/i)
    ).toBeInTheDocument();
    expect(screen.getByTestId("wallet-balance")).toHaveTextContent("0 Cr");
    expect(screen.getByRole("button", { name: /broadcast/i })).toBeDisabled();
    expect(screen.getByRole("switch", { name: "Auto Top-up" })).toBeDisabled();

    // Retry recovers real account balance and entitlements
    fireEvent.click(screen.getByRole("button", { name: /thử lại/i }));
    expect(await screen.findByTestId("wallet-balance")).toHaveTextContent("200 Cr");
    expect(screen.getByRole("button", { name: /broadcast/i })).toBeEnabled();
    expect(screen.getByRole("switch", { name: "Auto Top-up" })).toBeEnabled();
  });

  describe("logout (TASK-AUTH-08)", () => {
    const seedSession = () =>
      saveAuthSession(
        {
          tokens: {
            accessToken: "acc-logout",
            idToken: "id-logout",
            expiresIn: 3600,
            tokenType: "Bearer",
          },
          user: {
            id: "user-1",
            email: "host@example.com",
            role: "HOST",
            status: "ACTIVE",
            fullName: "Nguyen Van A",
            defaultSourceLang: "vi-VN",
            defaultTargetLangs: ["en-US"],
            timezone: "Asia/Ho_Chi_Minh",
          },
        },
        true
      );

    const openAccountMenu = async () => {
      const trigger = await screen.findByRole("button", { name: /mở menu tài khoản/i });
      fireEvent.click(trigger);
    };

    const stubLogoutFetch = (
      logoutHandler: (init?: RequestInit) => Promise<Response>
    ) => stubDashboardFetches({ logout: logoutHandler });

    it("closes the account menu on Escape key", async () => {
      seedSession();
      stubLogoutFetch(() => Promise.resolve(new Response(null, { status: 204 })));
      render(
        <DashboardLayout>
          <DashboardPage />
        </DashboardLayout>
      );
      await openAccountMenu();
      expect(screen.getByRole("menu", { name: /menu tài khoản/i })).toBeInTheDocument();

      fireEvent.keyDown(document, { key: "Escape" });
      expect(screen.queryByRole("menu", { name: /menu tài khoản/i })).toBeNull();
    });

    it("keeps the session and shows an error when the backend cannot revoke the token", async () => {
      seedSession();
      stubLogoutFetch(() =>
        Promise.resolve(
          new Response(JSON.stringify({ error: { code: "BAD_GATEWAY", message: "down" } }), {
            status: 502,
            headers: { "Content-Type": "application/json" },
          })
        )
      );

      render(
        <DashboardLayout>
          <DashboardPage />
        </DashboardLayout>
      );
      await openAccountMenu();

      fireEvent.click(screen.getByRole("menuitem", { name: /^đăng xuất$/i }));

      expect(await screen.findByRole("alert")).toHaveTextContent(/không thể đăng xuất/i);
      expect(pushMock).not.toHaveBeenCalledWith("/login");
      expect(getAuthSession()?.tokens.accessToken).toBe("acc-logout");
    });

    it("sends global=true when signing out of every device", async () => {
      seedSession();
      const confirmMock = vi.spyOn(window, "confirm").mockReturnValue(true);
      const fetchMock = stubLogoutFetch(() =>
        Promise.resolve(new Response(null, { status: 204 }))
      );

      render(
        <DashboardLayout>
          <DashboardPage />
        </DashboardLayout>
      );
      await openAccountMenu();

      fireEvent.click(screen.getByRole("menuitem", { name: /đăng xuất mọi thiết bị/i }));

      await waitFor(() => {
        expect(pushMock).toHaveBeenCalledWith("/login");
      });
      expect(confirmMock).toHaveBeenCalledTimes(1);
      const logoutCalls = fetchMock.mock.calls.filter(([url]) =>
        String(url).endsWith("/api/v1/auth/logout")
      );
      expect(logoutCalls).toHaveLength(1);
      expect(logoutCalls[0][1]?.body).toBe(JSON.stringify({ globalSignOut: true }));
      expect(getAuthSession()).toBeNull();
    });

    it("does nothing when the user cancels the sign-out-everywhere confirmation", async () => {
      seedSession();
      vi.spyOn(window, "confirm").mockReturnValue(false);
      const fetchMock = stubLogoutFetch(() =>
        Promise.resolve(new Response(null, { status: 204 }))
      );

      render(
        <DashboardLayout>
          <DashboardPage />
        </DashboardLayout>
      );
      await openAccountMenu();

      fireEvent.click(screen.getByRole("menuitem", { name: /đăng xuất mọi thiết bị/i }));

      const logoutCalls = fetchMock.mock.calls.filter(([url]) =>
        String(url).endsWith("/api/v1/auth/logout")
      );
      expect(logoutCalls).toHaveLength(0);
      expect(pushMock).not.toHaveBeenCalledWith("/login");
      expect(getAuthSession()?.tokens.accessToken).toBe("acc-logout");
    });

    it("disables both buttons and sends a single request while signing out", async () => {
      seedSession();
      let resolveLogout!: (response: Response) => void;
      const fetchMock = stubLogoutFetch(
        () =>
          new Promise<Response>((resolve) => {
            resolveLogout = resolve;
          })
      );

      render(
        <DashboardLayout>
          <DashboardPage />
        </DashboardLayout>
      );
      await openAccountMenu();
      const logoutButton = screen.getByRole("menuitem", { name: /^đăng xuất$/i });

      fireEvent.click(logoutButton);
      fireEvent.click(logoutButton);

      await waitFor(() => {
        expect(logoutButton).toBeDisabled();
      });
      expect(screen.getByRole("menuitem", { name: /đăng xuất mọi thiết bị/i })).toBeDisabled();
      const logoutCalls = fetchMock.mock.calls.filter(([url]) =>
        String(url).endsWith("/api/v1/auth/logout")
      );
      expect(logoutCalls).toHaveLength(1);

      resolveLogout(new Response(null, { status: 204 }));
      await waitFor(() => {
        expect(pushMock).toHaveBeenCalledWith("/login");
      });
    });

    it("re-enables the buttons after a failed sign-out so the user can retry", async () => {
      seedSession();
      let logoutAttempt = 0;
      stubLogoutFetch(() => {
        logoutAttempt += 1;
        if (logoutAttempt === 1) {
          return Promise.resolve(
            new Response(JSON.stringify({ error: { code: "BAD_GATEWAY", message: "down" } }), {
              status: 502,
              headers: { "Content-Type": "application/json" },
            })
          );
        }
        return Promise.resolve(new Response(null, { status: 204 }));
      });

      render(
        <DashboardLayout>
          <DashboardPage />
        </DashboardLayout>
      );
      await openAccountMenu();
      const logoutButton = screen.getByRole("menuitem", { name: /^đăng xuất$/i });

      fireEvent.click(logoutButton);
      await screen.findByRole("alert");
      expect(logoutButton).toBeEnabled();

      fireEvent.click(logoutButton);
      await waitFor(() => {
        expect(pushMock).toHaveBeenCalledWith("/login");
      });
      expect(screen.queryByRole("alert")).toBeNull();
    });
  });

  it("shows checkout error notice and keeps balance unchanged when VietQR top-up API fails", async () => {
    saveAuthSession(
      {
        tokens: {
          accessToken: "acc-topup-err",
          idToken: "id-topup-err",
          expiresIn: 3600,
          tokenType: "Bearer",
        },
        user: {
          id: "user-1",
          email: "host@example.com",
          role: "HOST",
          status: "ACTIVE",
          fullName: "Nguyen Van A",
          defaultSourceLang: "vi-VN",
          defaultTargetLangs: ["en-US"],
          timezone: "Asia/Ho_Chi_Minh",
        },
      },
      true
    );

    stubDashboardFetches({
      topup: () =>
        Promise.resolve(
          new Response(
            JSON.stringify({
              error: {
                code: "SERVICE_UNAVAILABLE",
                message: "VietQR payment provider is not configured",
              },
            }),
            { status: 503, headers: { "Content-Type": "application/json" } }
          )
        ),
    });

    render(
      <DashboardLayout>
        <DashboardPage />
      </DashboardLayout>
    );

    expect(await screen.findByTestId("wallet-balance")).toHaveTextContent("200 Cr");
    fireEvent.click(screen.getByRole("button", { name: /nạp tiền nhanh/i }));
    fireEvent.click(screen.getByRole("button", { name: /chuyển khoản vietqr/i }));
    fireEvent.click(screen.getByRole("button", { name: /xác nhận nạp/i }));

    expect(await screen.findByRole("status")).toHaveTextContent(
      /Hệ thống tạm thời bận/i
    );
    expect(screen.getByTestId("wallet-balance")).toHaveTextContent("200 Cr");
  });
});
