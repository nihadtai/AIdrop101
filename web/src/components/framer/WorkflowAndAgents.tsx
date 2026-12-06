"use client";

import { useState } from "react";
import { ArrowRight, Check, Film, Layers, ShieldCheck, Sparkles, TrendingUp } from "lucide-react";

interface WorkflowAndAgentsProps {
  onOpenAuth: (mode: "register" | "login", niche?: string) => void;
}

const WORKFLOW_STEPS = [
  {
    id: "discover",
    title: "Start with the agent",
    desc: "Scan 172 Shopify stores × Amazon Movers & Shakers for unsaturated SKUs with ≥3.0x margin and 5-part deep market research.",
    badge: "AGENT 01 + 1B · DUAL-MARKET RADAR",
    metrics: [
      { k: "Tracked Shopify Stores", v: "172" },
      { k: "Min. Landed Multiplier", v: "3.0x+" },
      { k: "Daily Convergence Digest", v: "09:00" },
    ],
    previewLines: [
      "GET /api/radar/unified?category=all -> 20 converging SKUs",
      "Jaccard similarity > 0.72 across Shopify & Amazon Movers",
      "Anti-repeat discovery pool filtered 41 saturated items",
      "Ready for Gate 1: Product Selection & Deep Research",
    ],
  },
  {
    id: "source",
    title: "Verify margins & 3PL",
    desc: "Match exact factories on 1688 via 64-bit perceptual dHash, cross-check CJ Dropshipping API 2.0, and arm automatic backup failover.",
    badge: "AGENT 02 · 1688 dHASH + 3PL GUARD",
    metrics: [
      { k: "Visual dHash Accuracy", v: "98.4%" },
      { k: "YunExpress 3PL ETA", v: "6–8 days" },
      { k: "Price Spike Guard", v: ">10% Alert" },
    ],
    previewLines: [
      "Parallel query: CJ API 2.0 + 1688 Visual dHash + AliExpress OAuth",
      "FX Sync: USD/CNY live rate applied to landed cost ($9.40)",
      "Breakeven ROAS calculated: 1.42x at $39.99 retail",
      "Hourly Supplier Monitor armed with 1-click backup switch",
    ],
  },
  {
    id: "publish",
    title: "Publish store & 9:16 UGC",
    desc: "Generate AIDA storefronts (hosted, WordPress HTML, Shopify CSV), render 3-scene 1080×1920 UGC ads, and schedule 7-day Postiz SMM.",
    badge: "AGENTS 03–06 · STORE, UGC & ADS",
    metrics: [
      { k: "Video Format", v: "1080×1920" },
      { k: "UGC Scene Structure", v: "3 Scenes" },
      { k: "Export Formats", v: "WP · Shopify" },
    ],
    previewLines: [
      "Storefront published at /store/portable-espresso-pro",
      "UGC Scene 1 (0–4s): Aysel talking avatar + ElevenLabs voice",
      "UGC Scene 2 (4–15s): Fal.ai 4K B-Roll + ASS captions",
      "Meta CBO/ABO blueprint & Postiz 7-day calendar queued",
    ],
  },
];

