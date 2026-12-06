"use client";

import { useState } from "react";
import { Check } from "lucide-react";
import { BRAND_CONFIG } from "@/config/brand-assets";

interface PricingGridProps {
  onSelectPlan: (planTier: string) => void;
  showHeading?: boolean;
}

const PLANS = [
  {
    tier: "free_trial",
    name: "Free",
    subtitle: "Try the 6-agent pipeline",
    monthly: 0,
    annual: 0,
    quotaLabel: "3 AI pipelines / month",
    cta: BRAND_CONFIG.ctaPrimary,
    featured: false,
    features: [
      "3 full 6-agent product launches",
      "3 rendered 9:16 UGC ads",
      "1 hosted AIDA storefront",
      "20 Trend Radar scans (172 stores)",
      "5 Human-in-the-Loop approval gates",
    ],
  },
  {
    tier: "starter",
    name: "Starter",
    subtitle: "Solo dropshippers testing SKUs",
    monthly: 29,
    annual: 22,
    quotaLabel: "15 AI pipelines / month",
    cta: BRAND_CONFIG.ctaPrimary,
    featured: false,
    features: [
      "15 full 6-agent product launches",
      "20 rendered 9:16 UGC ads (Fal.ai 4K)",
      "3 hosted storefronts + WP/Shopify export",
      "1688 visual dHash & CJ API 2.0",
      "Hourly 3PL price & stock alerts",
      "Postiz 7-day SMM scheduling",
    ],
  },
  {
    tier: "growth_pro",
    name: "Growth Pro",
    subtitle: "Scaling multi-store brands",
    monthly: 79,
    annual: 59,
    quotaLabel: "60 AI pipelines / month",
    cta: BRAND_CONFIG.ctaPrimary,
    featured: true,
    features: [
      "60 full 6-agent product launches",
      "100 rendered 9:16 UGC ads + custom avatars",
      "15 storefronts + Winning Catalog",
      "1,000 Trend Radar scans + 09:00 digest",
      "Automatic 3PL backup supplier failover",
      "Meta Ads CBO/ABO Kill/Scale blueprints",
      "Fernet-encrypted BYO API keys",
    ],
  },
  {
    tier: "agency",
    name: "Agency",
    subtitle: "High-volume e-commerce teams",
    monthly: 199,
    annual: 149,
    quotaLabel: "300 AI pipelines / month",
    cta: "Start Agency trial",
    featured: false,
    features: [
      "300 full 6-agent product launches",
      "500 rendered 9:16 UGC ads",
      "100 storefronts & client workspaces",
      "Unlimited daily Trend Radar sync",
      "Priority FFmpeg render concurrency",
      "Dedicated PostgreSQL + webhook SLA",
    ],
  },
];

export function PricingGrid({ onSelectPlan, showHeading = true }: PricingGridProps) {
  const [annual, setAnnual] = useState(true);

  return (
    <section id="pricing" className="mx-auto max-w-[1200px] border-t border-[var(--border-hairline)] px-5 py-24">
      <div className="flex flex-col justify-between gap-6 sm:flex-row sm:items-end">
        {showHeading ? (
          <h2 className="max-w-[440px] font-display text-[36px] font-medium leading-[1.06] tracking-[-0.04em] text-white sm:text-[44px]">
            Start free, then scale your stores
          </h2>
        ) : (
          <div />
        )}

        {/* Framer's Exact Electric-Blue Yearly Billing Toggle */}
        <label className="inline-flex cursor-pointer items-center gap-3 text-[13px] text-white/75 select-none">
          <span>
            Yearly billing <span className="text-[#0099ff]">(-25%)</span>
          </span>
          <button
            type="button"
            role="switch"
            aria-checked={annual}
            onClick={() => setAnnual(!annual)}
            className={`relative h-6 w-11 rounded-full transition-colors ${
              annual ? "bg-[#0099ff]" : "bg-white/20"
            }`}
          >
            <span
              className={`absolute top-0.5 h-5 w-5 rounded-full bg-white transition-transform ${
                annual ? "left-[22px]" : "left-0.5"
              }`}
            />
          </button>
        </label>
      </div>

      {/* Unified 4-Column Bordered Framer Table */}
      <div className="mt-10 grid grid-cols-1 divide-y divide-[var(--border-hairline)] overflow-hidden rounded-2xl border border-[var(--border-hairline)] bg-[#050507] md:grid-cols-2 md:divide-x lg:grid-cols-4 lg:divide-y-0">
        {PLANS.map((plan) => {
          const price = annual ? plan.annual : plan.monthly;
          return (
            <div
              key={plan.tier}
              className={`flex flex-col justify-between p-6 ${
                plan.featured ? "bg-white/[0.025]" : ""
              }`}
            >
              <div>
                <div className="flex items-center justify-between">
                  <h3 className="text-[17px] font-medium text-white">{plan.name}</h3>
                  {plan.featured && (
                    <span className="rounded bg-[#0099ff]/15 px-2 py-0.5 font-mono-code text-[10px] text-[#66c2ff]">
                      POPULAR
                    </span>
                  )}
                </div>
                <p className="mt-1 text-[13px] text-[var(--ink-secondary)]">{plan.subtitle}</p>

                <div className="mt-6 flex items-baseline gap-1.5 border-t border-[var(--border-hairline)] pt-5 tabular-nums">
                  <span className="font-display text-[32px] font-medium tracking-[-0.03em] text-white">
                    ${price}
                  </span>
                  <span className="text-[13px] text-white/50">
                    {price === 0 ? "forever free trial" : "per month"}
                  </span>
                </div>

                {/* Framer-style Quota Pill Box */}
                <div className="mt-4 rounded-lg border border-white/10 bg-black px-3 py-2 text-[12px] text-white/80 tabular-nums">
                  {plan.quotaLabel}
                </div>

                <ul className="mt-6 space-y-2.5 text-[13px] text-white/75">
                  {plan.features.map((feat) => (
                    <li key={feat} className="flex items-start gap-2.5">
                      <Check size={14} className="mt-0.5 shrink-0 text-white/55" />
                      <span>{feat}</span>
                    </li>
                  ))}
                </ul>
              </div>

              <button
                type="button"
                onClick={() => onSelectPlan(plan.tier)}
                className={`mt-8 w-full ${plan.featured ? "btn-primary" : "btn-secondary"}`}
              >
                {plan.cta}
              </button>
            </div>
          );
        })}
      </div>
    </section>
  );
}
