"use client";

import { useState } from "react";
import { Navbar } from "@/components/framer/Navbar";
import { PricingGrid } from "@/components/framer/PricingGrid";
import { MegaFooter } from "@/components/framer/MegaFooter";
import { AuthModal } from "@/components/framer/AuthModal";
import { BRAND_CONFIG } from "@/config/brand-assets";

const COMPARISON_ROWS = [
  ["Full 6-agent product launches / mo", "3", "15", "60", "300"],
  ["9:16 AI UGC video renders / mo", "3", "20", "100", "500"],
  ["Hosted AIDA storefronts", "1", "3", "15", "100"],
  ["Cross-Platform Trend Radar scans", "20 / mo", "200 / mo", "1,000 / mo", "10,000 / mo"],
  ["1688 64-bit dHash & CJ API 2.0", "Included", "Included", "Included", "Included"],
  ["5 Human-in-the-Loop approval gates", "Included", "Included", "Included", "Included"],
  ["3PL price-spike & stockout auto-failover", "Manual", "Alerts", "Auto-Failover", "Auto-Failover"],
  ["Postiz 7-day SMM scheduling", "—", "Included", "Included", "Multi-brand"],
  ["Fernet-encrypted BYO 14 API keys", "Included", "Included", "Included", "Dedicated KMS"],
];

const FAQS = [
  {
    q: "Do I need a credit card to start?",
    a: "No. Clicking Start now for free immediately provisions an isolated workspace with 3 full AI pipelines, 3 rendered 9:16 UGC ads, and live Trend Radar access.",
  },
  {
    q: "Can I use my own 1688, CJ, Shopify, Fal.ai, or Meta API keys?",
    a: "Yes. All 14 integration keys are encrypted per workspace with Fernet symmetric encryption in your Settings panel and never leak across tenants.",
  },
  {
    q: "What happens if a 1688 or CJ supplier raises prices or runs out of stock?",
    a: "Our hourly Supplier Monitor checks price spikes (>10%) and stock levels, sends Telegram alerts, and automatically switches to your armed backup supplier on Growth Pro and Agency.",
  },
  {
    q: "Can I approve every product and video before anything goes live?",
    a: "Yes. By default all 5 Human-in-the-Loop gates are enabled (Product, Supplier, Storefront, Avatar/B-Roll, Final Creatives), or you can toggle Full Autopilot anytime.",
  },
];