export function WorkflowAndAgents({ onOpenAuth }: WorkflowAndAgentsProps) {
  const [activeStep, setActiveStep] = useState(0);
  const current = WORKFLOW_STEPS[activeStep];

  return (
    <>
      {/* Section 3: 3-Step Workflow (Framer: "The website builder for shipping standout sites") */}
      <section id="workflow" className="mx-auto max-w-[1200px] px-5 py-24">
        <div className="max-w-[560px]">
          <h2 className="font-display text-[36px] font-medium leading-[1.08] tracking-[-0.04em] text-white sm:text-[44px]">
            The dropshipping engine for shipping winning stores
          </h2>
        </div>

        <div className="mt-10 grid gap-6 lg:grid-cols-12">
          {/* Left 3 Interactive Tabs */}
          <div className="space-y-2 lg:col-span-4">
            {WORKFLOW_STEPS.map((step, i) => {
              const selected = activeStep === i;
              return (
                <button
                  key={step.id}
                  type="button"
                  onClick={() => setActiveStep(i)}
                  className={`w-full rounded-xl border p-4 text-left transition-colors ${
                    selected
                      ? "border-white/20 bg-white/[0.06]"
                      : "border-transparent bg-transparent hover:border-white/[0.08] hover:bg-white/[0.02]"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <h3 className="text-[15px] font-medium tracking-[-0.01em] text-white">
                      {step.title}
                    </h3>
                    <span className={`font-mono-code text-[11px] ${selected ? "text-[#0099ff]" : "text-white/35"}`}>
                      0{i + 1}
                    </span>
                  </div>
                  <p className="mt-1.5 text-[13px] leading-relaxed text-[var(--ink-secondary)]">
                    {step.desc}
                  </p>
                </button>
              );
            })}
          </div>

          {/* Right Live Output Frame */}
          <div className="rounded-2xl border border-[var(--border-hairline)] bg-[#08090c] p-6 lg:col-span-8">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-hairline)] pb-4">
              <span className="font-mono-code text-[11px] text-[#66c2ff]">{current.badge}</span>
              <span className="font-mono-code text-[11px] text-white/45">REAL BACKEND PIPELINE</span>
            </div>

            <div className="mt-5 grid grid-cols-3 gap-3">
              {current.metrics.map((m) => (
                <div
                  key={m.k}
                  className="rounded-xl border border-[var(--border-hairline)] bg-black/60 p-4"
                >
                  <div className="text-[11px] text-white/45">{m.k}</div>
                  <div className="mt-1 font-display text-[22px] font-medium text-white tabular-nums">
                    {m.v}
                  </div>
                </div>
              ))}
            </div>

            <div className="mt-5 rounded-xl border border-[var(--border-hairline)] bg-black p-4 font-mono-code text-[12px]">
              <div className="mb-2 text-[11px] text-white/35">SSE EXECUTION TRACE</div>
              <div className="space-y-2">
                {current.previewLines.map((line) => (
                  <div key={line} className="flex items-start gap-2.5 text-white/80">
                    <Check size={13} className="mt-0.5 shrink-0 text-[#0099ff]" />
                    <span>{line}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Section 4: "Build your store together with agents" (Framer's Agent Showcase) */}
      <section id="agents" className="mx-auto max-w-[1200px] border-t border-[var(--border-hairline)] px-5 py-24">
        <div className="flex flex-col justify-between gap-6 sm:flex-row sm:items-end">
          <h2 className="max-w-[420px] font-display text-[36px] font-medium leading-[1.08] tracking-[-0.04em] text-white sm:text-[44px]">
            Build your store together with agents
          </h2>
          <button
            type="button"
            onClick={() => onOpenAuth("register")}
            className="btn-secondary w-fit"
          >
            Start with agents
            <ArrowRight size={14} />
          </button>
        </div>

        <div className="mt-10 grid gap-5 md:grid-cols-3">
          {/* Card 1 */}
          <div className="flex flex-col justify-between rounded-2xl border border-[var(--border-hairline)] bg-[#090a0d] p-6">
            <div>
              <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-white/10 bg-white/[0.04] text-[#0099ff]">
                <TrendingUp size={17} />
              </div>
              <h3 className="mt-5 text-[18px] font-medium tracking-[-0.02em] text-white">
                Research &amp; source with an agent
              </h3>
              <p className="mt-2 text-[14px] leading-relaxed text-[var(--ink-secondary)]">
                Cross-check 172 Shopify stores with Amazon Movers, verify 1688 factories via 64-bit dHash, and lock in 3PL failover before spending on ads.
              </p>
            </div>
            <div className="mt-6 rounded-xl border border-white/[0.07] bg-black/70 p-3.5 font-mono-code text-[11px] text-white/70">
              <div className="flex justify-between">
                <span>1688 dHash Match</span>
                <span className="text-emerald-400">98.4%</span>
              </div>
              <div className="mt-2 flex justify-between">
                <span>Breakeven ROAS</span>
                <span className="text-[#66c2ff]">1.42x</span>
              </div>
              <div className="mt-2 flex justify-between">
                <span>Backup Suppliers</span>
                <span className="text-white">3 Armed</span>
              </div>
            </div>
          </div>

          {/* Card 2 */}
          <div className="flex flex-col justify-between rounded-2xl border border-[var(--border-hairline)] bg-[#090a0d] p-6">
            <div>
              <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-white/10 bg-white/[0.04] text-[#0099ff]">
                <Film size={17} />
              </div>
              <h3 className="mt-5 text-[18px] font-medium tracking-[-0.02em] text-white">
                Render 9:16 UGC with an agent
              </h3>
              <p className="mt-2 text-[14px] leading-relaxed text-[var(--ink-secondary)]">
                Combine 0–4s talking UGC avatars, 4–15s Fal.ai 4K B-Roll or clean source clips, and 15–20s Offer CTA endcards with ElevenLabs voiceover.
              </p>
            </div>
            <div className="mt-6 rounded-xl border border-white/[0.07] bg-black/70 p-3.5 font-mono-code text-[11px] text-white/70">
              <div className="flex justify-between">
                <span>00:00 – 00:04</span>
                <span className="text-white">UGC Talking Hook</span>
              </div>
              <div className="mt-2 flex justify-between">
                <span>00:04 – 00:15</span>
                <span className="text-[#66c2ff]">Fal.ai 4K B-Roll</span>
              </div>
              <div className="mt-2 flex justify-between">
                <span>00:15 – 00:20</span>
                <span className="text-emerald-400">Offer + CTA Card</span>
              </div>
            </div>
          </div>

          {/* Card 3 */}
          <div className="flex flex-col justify-between rounded-2xl border border-[var(--border-hairline)] bg-[#090a0d] p-6">
            <div>
              <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-white/10 bg-white/[0.04] text-[#0099ff]">
                <ShieldCheck size={17} />
              </div>
              <h3 className="mt-5 text-[18px] font-medium tracking-[-0.02em] text-white">
                Scale ads &amp; SMM with an agent
              </h3>
              <p className="mt-2 text-[14px] leading-relaxed text-[var(--ink-secondary)]">
                Auto-schedule 7 days of TikTok/Reels/Shorts through self-hosted Postiz and deploy Meta Ads CBO/ABO campaigns with CPA/ROAS Kill/Scale rules.
              </p>
            </div>
            <div className="mt-6 rounded-xl border border-white/[0.07] bg-black/70 p-3.5 font-mono-code text-[11px] text-white/70">
              <div className="flex justify-between">
                <span>Postiz Calendar</span>
                <span className="text-white">7 Days Queued</span>
              </div>
              <div className="mt-2 flex justify-between">
                <span>Kill Rule</span>
                <span className="text-red-400">CPA &gt; $18 / 0 ATC</span>
              </div>
              <div className="mt-2 flex justify-between">
                <span>Scale Rule</span>
                <span className="text-emerald-400">ROAS &gt; 2.8x (+20%)</span>
              </div>
            </div>
          </div>
        </div>
      </section>
    </>
  );
}
