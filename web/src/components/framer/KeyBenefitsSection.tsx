"use client";

import { Clock, DollarSign, ShieldCheck, TrendingUp } from "lucide-react";

const OUTCOMES = [
  {
    metric: "10× Faster",
    title: "Launch in hours, not weeks",
    desc: "Go from a winning niche signal to a live DTC storefront, verified supplier binding, and ready-to-run ads in a single focused session.",
    icon: Clock,
  },
  {
    metric: "Zero Blind Spend",
    title: "Protect every ad dollar",
    desc: "Seven Human-in-the-Loop checkpoints let you approve every product, margin calculation, storefront, and video before a single dollar is spent.",
    icon: ShieldCheck,
  },
  {
    metric: "Higher Net Profit",
    title: "Keep more margin from day one",
    desc: "Direct factory matching and real-time landed cost economics replace guesswork and eliminate hidden middleman markups.",
    icon: TrendingUp,
  },
  {
    metric: "No Agency Retainers",
    title: "Studio-grade ads without hiring a team",
    desc: "Ship converting 9:16 UGC videos and 7-day social schedules automatically without waiting on freelance editors or creators.",
    icon: DollarSign,
  },
];

export function KeyBenefitsSection() {
  return (
    <section
      id="benefits"
      className="mx-auto max-w-[1200px] border-t border-[var(--border-hairline)] px-5 py-24"
    >
      <div className="max-w-[660px]">
        <span className="font-mono-code text-[11px] uppercase tracking-[0.14em] text-[#66c2ff]">
          KEY BENEFITS
        </span>
        <h2 className="font-display mt-3 text-[34px] font-medium leading-[1.08] tracking-[-0.04em] text-white sm:text-[44px]">
          Built for outcomes, not busywork
        </h2>
        <p className="mt-3 text-[15px] leading-relaxed text-[var(--ink-secondary)]">
          Every autonomous agent in ForzaDrop exists to compress launch time, safeguard your capital, and compound your net store profit.
        </p>
      </div>

      <div className="mt-12 grid gap-4 sm:grid-cols-2">
        {OUTCOMES.map((item) => {
          const Icon = item.icon;
          return (
            <div
              key={item.title}
              className="group rounded-2xl border border-[var(--border-hairline)] bg-[#08090c] p-6 transition-colors hover:border-white/20"
            >
              <div className="flex items-center justify-between">
                <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-white/10 bg-white/[0.04] text-[#66c2ff]">
                  <Icon size={18} strokeWidth={1.7} />
                </div>
                <span className="rounded-md border border-[#0099ff]/25 bg-[#0099ff]/10 px-2.5 py-1 font-mono-code text-[11px] text-[#66c2ff]">
                  {item.metric}
                </span>
              </div>
              <h3 className="font-display mt-5 text-[20px] font-medium tracking-[-0.02em] text-white">
                {item.title}
              </h3>
              <p className="mt-2 text-[14px] leading-relaxed text-[var(--ink-secondary)]">
                {item.desc}
              </p>
            </div>
          );
        })}
      </div>
    </section>
  );
}
