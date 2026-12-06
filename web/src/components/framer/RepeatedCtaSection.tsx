"use client";

import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { BRAND_CONFIG } from "@/config/brand-assets";

interface RepeatedCtaSectionProps {
  onStart: () => void;
}

export function RepeatedCtaSection({ onStart }: RepeatedCtaSectionProps) {
  return (
    <section
      id="get-started"
      className="mx-auto max-w-[1200px] border-t border-[var(--border-hairline)] px-5 py-24"
    >
      <div className="relative overflow-hidden rounded-[20px] border border-[var(--border-strong)] bg-[radial-gradient(circle_at_50%_0%,rgba(0,153,255,0.22),transparent_62%),#07080b] px-6 py-16 text-center sm:px-12 sm:py-20">
        <p className="font-mono-code text-[11px] uppercase tracking-[0.16em] text-[#66c2ff]">
          START YOUR NEXT STORE TODAY
        </p>
        <h2 className="font-display mx-auto mt-3 max-w-[700px] text-[34px] font-medium leading-[1.06] tracking-[-0.04em] text-white sm:text-[48px]">
          Ready to launch your next winning store?
        </h2>
        <p className="mx-auto mt-4 max-w-[520px] text-[15px] leading-relaxed text-[var(--ink-secondary)]">
          Put six specialized AI agents to work on research, sourcing, storefronts, and 9:16 UGC ads — while you stay in full command.
        </p>

        <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
          <button
            type="button"
            onClick={onStart}
            className="btn-primary !min-h-[44px] !px-6 !text-[15px]"
          >
            {BRAND_CONFIG.ctaPrimary}
            <ArrowRight size={15} />
          </button>
          <Link
            href="/app"
            className="btn-secondary !min-h-[44px] !px-5 !text-[14px]"
          >
            Open Workspace
          </Link>
        </div>
      </div>
    </section>
  );
}
