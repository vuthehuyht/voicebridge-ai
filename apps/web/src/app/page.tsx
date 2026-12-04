import React from "react";
import type { Metadata } from "next";
import { HomePageContent } from "./home-page-content";

export const metadata: Metadata = {
  title: "VoiceBridge AI — Real-Time Multilingual Speech Translation",
  description:
    "Sub-500ms Speech-to-Speech & Speech-to-Text platform for 1-on-1 calls and Broadcast events up to 1,000 listeners with transparent per-second billing.",
};

export default function HomePage() {
  return <HomePageContent />;
}
