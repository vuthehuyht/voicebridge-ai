import type { Metadata } from "next";
import type { ReactNode } from "react";
import { STATIC_EXPORT_PARAM_PLACEHOLDER } from "@/lib/route-segment";

// Static export pre-renders one placeholder page ("_"); Amplify rewrites `/s/<token>` to it.
export function generateStaticParams(): { shareToken: string }[] {
  return [{ shareToken: STATIC_EXPORT_PARAM_PLACEHOLDER }];
}

export const metadata: Metadata = {
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};

export default function SharedTranscriptLayout({ children }: { children: ReactNode }) {
  return children;
}
