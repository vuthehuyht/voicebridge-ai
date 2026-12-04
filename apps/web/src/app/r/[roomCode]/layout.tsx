import type { ReactNode } from "react";
import { STATIC_EXPORT_PARAM_PLACEHOLDER } from "@/lib/route-segment";

// The static export needs every dynamic param at build time; real ids are unknown, so a single
// placeholder page is built and Amplify rewrites each real URL to it (the page reads the id from
// the URL). Lives in the layout because the page itself is a client component.
export function generateStaticParams(): { roomCode: string }[] {
  return [{ roomCode: STATIC_EXPORT_PARAM_PLACEHOLDER }];
}

export default function GuestRoomLayout({ children }: { children: ReactNode }) {
  return children;
}
