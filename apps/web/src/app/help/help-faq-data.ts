import {
  marketingMessages,
  type MarketingMessageKey,
} from "@/lib/i18n/messages/marketing";
import { translateFromDictionary } from "@/lib/i18n/translate";
import { DEFAULT_LOCALE, type Locale } from "@/lib/i18n/types";

export interface FaqItem {
  id: string;
  question: string;
  answer: string;
}

export interface FaqCategory {
  id: string;
  title: string;
  items: FaqItem[];
}

interface FaqCategorySpec {
  id: string;
  titleKey: MarketingMessageKey;
  itemKeys: Array<{ q: MarketingMessageKey; a: MarketingMessageKey }>;
}

const FAQ_CATEGORY_SPECS: FaqCategorySpec[] = [
  {
    id: "account",
    titleKey: "help.faq.cat.account.title",
    itemKeys: [
      { q: "help.faq.cat.account.q1", a: "help.faq.cat.account.a1" },
      { q: "help.faq.cat.account.q2", a: "help.faq.cat.account.a2" },
      { q: "help.faq.cat.account.q3", a: "help.faq.cat.account.a3" },
    ],
  },
  {
    id: "rooms",
    titleKey: "help.faq.cat.rooms.title",
    itemKeys: [
      { q: "help.faq.cat.rooms.q1", a: "help.faq.cat.rooms.a1" },
      { q: "help.faq.cat.rooms.q2", a: "help.faq.cat.rooms.a2" },
      { q: "help.faq.cat.rooms.q3", a: "help.faq.cat.rooms.a3" },
    ],
  },
  {
    id: "billing",
    titleKey: "help.faq.cat.billing.title",
    itemKeys: [
      { q: "help.faq.cat.billing.q1", a: "help.faq.cat.billing.a1" },
      { q: "help.faq.cat.billing.q2", a: "help.faq.cat.billing.a2" },
      { q: "help.faq.cat.billing.q3", a: "help.faq.cat.billing.a3" },
      { q: "help.faq.cat.billing.q4", a: "help.faq.cat.billing.a4" },
    ],
  },
  {
    id: "roles",
    titleKey: "help.faq.cat.roles.title",
    itemKeys: [
      { q: "help.faq.cat.roles.q1", a: "help.faq.cat.roles.a1" },
      { q: "help.faq.cat.roles.q2", a: "help.faq.cat.roles.a2" },
    ],
  },
  {
    id: "transcripts",
    titleKey: "help.faq.cat.transcripts.title",
    itemKeys: [
      { q: "help.faq.cat.transcripts.q1", a: "help.faq.cat.transcripts.a1" },
      { q: "help.faq.cat.transcripts.q2", a: "help.faq.cat.transcripts.a2" },
      { q: "help.faq.cat.transcripts.q3", a: "help.faq.cat.transcripts.a3" },
    ],
  },
  {
    id: "security",
    titleKey: "help.faq.cat.security.title",
    itemKeys: [
      { q: "help.faq.cat.security.q1", a: "help.faq.cat.security.a1" },
      { q: "help.faq.cat.security.q2", a: "help.faq.cat.security.a2" },
      { q: "help.faq.cat.security.q3", a: "help.faq.cat.security.a3" },
    ],
  },
];

export function getFaqCategories(locale: Locale = DEFAULT_LOCALE): FaqCategory[] {
  return FAQ_CATEGORY_SPECS.map((cat) => ({
    id: cat.id,
    title: translateFromDictionary(marketingMessages, locale, cat.titleKey),
    items: cat.itemKeys.map((item) => ({
      id: item.q,
      question: translateFromDictionary(marketingMessages, locale, item.q),
      answer: translateFromDictionary(marketingMessages, locale, item.a),
    })),
  }));
}

export const FAQ_CATEGORIES: FaqCategory[] = getFaqCategories(DEFAULT_LOCALE);
