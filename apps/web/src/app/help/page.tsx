import React from "react";
import type { Metadata } from "next";
import { HelpPageContent } from "./help-page-content";

export const metadata: Metadata = {
  title: "Help Center | VoiceBridge AI",
  description:
    "Frequently asked questions on accounts, translation rooms, Credits & billing, Host/Listener permissions, transcripts, and security on VoiceBridge AI.",
};

export default function HelpPage() {
  return <HelpPageContent />;
}
