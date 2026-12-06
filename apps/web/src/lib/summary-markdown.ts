import type { LanguageSummary } from "@/lib/room-api";

/**
 * Render one language's AI meeting summary into a clean Markdown document for `.md` download.
 */
export function renderSummaryMarkdown(summary: LanguageSummary, title: string): string {
  const sections: string[] = [`# ${title}`, summary.overview];

  if (summary.keyTakeaways.length > 0) {
    const lines = summary.keyTakeaways.map(
      (item) => `- **[${item.timestamp}] ${item.topic}**: ${item.summary}`
    );
    sections.push(`## Key takeaways\n\n${lines.join("\n")}`);
  }

  if (summary.actionItems.length > 0) {
    const lines = summary.actionItems.map((item) => `- ${item}`);
    sections.push(`## Action items\n\n${lines.join("\n")}`);
  }

  return `${sections.join("\n\n")}\n`;
}