export default function PricingPage() {
  const [authOpen, setAuthOpen] = useState(false);
  const [authMode, setAuthMode] = useState<"register" | "login">("register");
  const [monthlyOrders, setMonthlyOrders] = useState(120);
  const [avgProfit, setAvgProfit] = useState(22);

  const estimatedMonthlyProfit = monthlyOrders * avgProfit;

  return (
    <div className="min-h-screen bg-black text-white">
      <Navbar
        onOpenAuth={(m) => {
          setAuthMode(m);
          setAuthOpen(true);
        }}
      />

      {/* Framer /pricing Top Electric-Blue Announcement Bar */}
      <div className="bg-[#0099ff] px-4 py-2 text-center text-[12.5px] font-medium text-white">
        Annual billing saves 25% across Starter, Growth Pro, and Agency — start free with zero credit card.
      </div>

      <main>
        <section className="mx-auto max-w-[1200px] px-5 pt-16">
          <h1 className="max-w-[520px] font-display text-[42px] font-medium leading-[1.04] tracking-[-0.04em] text-white sm:text-[54px]">
            Start free, then scale your stores
          </h1>
          <p className="mt-3 max-w-[560px] text-[15px] text-[var(--ink-secondary)]">
            Transparent multi-tenant quotas for solo dropshippers, scaling brands, and e-commerce agencies.
          </p>
        </section>

        <PricingGrid
          showHeading={false}
          onSelectPlan={() => {
            setAuthMode("register");
            setAuthOpen(true);
          }}
        />

        {/* Interactive Margin & ROI Estimator */}
        <section className="mx-auto max-w-[1200px] border-t border-[var(--border-hairline)] px-5 py-20">
          <div className="grid gap-8 rounded-2xl border border-[var(--border-hairline)] bg-[#07080a] p-6 sm:p-8 lg:grid-cols-12">
            <div className="lg:col-span-7">
              <div className="font-mono-code text-[11px] text-[#66c2ff]">UNIT ECONOMICS ESTIMATOR</div>
              <h2 className="mt-2 font-display text-[28px] font-medium tracking-[-0.03em] text-white">
                Model your landed margin before scaling
              </h2>
              <div className="mt-6 space-y-5">
                <div>
                  <div className="flex justify-between text-[13px]">
                    <span className="text-white/75">Monthly fulfilled orders</span>
                    <span className="font-mono-code text-white tabular-nums">{monthlyOrders} orders</span>
                  </div>
                  <input
                    type="range"
                    min={20}
                    max={1500}
                    step={10}
                    value={monthlyOrders}
                    onChange={(e) => setMonthlyOrders(Number(e.target.value))}
                    className="mt-2 w-full accent-[#0099ff]"
                  />
                </div>
                <div>
                  <div className="flex justify-between text-[13px]">
                    <span className="text-white/75">Net profit per order (after 1688 COGS + 3PL + CPA)</span>
                    <span className="font-mono-code text-white tabular-nums">${avgProfit}</span>
                  </div>
                  <input
                    type="range"
                    min={8}
                    max={60}
                    step={1}
                    value={avgProfit}
                    onChange={(e) => setAvgProfit(Number(e.target.value))}
                    className="mt-2 w-full accent-[#0099ff]"
                  />
                </div>
              </div>
            </div>

            <div className="flex flex-col justify-between rounded-xl border border-white/10 bg-black p-6 lg:col-span-5">
              <div>
                <div className="text-[12px] text-white/50">Projected Monthly Net Margin</div>
                <div className="mt-2 font-display text-[42px] font-medium tracking-[-0.04em] text-emerald-400 tabular-nums">
                  ${estimatedMonthlyProfit.toLocaleString()}
                </div>
                <p className="mt-2 text-[12.5px] text-white/55">
                  Replaces separate spy tools ($49), UGC freelancers ($250/video), and manual 1688 sourcing hours.
                </p>
              </div>
              <button
                type="button"
                onClick={() => {
                  setAuthMode("register");
                  setAuthOpen(true);
                }}
                className="btn-primary mt-6 w-full"
              >
                {BRAND_CONFIG.ctaPrimary}
              </button>
            </div>
          </div>
        </section>

        {/* Full Feature Matrix */}
        <section className="mx-auto max-w-[1200px] border-t border-[var(--border-hairline)] px-5 py-20">
          <h2 className="font-display text-[30px] font-medium tracking-[-0.03em] text-white">
            Compare plans &amp; quotas
          </h2>
          <div className="table-container mt-8 overflow-hidden rounded-2xl border border-[var(--border-hairline)]">
            <table className="responsive-table w-full text-left text-[13px] tabular-nums">
              <thead className="border-b border-[var(--border-hairline)] bg-[#08090c] text-[12px] text-white/60">
                <tr>
                  <th className="px-4 py-3.5 font-medium">Capability</th>
                  <th className="px-4 py-3.5 font-medium">Free</th>
                  <th className="px-4 py-3.5 font-medium">Starter</th>
                  <th className="px-4 py-3.5 font-medium text-[#66c2ff]">Growth Pro</th>
                  <th className="px-4 py-3.5 font-medium">Agency</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-hairline)] bg-black">
                {COMPARISON_ROWS.map(([feat, f, s, g, a]) => (
                  <tr key={feat} className="hover:bg-white/[0.02]">
                    <td data-label="Capability" className="px-4 py-3.5 text-white/90">{feat}</td>
                    <td data-label="Free" className="px-4 py-3.5 text-white/60">{f}</td>
                    <td data-label="Starter" className="px-4 py-3.5 text-white/75">{s}</td>
                    <td data-label="Growth Pro" className="px-4 py-3.5 font-medium text-white">{g}</td>
                    <td data-label="Agency" className="px-4 py-3.5 text-white/75">{a}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        {/* FAQ */}
        <section className="mx-auto max-w-[1200px] border-t border-[var(--border-hairline)] px-5 py-20">
          <h2 className="font-display text-[30px] font-medium tracking-[-0.03em] text-white">
            Frequently asked questions
          </h2>
          <div className="mt-8 grid gap-4 md:grid-cols-2">
            {FAQS.map((item) => (
              <div
                key={item.q}
                className="rounded-xl border border-[var(--border-hairline)] bg-[#08090c] p-5"
              >
                <h3 className="text-[15px] font-medium text-white">{item.q}</h3>
                <p className="mt-2 text-[13px] leading-relaxed text-[var(--ink-secondary)]">{item.a}</p>
              </div>
            ))}
          </div>
        </section>
      </main>

      <MegaFooter />
      <AuthModal open={authOpen} initialMode={authMode} onClose={() => setAuthOpen(false)} />
    </div>
  );
}
