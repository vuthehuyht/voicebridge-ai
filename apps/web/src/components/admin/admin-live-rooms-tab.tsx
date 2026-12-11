"use client";

import React, { useState } from "react";
import type { AdminLiveRoomItem } from "@/lib/admin-api";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { useDomainTranslator } from "@/lib/i18n/provider";

function formatDuration(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${m}m ${s}s`;
}

interface AdminLiveRoomsTabProps {
  rooms: AdminLiveRoomItem[];
  isLoading: boolean;
  onApplySearch: (q: string) => void;
  onForceEndClick: (room: AdminLiveRoomItem) => void;
}

export function AdminLiveRoomsTab({
  rooms,
  isLoading,
  onApplySearch,
  onForceEndClick,
}: AdminLiveRoomsTabProps) {
  const t = useDomainTranslator(adminMessages);
  const [searchInput, setSearchInput] = useState("");

  return (
    <div className="space-y-4">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onApplySearch(searchInput);
        }}
        className="flex gap-3 rounded-2xl border border-border bg-white p-4 shadow-xs"
      >
        <input
          type="text"
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
          placeholder={t("operations.live.searchPlaceholder")}
          className="flex-1 rounded-xl border border-border px-3 py-1.5 text-xs"
        />
        <button
          type="submit"
          className="rounded-xl bg-slate-900 px-4 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
        >
          {t("operations.live.searchButton")}
        </button>
      </form>

      <section className="rounded-2xl border border-border bg-white p-5 shadow-xs">
        {isLoading ? (
          <div className="h-24 animate-pulse rounded-xl bg-slate-100" />
        ) : rooms.length === 0 ? (
          <p className="py-8 text-center text-xs text-muted-foreground">
            {t("operations.live.empty")}
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border text-muted-foreground">
                <tr>
                  <th className="py-2 pr-4 font-semibold">{t("operations.live.table.room")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("operations.live.table.host")}</th>
                  <th className="py-2 pr-4 font-semibold">
                    {t("operations.live.table.languages")}
                  </th>
                  <th className="py-2 pr-4 font-semibold">
                    {t("operations.live.table.listeners")}
                  </th>
                  <th className="py-2 pr-4 font-semibold">{t("operations.live.table.duration")}</th>
                  <th className="py-2 text-right font-semibold">
                    {t("operations.live.table.actions")}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {rooms.map((room) => (
                  <tr key={room.id}>
                    <td className="py-3 pr-4">
                      <div className="font-mono font-bold text-indigo-700">{room.roomCode}</div>
                      <div className="text-[11px] text-slate-700">{room.title}</div>
                    </td>
                    <td className="py-3 pr-4">{room.hostEmail}</td>
                    <td className="py-3 pr-4">
                      <div>
                        {room.sourceLang} -&gt; {room.targetLangs.join(", ")}
                      </div>
                      {room.ttsLanguages.length > 0 && (
                        <div className="text-[11px] text-emerald-700">
                          TTS: {room.ttsLanguages.join(", ")}
                        </div>
                      )}
                    </td>
                    <td className="py-3 pr-4 font-semibold">{room.listenerCount}</td>
                    <td className="py-3 pr-4">{formatDuration(room.durationSeconds)}</td>
                    <td className="py-3 text-right">
                      <button
                        type="button"
                        onClick={() => onForceEndClick(room)}
                        className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-100"
                      >
                        {t("operations.live.forceEnd")}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
