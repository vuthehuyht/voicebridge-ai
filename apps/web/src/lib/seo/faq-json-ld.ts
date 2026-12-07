export interface FaqEntry {
  question: string;
  answer: string;
}

/** Builds schema.org FAQPage structured data so search engines can show the Q&A inline. */
export function buildFaqJsonLd(items: FaqEntry[]): Record<string, unknown> {
  return {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    mainEntity: items.map((item) => ({
      "@type": "Question",
      name: item.question,
      acceptedAnswer: { "@type": "Answer", text: item.answer },
    })),
  };
}

/**
 * JSON for an inline <script type="application/ld+json">. Escaping "<" keeps any text
 * (e.g. "</script>") from terminating the tag early; JSON parsers read < back as "<".
 */
export function serializeJsonLd(data: unknown): string {
  return JSON.stringify(data).replace(/</g, "\\u003c");
}
