"use client";

import Link from "next/link";
import { ArrowRight, Lock } from "lucide-react";

/**
 * Framer.com Signature 9-Cell 1px Hairline Bento Grid
 * ("Not just vibes, a full dropshipping platform")
 * Strictly flush black cells with 1px rgba(255,255,255,0.08) borders,
 * crisp real mini-UI inside each cell, and bottom-left "Title ->" links.
 */
export function HairlineBentoGrid() {
  return (
    <section id="platform" className="mx-auto max-w-[1200px] border-t border-[var(--border-hairline)] px-5 py-24">
      <div className="max-w-[340px]">
        <h2 className="font-display text-[36px] font-medium leading-[1.08] tracking-[-0.04em] text-white sm:text-[44px]">
          Not just vibes, a full platform
        </h2>
      </div>

      {/* Flush 1px Hairline Grid matching Framer's exact grid geometry */}
      <div className="mt-10 overflow-hidden rounded-2xl border border-[var(--border-hairline)] bg-black">
        {/* Top 3-Column Bento Matrix */}
        <div className="grid grid-cols-1 divide-y divide-[var(--border-hairline)] md:grid-cols-3 md:divide-x md:divide-y-0">
          {/* Tall Left Cell: Storefront & AIDA SEO */}
          <div className="flex flex-col justify-between p-6 md:row-span-2">
            <div className="space-y-3">
              <div className="text-[13px] font-medium text-white">Store Builder Settings</div>
              <div className="rounded-lg border border-white/[0.08] bg-[#0a0a0c] p-3">
                <div className="text-[11px] text-white/45">Hosted Store URL</div>
                <div className="mt-1 font-mono-code text-[12px] text-white/85">/store/portable-espresso</div>
              </div>
              <div className="rounded-lg border border-white/[0.08] bg-[#0a0a0c] p-3">
                <div className="text-[11px] text-white/45">AIDA Conversion Copy</div>
                <div className="mt-1 text-[12px] leading-relaxed text-white/70">
                  Headline, 5 benefit bullets, FAQ accordion, trust badges, and live public checkout webhook.
                </div>
              </div>
              <div className="grid grid-cols-2 gap-2 pt-1 font-mono-code text-[11px]">
                <div className="rounded-md border border-white/[0.08] bg-[#0a0a0c] px-2.5 py-2 text-white/75">
                  WP HTML Export
                </div>
                <div className="rounded-md border border-white/[0.08] bg-[#0a0a0c] px-2.5 py-2 text-white/75">
                  Shopify CSV
                </div>
              </div>
            </div>
            <Link href="/app" className="mt-8 inline-flex items-center gap-1.5 text-[15px] text-white hover:text-[#66c2ff]">
              Store Builder <ArrowRight size={14} />
            </Link>
          </div>

          {/* Middle Column: 2 Stacked Cells (HITL Gates + Multi-Market) */}
          <div className="flex flex-col divide-y divide-[var(--border-hairline)]">
            <div className="flex flex-1 flex-col justify-between p-6">
              <div className="space-y-2 text-[12px]">
                <div className="flex items-center justify-between rounded-md border border-white/[0.08] bg-[#0a0a0c] px-3 py-1.5">
                  <span className="text-white/80">Gate 1 · Product</span>
                  <span className="font-mono-code text-[10px] text-emerald-400">APPROVED</span>
                </div>
                <div className="flex items-center justify-between rounded-md border border-white/[0.08] bg-[#0a0a0c] px-3 py-1.5">
                  <span className="text-white/80">Gate 2 · 1688 dHash</span>
                  <span className="font-mono-code text-[10px] text-emerald-400">98.4%</span>
                </div>
                <div className="flex items-center justify-between rounded-md border border-[#0099ff]/40 bg-[#0099ff]/10 px-3 py-1.5">
                  <span className="text-white">Gate 4 · 9:16 UGC</span>
                  <span className="font-mono-code text-[10px] text-[#7cc8ff]">REVIEW</span>
                </div>
              </div>
              <Link href="/app" className="mt-6 inline-flex items-center gap-1.5 text-[15px] text-white hover:text-[#66c2ff]">
                5 HITL Gates <ArrowRight size={14} />
              </Link>
            </div>

            <div className="flex flex-1 flex-col justify-between p-6">
              <div className="space-y-2 text-[12px] tabular-nums">
                <div className="flex items-center justify-between text-[11px] text-white/45">
                  <span>Target Markets</span>
                  <span>FX Sync</span>
                </div>
                {[
                  ["US", "United States", "USD"],
                  ["DE", "Germany", "EUR"],
                  ["UK", "United Kingdom", "GBP"],
                ].map(([code, name, fx]) => (
                  <div
                    key={code}
                    className="flex items-center justify-between rounded-md border border-white/[0.08] bg-[#0a0a0c] px-3 py-1.5"
                  >
                    <span className="text-white/85">
                      <span className="mr-2 font-mono-code text-[10px] text-white/45">{code}</span>
                      {name}
                    </span>
                    <span className="font-mono-code text-[11px] text-white/50">{fx}</span>
                  </div>
                ))}
              </div>
              <Link href="/app" className="mt-6 inline-flex items-center gap-1.5 text-[15px] text-white hover:text-[#66c2ff]">
                Global Markets <ArrowRight size={14} />
              </Link>
            </div>
          </div>

          {/* Right Column: 2 Stacked Cells (3PL Failover + Fernet Security) */}
          <div className="flex flex-col divide-y divide-[var(--border-hairline)]">
            <div className="flex flex-1 flex-col justify-between p-6">
              <div className="py-2">
                <div className="font-display text-[44px] font-medium leading-none tracking-[-0.04em] text-white tabular-nums">
                  99.9%
                </div>
                <div className="mt-1 text-[16px] text-white/45">3PL stock uptime</div>
                <div className="mt-3 text-[12px] text-white/55">
                  Hourly price-spike (&gt;10%) &amp; stockout auto-failover to backup 1688/CJ suppliers.
                </div>
              </div>
              <Link href="/app" className="mt-6 inline-flex items-center gap-1.5 text-[15px] text-white hover:text-[#66c2ff]">
                3PL Auto-Failover <ArrowRight size={14} />
              </Link>
            </div>

            <div className="flex flex-1 flex-col justify-between p-6">
              <div className="my-auto flex items-center gap-2 rounded-lg border border-white/[0.08] bg-[#0a0a0c] px-3 py-2.5">
                <span className="flex h-6 w-6 items-center justify-center rounded bg-[#0099ff]/20 text-[#0099ff]">
                  <Lock size={13} />
                </span>
                <span className="truncate font-mono-code text-[12px] text-white/75">
                  fernet-kms://workspace-keys
                </span>
              </div>
              <Link href="/app" className="mt-6 inline-flex items-center gap-1.5 text-[15px] text-white hover:text-[#66c2ff]">
                Tenant Security <ArrowRight size={14} />
              </Link>
            </div>
          </div>
        </div>

        {/* Bottom 2 Wide Data Cards (Exact Framer Analytics + A/B Testing Row) */}
        <div className="grid grid-cols-1 divide-y divide-[var(--border-hairline)] border-t border-[var(--border-hairline)] lg:grid-cols-12 lg:divide-x lg:divide-y-0">
          {/* Wide Left: Live Trend Radar & Margin Analytics */}
          <div className="flex flex-col justify-between p-6 lg:col-span-7">
            <div>
              <div className="grid grid-cols-2 gap-4 sm:grid-cols-4 tabular-nums">
                <div>
                  <div className="flex items-center gap-1.5 text-[11px] text-white/50">
                    Shopify Stores <span className="h-1.5 w-1.5 rounded-full bg-[#0099ff]" />
                  </div>
                  <div className="mt-1 text-[20px] font-medium text-white">172</div>
                </div>
                <div>
                  <div className="text-[11px] text-white/50">Min. Multiplier</div>
                  <div className="mt-1 text-[20px] font-medium text-white">3.8x</div>
                </div>
                <div>
                  <div className="text-[11px] text-white/50">Avg. Net Margin</div>
                  <div className="mt-1 text-[20px] font-medium text-emerald-400">+$24.10</div>
                </div>
                <div>
                  <div className="text-[11px] text-white/50">Launch Speed</div>
                  <div className="mt-1 text-[20px] font-medium text-white">18m</div>
                </div>
              </div>

              {/* Clean SVG Telemetry Curve */}
              <div className="mt-6 rounded-xl border border-white/[0.06] bg-[#07080a] p-4">
                <svg viewBox="0 0 600 130" className="h-32 w-full" aria-label="Trend velocity curve">
                  <defs>
                    <linearGradient id="radarFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#0099ff" stopOpacity="0.22" />
                      <stop offset="100%" stopColor="#0099ff" stopOpacity="0" />
                    </linearGradient>
                  </defs>
                  <path
                    d="M0 105 C 60 98, 110 88, 170 76 C 230 64, 280 82, 340 52 C 400 26, 470 40, 530 22 L 600 14 L 600 130 L 0 130 Z"
                    fill="url(#radarFill)"
                  />
                  <path
                    d="M0 105 C 60 98, 110 88, 170 76 C 230 64, 280 82, 340 52 C 400 26, 470 40, 530 22 L 600 14"
                    fill="none"
                    stroke="#0099ff"
                    strokeWidth="2"
                  />
                  <path
                    d="M0 118 C 80 112, 160 108, 240 96 C 320 84, 420 76, 600 58"
                    fill="none"
                    stroke="rgba(255,255,255,0.22)"
                    strokeWidth="1.2"
                    strokeDasharray="4 4"
                  />
                </svg>
              </div>
            </div>
            <Link href="/app" className="mt-6 inline-flex items-center gap-1.5 text-[15px] text-white hover:text-[#66c2ff]">
              Trend Radar &amp; Analytics <ArrowRight size={14} />
            </Link>
          </div>

          {/* Wide Right: A/B UGC Creative & Meta Kill/Scale */}
          <div className="flex flex-col justify-between p-6 lg:col-span-5">
            <div>
              <div className="flex items-center justify-between tabular-nums">
                <div>
                  <div className="text-[11px] text-white/50">Active CBO Test</div>
                  <div className="mt-1 text-[20px] font-medium text-white">3.9x ROAS</div>
                </div>
                <div className="text-right">
                  <div className="text-[11px] text-white/50">Auto Rule</div>
                  <div className="mt-1 font-mono-code text-[12px] text-emerald-400">SCALE +20%</div>
                </div>
              </div>

              <div className="mt-6 overflow-hidden rounded-xl border border-white/[0.07] bg-[#07080a]">
                <table className="w-full text-left text-[12px] tabular-nums">
                  <thead>
                    <tr className="border-b border-white/[0.07] text-[11px] text-white/45">
                      <th className="px-3 py-2.5 font-normal">UGC Variant</th>
                      <th className="px-3 py-2.5 font-normal">CTR</th>
                      <th className="px-3 py-2.5 font-normal">ROAS</th>
                      <th className="px-3 py-2.5 text-right font-normal">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.06]">
                    <tr>
                      <td className="px-3 py-2.5 text-white">Aysel Hook · 4K B-Roll</td>
                      <td className="px-3 py-2.5 text-white/75">3.4%</td>
                      <td className="px-3 py-2.5 text-emerald-400">4.1x</td>
                      <td className="px-3 py-2.5 text-right font-mono-code text-[11px] text-emerald-400">SCALE</td>
                    </tr>
                    <tr>
                      <td className="px-3 py-2.5 text-white">Resad Hook · Clean Clip</td>
                      <td className="px-3 py-2.5 text-white/75">2.6%</td>
                      <td className="px-3 py-2.5 text-white/80">2.9x</td>
                      <td className="px-3 py-2.5 text-right font-mono-code text-[11px] text-[#66c2ff]">HOLD</td>
                    </tr>
                    <tr>
                      <td className="px-3 py-2.5 text-white/60">Ken-Burns Slideshow</td>
                      <td className="px-3 py-2.5 text-white/50">0.9%</td>
                      <td className="px-3 py-2.5 text-red-400">0.8x</td>
                      <td className="px-3 py-2.5 text-right font-mono-code text-[11px] text-red-400">KILL</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
            <Link href="/app" className="mt-6 inline-flex items-center gap-1.5 text-[15px] text-white hover:text-[#66c2ff]">
              A/B Creative Testing <ArrowRight size={14} />
            </Link>
          </div>
        </div>
      </div>
    </section>
  );
}
