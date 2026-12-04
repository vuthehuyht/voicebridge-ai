import React from "react";
import type { Metadata } from "next";
import { TermsPageContent } from "./terms-page-content";

export const metadata: Metadata = {
  title: "Terms of Service | VoiceBridge AI",
  description:
    "Terms of service, Credit plan rules, per-second billing, and acceptable use policy for VoiceBridge AI.",
};

export default function TermsPage() {
  return <TermsPageContent />;
}
