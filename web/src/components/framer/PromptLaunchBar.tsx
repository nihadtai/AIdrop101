"use client";

import Link from "next/link";
import { useState } from "react";
import { ArrowRight, ArrowUp } from "lucide-react";

interface PromptLaunchBarProps {
  onSubmitPrompt: (prompt: string) => void;
}

const QUICK_CHIPS = [
  "Scan electronics radar",
  "Match 1688 supplier",
  "Build AIDA storefront",
  "Render 9:16 UGC ad",
];

export function PromptLaunchBar({ onSubmitPrompt }: PromptLaunchBarProps) {
  const [value, setValue] = useState("");

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    onSubmitPrompt(value.trim() || "Find winning 3.8x margin product");
  };

  return (
    <section id="start" className="mx-auto max-w-[1200px] border-t border-[var(--border-hairline)] px-5 py-28 text-center">
      <h2 className="mx-auto max-w-[700px] font-display text-[38px] font-medium leading-[1.04] tracking-[-0.04em] text-white sm:text-[54px]">
        Your next winning product starts here
      </h2>

      <form
        onSubmit={handleSubmit}
        className="mx-auto mt-9 flex max-w-[640px] items-center gap-2 rounded-xl border border-white/15 bg-[#0a0b0e] p-2 transition-colors focus-within:border-[#0099ff]"
      >
        <input
          type="text"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder="Enter a niche (e.g. portable espresso) or paste a 1688 URL..."
          className="flex-1 bg-transparent px-3 py-2 text-[14px] text-white placeholder:text-white/40 outline-none"
        />
        <button
          type="submit"
          aria-label="Start now for free with prompt"
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-white text-black transition-opacity hover:opacity-85"
        >
          <ArrowUp size={16} />
        </button>
      </form>

      <div className="mx-auto mt-4 flex max-w-[680px] flex-wrap items-center justify-center gap-2">
        {QUICK_CHIPS.map((chip) => (
          <button
            key={chip}
            type="button"
            onClick={() => onSubmitPrompt(chip)}
            className="rounded-full border border-white/10 bg-white/[0.04] px-3.5 py-1.5 text-[12px] text-white/75 transition-colors hover:border-white/25 hover:bg-white/[0.08] hover:text-white"
          >
            {chip}
          </button>
        ))}
      </div>

      <div className="mt-6">
        <Link
          href="/app"
          className="inline-flex items-center gap-1.5 text-[13px] text-white/55 transition-colors hover:text-white"
        >
          Open workspace directly <ArrowRight size={13} />
        </Link>
      </div>
    </section>
  );
}
