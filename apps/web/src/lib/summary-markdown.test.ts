import { describe, expect, it } from "vitest";

import { renderSummaryMarkdown } from "./summary-markdown";

describe("renderSummaryMarkdown", () => {
  it("renders title, overview, key takeaways, and action items", () => {
    const md = renderSummaryMarkdown(
      {
        overview: "Reviewed architecture and billing.",
        keyTakeaways: [
          { timestamp: "02:15", topic: "Credit Wallet", summary: "Promo deducts first." },
        ],
        actionItems: ["Deploy dev"],
      },
      "Weekly Sync"
    );

    expect(md).toContain("# Weekly Sync");
    expect(md).toContain("Reviewed architecture and billing.");
    expect(md).toContain("- **[02:15] Credit Wallet**: Promo deducts first.");
    expect(md).toContain("## Action items");
    expect(md).toContain("- Deploy dev");
  });

  it("omits empty takeaways and action items sections", () => {
    const md = renderSummaryMarkdown(
      {
        overview: "Short meeting.",
        keyTakeaways: [],
        actionItems: [],
      },
      "Standup"
    );

    expect(md).toBe("# Standup\n\nShort meeting.\n");
    expect(md).not.toContain("## Key takeaways");
    expect(md).not.toContain("## Action items");
  });
});
