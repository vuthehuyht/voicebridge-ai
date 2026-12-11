"use client";

import React from "react";
import type { AdminHostRoomItem } from "@/lib/admin-api";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { useDomainTranslator } from "@/lib/i18n/provider";

interface HostRoomsTableProps {
  rooms: AdminHostRoomItem[];
  onRetryExport: (roomId: string) => void;
  onRevokeShareLink: (linkId: string) => void;
}

export function HostRoomsTable({
  rooms,
  onRetryExport,
  onRevokeShareLink,
}: HostRoomsTableProps) {
  const t = useDomainTranslator(adminMessages);

  if (rooms.length === 0) {
    return (
      <section className="rounded-2xl border border-border bg-white p-5 shadow-xs">
        <h2 className="text-sm font-bold text-slate-900">{t("hostDetail.roomsTitle")}</h2>
        <p className="mt-2 text-xs text-muted-foreground">{t("hostDetail.noRooms")}</p>
      </section>
    );
  }

  return (
    <section className="rounded-2xl border border-border bg-white p-5 shadow-xs">
      <h2 className="text-sm font-bold text-slate-900">{t("hostDetail.roomsTitle")}</h2>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-border text-muted-foreground">
            <tr>
              <th className="py-2 pr-4 font-semibold">Room</th>
              <th className="py-2 pr-4 font-semibold">Status</th>
              <th className="py-2 pr-4 font-semibold">Export</th>
              <th className="py-2 pr-4 font-semibold">Credits</th>
              <th className="py-2 text-right font-semibold">Share Links</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {rooms.map((room) => (
              <tr key={room.id}>
                <td className="py-2.5 pr-4">
                  <div className="font-semibold text-slate-900">{room.title}</div>
                  <div className="font-mono text-[11px] text-muted-foreground">
                    {room.roomCode ?? room.id}
                  </div>
                </td>
                <td className="py-2.5 pr-4">
                  <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-bold text-slate-700">
                    {room.status}
                  </span>
                </td>
                <td className="py-2.5 pr-4">
                  <div className="flex items-center gap-2">
                    <span className="text-slate-700">{room.exportStatus ?? "NONE"}</span>
                    {room.exportStatus === "FAILED" && (
                      <button
                        type="button"
                        onClick={() => onRetryExport(room.id)}
                        className="rounded-lg border border-amber-300 bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-800 hover:bg-amber-100"
                      >
                        {t("hostDetail.retryExport")}
                      </button>
                    )}
                  </div>
                  {room.exportStatus === "FAILED" && room.exportError && (
                    <div className="mt-0.5 text-[11px] text-rose-600">{room.exportError}</div>
                  )}
                </td>
                <td className="py-2.5 pr-4">{room.totalCreditsUsed.toFixed(2)} Cr</td>
                <td className="py-2.5 text-right">
                  {room.shareLinks.length === 0 ? (
                    <span className="text-muted-foreground">—</span>
                  ) : (
                    <div className="flex flex-col items-end gap-1">
                      {room.shareLinks.map((link) => (
                        <div key={link.id} className="flex items-center gap-2">
                          <span className="font-mono text-[11px] text-slate-600">
                            {link.tokenHint} ({link.accessCount})
                          </span>
                          {link.revokedAt ? (
                            <span className="rounded-full bg-slate-200 px-2 py-0.5 text-[10px] font-semibold text-slate-600">
                              {t("hostDetail.revokedBadge")}
                            </span>
                          ) : (
                            <button
                              type="button"
                              onClick={() => onRevokeShareLink(link.id)}
                              className="rounded-lg border border-rose-200 bg-rose-50 px-2 py-0.5 text-[11px] font-semibold text-rose-700 hover:bg-rose-100"
                            >
                              {t("hostDetail.revokeShareLink")}
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
