import React from "react";

interface SectionHeadingProps {
  eyebrow: string;
  title: string;
  lead?: string;
}

/** Centered eyebrow + H2 + lead block that opens every landing section. */
export function SectionHeading({ eyebrow, title, lead }: SectionHeadingProps) {
  return (
    <div className="mx-auto max-w-3xl text-center">
      <span className="inline-flex rounded-full border border-indigo-100 bg-indigo-50 px-3 py-1.5 text-[13px] font-semibold text-indigo-600">
        {eyebrow}
      </span>
      <h2 className="mt-4 text-3xl font-extrabold tracking-tight text-foreground sm:text-4xl">
        {title}
      </h2>
      {lead ? <p className="mt-3 text-base leading-relaxed text-slate-600 sm:text-lg">{lead}</p> : null}
    </div>
  );
}
