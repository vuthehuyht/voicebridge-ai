import React from "react";

/** Red "LIVE" pill shared by the decorative hero demo and scenario illustrations. */
export function LiveBadge({ label }: { label: string }) {
  return (
    <span className="ml-auto inline-flex items-center gap-1.5 rounded-full bg-red-50 px-2 py-1 text-[11px] font-bold text-red-600">
      <span className="h-1.5 w-1.5 rounded-full bg-red-600 motion-safe:animate-pulse" />
      {label}
    </span>
  );
}
