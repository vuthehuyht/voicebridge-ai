import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import DashboardPage from "./page";
import { ApiError } from "@/lib/api-base";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { DEFAULT_FREE_ENTITLEMENTS } from "@/lib/plan-api";

const pushMock = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock }),
}));

const FAKE_SESSION = {
  tokens: { accessToken: "tok", idToken: "idtok", expiresIn: 3600, tokenType: "Bearer" },
  user: {
    id: "host-1",
    email: "host@example.com",
    role: "HOST",
    status: "ACTIVE",
    fullName: "Pro Host",
    avatarUrl: null,
    defaultSourceLang: "vi-VN",
    defaultTargetLangs: ["en-US"],
    timezone: "Asia/Ho_Chi_Minh",
  },
  expiresAt: Date.now() + 3_600_000,
};

vi.mock("@/components/dashboard/dashboard-session-context", () => ({
  useDashboardSession: () => FAKE_SESSION,
}));

const getMeMock = vi.fn();
vi.mock("@/lib/user-api", () => ({
  getMe: () => getMeMock(),
}));

const listCreditPacksMock = vi.fn();
vi.mock("@/lib/plan-api", async () => {
  const actual =
    await vi.importActual<typeof import("@/lib/plan-api")>("@/lib/plan-api");
  return {
    ...actual,
    listCreditPacks: () => listCreditPacksMock(),
  };
});

const createRoomMock = vi.fn();
const listRoomsMock = vi.fn();
vi.mock("@/lib/room-api", () => ({
  listRooms: () => listRoomsMock(),
  createRoom: (payload: unknown) => createRoomMock(payload),
}));

vi.mock("@/components/dashboard/wallet-card", () => ({
  WalletCard: ({
    balance,
    planCode,
  }: {
    balance: number;
    planCode: string;
  }) => (
    <div data-testid="wallet-card">
      balance:{balance} plan:{planCode}
    </div>
  ),
}));

vi.mock("@/components/dashboard/create-room-card", () => ({
  CreateRoomCard: ({
    planCode,
    onCreateRoom,
  }: {
    planCode: string;
    onCreateRoom: (payload: Record<string, unknown>) => Promise<void>;
  }) => (
    <div data-testid="create-room-card">
      plan:{planCode}
      <button
        type="button"
        onClick={() =>
          void onCreateRoom({
            title: "Town hall",
            mode: "BROADCAST",
            sourceLang: "vi-VN",
            targetLangs: ["en-US"],
            passcode: null,
            allowTranscriptDownload: false,
          })
        }
      >
        create-room
      </button>
    </div>
  ),
}));

vi.mock("@/components/dashboard/recent-rooms-list", () => ({
  RecentRoomsList: ({
    rooms,
    onRoomAction,
  }: {
    rooms: { id: string; status: string }[];
    onRoomAction: (room: { id: string; status: string }) => void;
  }) => (
    <div data-testid="recent-rooms-list">
      count:{rooms.length}
      {rooms.map((room) => (
        <button key={room.id} type="button" onClick={() => onRoomAction(room)}>
          open-{room.id}
        </button>
      ))}
    </div>
  ),
}));

