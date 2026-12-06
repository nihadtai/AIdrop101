"use client";

import Link from "next/link";
import { ArrowRight, ShieldCheck } from "lucide-react";
import { BRAND_CONFIG } from "@/config/brand-assets";

interface PrimaryCtaBandProps {
  onStart: () => void;
}

export function PrimaryCtaBand({ onStart }: PrimaryCtaBandProps) {
  return (
    <section
      id="primary-cta"
      className="border-y border-[var(--border-hairline)] bg-[#050608] py-16"
    >
      <div className="mx-auto flex max-w-[1200px] flex-col items-center px-5 text-center">
        <p className="font-mono-code text-[11px] uppercase tracking-[0.14em] text-[#66c2ff]">
          READY IN MINUTES
        </p>
        <h2 className="font-display mt-3 max-w-[660px] text-[28px] font-medium leading-[1.12] tracking-[-0.03em] text-white sm:text-[38px]">
          Launch your first AI-powered store without giving up control
        </h2>
        <div className="mt-7 flex flex-wrap items-center justify-center gap-3">
          <button
            type="button"
            onClick={onStart}
            className="btn-primary !min-h-[42px] !px-6 !text-[14.5px]"
          >
            {BRAND_CONFIG.ctaPrimary}
            <ArrowRight size={15} />
          </button>
          <Link
            href="/app"
            className="btn-secondary !min-h-[42px] !px-5 !text-[14px]"
          >
            Open Live Workspace
          </Link>
        </div>
        <div className="mt-4 inline-flex items-center gap-2 text-[12px] text-white/45">
          <ShieldCheck size={14} className="text-emerald-400" />
          <span>No credit card required · 7 human-in-the-loop approval gates</span>
        </div>
      </div>
    </section>
  );
}
