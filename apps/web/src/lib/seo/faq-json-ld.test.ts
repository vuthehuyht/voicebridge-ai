import { describe, expect, it } from "vitest";
import { buildFaqJsonLd, serializeJsonLd } from "./faq-json-ld";

describe("buildFaqJsonLd", () => {
  it("maps question/answer pairs to a schema.org FAQPage", () => {
    expect(buildFaqJsonLd([{ question: "Q", answer: "A" }])).toEqual({
      "@context": "https://schema.org",
      "@type": "FAQPage",
      mainEntity: [
        { "@type": "Question", name: "Q", acceptedAnswer: { "@type": "Answer", text: "A" } },
      ],
    });
  });
});

describe("serializeJsonLd", () => {
  it("escapes '<' so content cannot close the surrounding script tag", () => {
    const data = { text: "</script><b>x</b>" };
    const serialized = serializeJsonLd(data);
    expect(serialized).not.toContain("<");
    expect(JSON.parse(serialized)).toEqual(data);
  });
});
