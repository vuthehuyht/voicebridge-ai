import React from "react";
import type { Metadata } from "next";
import { HOME_FAQ_KEYS, homeMessages } from "@/lib/i18n/messages/home";
import { buildFaqJsonLd, serializeJsonLd } from "@/lib/seo/faq-json-ld";
import { HomePageContent } from "./home-page-content";

// Static export renders the default locale, so crawlers and share previews get Vietnamese copy.
const copy = homeMessages.vi;

export const metadata: Metadata = {
  title: copy["meta.title"],
  description: copy["meta.description"],
  // Prod serves both the apex and www., so pin one canonical URL (resolved via metadataBase).
  alternates: { canonical: "/" },
  openGraph: {
    type: "website",
    url: "/",
    siteName: "VoiceBridge AI",
    title: copy["meta.title"],
    description: copy["meta.description"],
  },
  twitter: {
    card: "summary_large_image",
    title: copy["meta.title"],
    description: copy["meta.description"],
  },
};

const faqJsonLd = serializeJsonLd(
  buildFaqJsonLd(HOME_FAQ_KEYS.map(({ q, a }) => ({ question: copy[q], answer: copy[a] })))
);

export default function HomePage() {
  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: faqJsonLd }} />
      <HomePageContent />
    </>
  );
}
