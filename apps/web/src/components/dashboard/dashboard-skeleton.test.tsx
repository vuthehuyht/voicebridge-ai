import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import {
  CreateRoomCardSkeleton,
  DashboardSkeleton,
  RecentRoomsListSkeleton,
  WalletCardSkeleton,
} from "./dashboard-skeleton";

describe("dashboard-skeleton placeholders", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });
  it("WalletCardSkeleton renders its placeholder container", () => {
    render(<WalletCardSkeleton />);
    expect(screen.getByTestId("wallet-card-skeleton")).toBeInTheDocument();
  });

  it("CreateRoomCardSkeleton renders its placeholder container", () => {
    render(<CreateRoomCardSkeleton />);
    expect(screen.getByTestId("create-room-card-skeleton")).toBeInTheDocument();
  });

  it("RecentRoomsListSkeleton renders its placeholder container", () => {
    render(<RecentRoomsListSkeleton />);
    expect(screen.getByTestId("recent-rooms-skeleton")).toBeInTheDocument();
  });

  it("DashboardSkeleton renders an accessible loading status without the header by default", () => {
    render(<DashboardSkeleton />);

    const status = screen.getByRole("status");
    expect(status).toHaveTextContent("Đang tải không gian làm việc...");
    expect(screen.getByTestId("wallet-card-skeleton")).toBeInTheDocument();
    expect(screen.getByTestId("create-room-card-skeleton")).toBeInTheDocument();
    expect(screen.getByTestId("recent-rooms-skeleton")).toBeInTheDocument();
  });

  it("DashboardSkeleton renders the header placeholder when includeHeader is true", () => {
    const { container } = render(<DashboardSkeleton includeHeader={true} />);
    expect(container.querySelector(".border-b")).not.toBeNull();
  });

  it("DashboardSkeleton renders English sr-only loading text when locale is en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <DashboardSkeleton />
      </I18nProvider>
    );
    expect(screen.getByRole("status")).toHaveTextContent("Loading workspace...");
  });
});
