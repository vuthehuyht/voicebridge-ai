import type { ReactNode } from "react";
import { STATIC_EXPORT_PARAM_PLACEHOLDER } from "@/lib/route-segment";

export function generateStaticParams(): { id: string }[] {
  return [{ id: STATIC_EXPORT_PARAM_PLACEHOLDER }];
}

export default function AdminHostDetailLayout({ children }: { children: ReactNode }) {
  return children;
}
