import React from "react";
import type { Metadata } from "next";
import { PrivacyPageContent } from "./privacy-page-content";

export const metadata: Metadata = {
  title: "Privacy Policy | VoiceBridge AI",
  description:
    "How VoiceBridge AI collects, processes, encrypts, retains, and protects voice data, transcripts, and payment details.",
};

export default function PrivacyPage() {
  return <PrivacyPageContent />;
}
