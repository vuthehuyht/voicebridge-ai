"use client";

import React, { useState } from "react";
import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";
import { FAQ_CATEGORIES } from "./help-faq-data";

export function HelpFaq() {
  const [query, setQuery] = useState("");
  const [openKey, setOpenKey] = useState<string | null>(null);

  const normalizedQuery = query.trim().toLowerCase();
  const filteredCategories = FAQ_CATEGORIES.map((category) => ({
    ...category,
    items: category.items.filter(
      (item) =>
        item.question.toLowerCase().includes(normalizedQuery) ||
        item.answer.toLowerCase().includes(normalizedQuery)
    ),
  })).filter((category) => category.items.length > 0);

  return (
    <div className="space-y-6">
      <input
        type="text"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        placeholder="Tìm câu hỏi..."
        className="w-full rounded-xl border border-border bg-background px-4 py-2.5 text-sm text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-indigo-500/30"
      />

      {filteredCategories.length === 0 ? (
        <p className="rounded-xl border border-border bg-muted/40 p-4 text-sm text-muted-foreground">
          Không tìm thấy câu hỏi phù hợp. Hãy thử từ khóa khác hoặc liên hệ hỗ trợ bên dưới.
        </p>
      ) : (
        <div className="space-y-6">
          {filteredCategories.map((category) => (
            <div
              key={category.id}
              className="rounded-2xl border border-border bg-card p-6 shadow-sm"
            >
              <h2 className="text-base font-bold text-foreground">{category.title}</h2>
              <div className="mt-4 divide-y divide-border/70">
                {category.items.map((item) => {
                  const key = `${category.id}:${item.question}`;
                  const isOpen = openKey === key;
                  return (
                    <div key={key} className="py-3.5 first:pt-1 last:pb-0">
                      <button
                        type="button"
                        aria-expanded={isOpen}
                        onClick={() => setOpenKey(isOpen ? null : key)}
                        className="flex w-full items-center justify-between gap-4 text-left text-xs font-semibold text-foreground hover:text-indigo-700 sm:text-sm"
                      >
                        <span>{item.question}</span>
                        <ChevronDown
                          className={cn(
                            "h-4 w-4 shrink-0 text-muted-foreground transition-transform duration-150",
                            isOpen && "rotate-180 text-indigo-600"
                          )}
                        />
                      </button>
                      {isOpen && (
                        <p className="mt-2 text-xs leading-relaxed text-muted-foreground">
                          {item.answer}
                        </p>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