describe("DashboardPage (/dashboard)", () => {
  beforeEach(() => {
    listCreditPacksMock.mockResolvedValue({ topupBonusPct: 0, packs: [] });
    listRoomsMock.mockResolvedValue({ items: [] });
  });

  afterEach(() => {
    vi.clearAllMocks();
    resetLocaleStoreForTests();
  });

  it("greets the authenticated host and wires wallet/create-room/recent-rooms from GET /me", async () => {
    getMeMock.mockResolvedValue({
      wallet: {
        balance: "500.00",
        totalCredits: "500.00",
        promoCredits: "0.00",
        promoExpiresAt: null,
        planCredits: "500.00",
        planCreditsExpiresAt: null,
        topupCredits: "0.00",
        autoTopupEnabled: false,
      },
      subscription: { planCode: "PRO", planName: "Pro" },
      entitlements: DEFAULT_FREE_ENTITLEMENTS,
    });

    render(<DashboardPage />);

    expect(
      screen.getByRole("heading", { name: "Xin chào, Pro Host" })
    ).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByTestId("wallet-card")).toHaveTextContent("balance:500");
    });
    expect(screen.getByTestId("wallet-card")).toHaveTextContent("plan:PRO");
    expect(screen.getByTestId("create-room-card")).toHaveTextContent("plan:PRO");
    expect(screen.getByTestId("recent-rooms-list")).toBeInTheDocument();
  });

  it("shows a retry-able error banner and fails closed to FREE entitlements when GET /me fails", async () => {
    getMeMock.mockRejectedValue(new Error("network down"));

    render(<DashboardPage />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /Không thể đồng bộ thông tin ví Credit/
    );
    await waitFor(() => {
      expect(screen.getByTestId("wallet-card")).toHaveTextContent("plan:FREE");
    });
  });

  it("takes the Host straight into the new room after creating it", async () => {
    getMeMock.mockRejectedValue(new Error("network down"));
    createRoomMock.mockResolvedValue({ roomId: "rm_new/1", roomCode: "111-222" });

    render(<DashboardPage />);
    fireEvent.click(await screen.findByRole("button", { name: "create-room" }));

    await waitFor(() => {
      expect(pushMock).toHaveBeenCalledWith("/dashboard/rooms/rm_new%2F1");
    });
    expect(createRoomMock).toHaveBeenCalledWith(
      expect.objectContaining({ title: "Town hall", sourceLang: "vi-VN" })
    );
  });

  it("opens the history screen for ended rooms and the studio for live ones", async () => {
    // Rooms are applied only when GET /me succeeds (they load in the same Promise.all).
    getMeMock.mockResolvedValue({ entitlements: DEFAULT_FREE_ENTITLEMENTS });
    const baseRoom = {
      title: "Room",
      mode: "BROADCAST",
      sourceLang: "vi-VN",
      targetLangs: ["en-US"],
      totalDurationSec: 0,
      totalCreditsUsed: "0",
    };
    listRoomsMock.mockResolvedValue({
      items: [
        { ...baseRoom, roomId: "rm_ended", roomCode: "111-111", status: "ENDED" },
        { ...baseRoom, roomId: "rm_live", roomCode: "222-222", status: "ACTIVE" },
      ],
    });

    render(<DashboardPage />);
    fireEvent.click(await screen.findByRole("button", { name: "open-rm_ended" }));
    fireEvent.click(screen.getByRole("button", { name: "open-rm_live" }));

    expect(pushMock).toHaveBeenNthCalledWith(1, "/dashboard/rooms/rm_ended/history");
    expect(pushMock).toHaveBeenNthCalledWith(2, "/dashboard/rooms/rm_live");
  });

  it("stays on the dashboard with a notice when room creation is rejected", async () => {
    getMeMock.mockRejectedValue(new Error("network down"));
    createRoomMock.mockRejectedValue(
      new ApiError(402, "INSUFFICIENT_CREDITS_TO_OPEN_ROOM", "low balance")
    );

    render(<DashboardPage />);
    fireEvent.click(await screen.findByRole("button", { name: "create-room" }));

    expect(await screen.findByText(/Số dư ví Credit không đủ/)).toBeInTheDocument();
    expect(pushMock).not.toHaveBeenCalled();
  });

  it("renders English copy when locale is set to en", async () => {
    getMeMock.mockResolvedValue({
      wallet: {
        balance: "500.00",
        totalCredits: "500.00",
        promoCredits: "0.00",
        promoExpiresAt: null,
        planCredits: "500.00",
        planCreditsExpiresAt: null,
        topupCredits: "0.00",
        autoTopupEnabled: false,
      },
      subscription: { planCode: "PRO", planName: "Pro" },
      entitlements: DEFAULT_FREE_ENTITLEMENTS,
    });
    setCurrentLocale("en");

    render(
      <I18nProvider>
        <DashboardPage />
      </I18nProvider>
    );

    expect(
      screen.getByRole("heading", { name: "Hello, Pro Host" })
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "Manage your 3-bucket Credit wallet, launch live translation rooms, and review AI transcript history."
      )
    ).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByTestId("wallet-card")).toHaveTextContent("plan:PRO");
    });
  });
});
