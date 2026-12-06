"use client";

import { useState } from "react";
import { CheckCircle2, CornerDownLeft, Layers, Play, Radar, Sparkles, Store } from "lucide-react";
import { ThreeProductScene } from "./ThreeProductScene";

interface HybridAgentCanvasProps {
  onStartWithPrompt: (prompt: string) => void;
}

const AGENT_SCENARIOS = [
  {
    id: "launch",
    label: "Launch Winning SKU",
    prompt: "Scan 172 Shopify stores × Amazon Movers for a 3.8x margin home gadget, match 1688 via dHash, and render 9:16 UGC.",
    planTime: "4s",
    thought: "Found Portable Espresso Maker across 14 Shopify stores + Amazon Movers #18. Landed cost $9.40 via YunExpress 6D; retail $39.99 (4.25x).",
    steps: [
      { name: "Agent 01 · Product Research", status: "done", detail: "3 unsaturated SKUs · ≥3.8x margin" },
      { name: "Agent 02 · 1688 dHash + 3PL", status: "done", detail: "98.4% visual match · 3 backups armed" },
      { name: "Agent 03 · AIDA Store Builder", status: "active", detail: "Generating /store/espresso-pro + WP HTML..." },
      { name: "Agent 04 · 9:16 UGC Studio", status: "queued", detail: "Aysel 0–4s hook + Fal.ai 4K B-Roll" },
    ],
  },
  {
    id: "source",
    label: "Compare 1688 & CJ",
    prompt: "Run 64-bit dHash visual search on 1688, calculate landed YunExpress cost, and arm automatic 3PL backup failover.",
    planTime: "3s",
    thought: "Cross-checked 9 factories. Factory #2 passed supplier score 94/100 with $6.10 unit cost + $3.30 6-day shipping.",
    steps: [
      { name: "1688 Visual dHash Match", status: "done", detail: "Hamming distance 2 · 98.4% similarity" },
      { name: "CJ Dropshipping API 2.0", status: "done", detail: "US/EU warehouse stock verified" },
      { name: "Supplier Monitor Watch", status: "active", detail: "Hourly >10% price-spike alert enabled" },
      { name: "Auto-Failover Backup", status: "queued", detail: "Secondary 1688 SKU ready on stockout" },
    ],
  },
];

export function HybridAgentCanvas({ onStartWithPrompt }: HybridAgentCanvasProps) {
  const [canvasTab, setCanvasTab] = useState<"3d" | "store" | "radar">("3d");
  const [panelTab, setPanelTab] = useState<"agent" | "style">("agent");
  const [scenarioIdx, setScenarioIdx] = useState(0);

  const scenario = AGENT_SCENARIOS[scenarioIdx];

  return (
    <div className="mt-10 overflow-hidden rounded-2xl border border-[var(--border-hairline)] bg-[#07080a] shadow-[0_32px_100px_rgba(0,0,0,0.85)]">
      {/* Top Editor Chrome */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-hairline)] bg-[#0a0b0e] px-4 py-2.5">
        <div className="flex items-center gap-2">
          <span className="h-2.5 w-2.5 rounded-full bg-white/15" />
          <span className="h-2.5 w-2.5 rounded-full bg-white/15" />
          <span className="h-2.5 w-2.5 rounded-full bg-white/15" />
          <span className="ml-2 font-mono-code text-[11px] text-white/45">
            forzadrop.os / workspace / pipeline-live
          </span>
        </div>

        {/* Switchable Left Canvas Mode */}
        <div role="tablist" aria-label="Canvas preview mode" className="flex items-center gap-1 rounded-lg bg-black/60 p-1">
          <button
            type="button"
            role="tab"
            aria-selected={canvasTab === "3d"}
            onClick={() => setCanvasTab("3d")}
            className={`flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[12px] transition-colors ${
              canvasTab === "3d" ? "bg-white/12 text-white" : "text-white/55 hover:text-white"
            }`}
          >
            <Layers size={13} />
            3D Product Stage
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={canvasTab === "store"}
            onClick={() => setCanvasTab("store")}
            className={`flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[12px] transition-colors ${
              canvasTab === "store" ? "bg-white/12 text-white" : "text-white/55 hover:text-white"
            }`}
          >
            <Store size={13} />
            AIDA Storefront
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={canvasTab === "radar"}
            onClick={() => setCanvasTab("radar")}
            className={`flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[12px] transition-colors ${
              canvasTab === "radar" ? "bg-white/12 text-white" : "text-white/55 hover:text-white"
            }`}
          >
            <Radar size={13} />
            Trend Radar
          </button>
        </div>

        <div className="hidden items-center gap-2 font-mono-code text-[11px] text-white/50 sm:flex">
          <span className="h-1.5 w-1.5 rounded-full bg-[#0099ff]" />
          5 HITL GATES ARMED
        </div>
      </div>

      {/* Main Split: 70% Visual Canvas + 30% Framer-Signature Agent Panel */}
      <div className="grid grid-cols-1 lg:grid-cols-12">
        {/* Left Visual Stage */}
        <div className="relative min-h-[440px] border-b border-[var(--border-hairline)] bg-[radial-gradient(circle_at_30%_25%,rgba(0,153,255,0.14),transparent_55%),#050608] lg:col-span-8 lg:border-b-0 lg:border-r">
          {canvasTab === "3d" && (
            <div className="relative h-full w-full">
              <div className="pointer-events-none absolute left-4 top-4 z-10 flex items-center gap-2 rounded-md border border-white/10 bg-black/70 px-2.5 py-1 font-mono-code text-[11px] text-white/70 backdrop-blur-sm">
                <span className="h-1.5 w-1.5 rounded-full bg-[#0099ff]" />
                INTERACTIVE 3D · DRAG OR DROP /brand/hero.glb
              </div>
              <ThreeProductScene />
              {/* Bottom Telemetry Bar */}
              <div className="absolute bottom-4 left-4 right-4 grid grid-cols-2 gap-3 rounded-xl border border-white/10 bg-black/80 px-4 py-3 backdrop-blur-md sm:grid-cols-4">
                <div>
                  <div className="font-mono-code text-[10px] text-white/45">FACTORY MATCH</div>
                  <div className="mt-0.5 text-[13px] font-medium text-white tabular-nums">1688 dHash 98.4%</div>
                </div>
                <div>
                  <div className="font-mono-code text-[10px] text-white/45">LANDED COST</div>
                  <div className="mt-0.5 text-[13px] font-medium text-white tabular-nums">$9.40 · YunExpress 6D</div>
                </div>
                <div>
                  <div className="font-mono-code text-[10px] text-white/45">RETAIL / NET</div>
                  <div className="mt-0.5 text-[13px] font-medium text-emerald-400 tabular-nums">$39.99 (+$24.10)</div>
                </div>
                <div>
                  <div className="font-mono-code text-[10px] text-white/45">3PL FAILOVER</div>
                  <div className="mt-0.5 text-[13px] font-medium text-[#66c2ff] tabular-nums">3 Backups Ready</div>
                </div>
              </div>
            </div>
          )}

          {canvasTab === "store" && (
            <div className="flex h-full flex-col justify-between p-6">
              <div className="flex items-center justify-between text-[12px] text-white/50">
                <span className="font-mono-code">HOSTED PREVIEW · /store/portable-espresso-pro</span>
                <span className="rounded bg-white/10 px-2 py-0.5 text-[11px] text-white">AIDA Conversion Copy</span>
              </div>
              <div className="my-5 grid gap-5 rounded-xl border border-white/10 bg-[#0b0d11] p-5 sm:grid-cols-2">
                <div className="flex flex-col justify-center rounded-lg border border-white/10 bg-black/60 p-5">
                  <span className="font-mono-code text-[11px] text-[#0099ff]">BESTSELLER · 4.9 / 5 (312 REVIEWS)</span>
                  <h3 className="mt-2 font-display text-[22px] font-medium tracking-tight text-white">
                    Barista-grade espresso anywhere in 45 seconds
                  </h3>
                  <p className="mt-2 text-[13px] leading-relaxed text-white/60">
                    USB-C heated 19-bar extraction for travel, camp, and desk. Compatible with ground coffee &amp; capsules.
                  </p>
                  <div className="mt-4 flex items-center gap-3">
                    <span className="text-[20px] font-medium text-white tabular-nums">$39.99</span>
                    <span className="text-[13px] text-white/40 line-through tabular-nums">$64.00</span>
                    <span className="rounded bg-emerald-500/15 px-2 py-0.5 text-[11px] text-emerald-400">3.8x Margin</span>
                  </div>
                </div>
                <div className="flex flex-col justify-between rounded-lg border border-white/10 bg-[#080a0e] p-4">
                  <div className="text-[12px] font-medium text-white/80">Export Targets Ready</div>
                  <div className="mt-3 space-y-2 text-[12px]">
                    <div className="flex items-center justify-between rounded-md bg-white/[0.04] px-3 py-2">
                      <span className="text-white/75">Hosted Storefront</span>
                      <span className="font-mono-code text-[#66c2ff]">/store/:id</span>
                    </div>
                    <div className="flex items-center justify-between rounded-md bg-white/[0.04] px-3 py-2">
                      <span className="text-white/75">Shopify Product CSV</span>
                      <span className="font-mono-code text-emerald-400">READY</span>
                    </div>
                    <div className="flex items-center justify-between rounded-md bg-white/[0.04] px-3 py-2">
                      <span className="text-white/75">WordPress / Woo HTML</span>
                      <span className="font-mono-code text-emerald-400">READY</span>
                    </div>
                  </div>
                  <div className="mt-3 text-[11px] text-white/45">
                    Includes FAQ, trust badges, and public checkout webhook.
                  </div>
                </div>
              </div>
            </div>
          )}

          {canvasTab === "radar" && (
            <div className="flex h-full flex-col justify-between p-6">
              <div className="flex items-center justify-between text-[12px] text-white/50">
                <span className="font-mono-code">DUAL-MARKET CONVERGENCE · 172 SHOPIFY × AMAZON MOVERS</span>
                <span className="font-mono-code text-emerald-400">HOURLY DRIP-SCAN</span>
              </div>
              <div className="table-container my-4">
                <table className="responsive-table w-full text-left text-[13px] tabular-nums">
                  <thead>
                    <tr className="border-b border-white/10 text-[11px] uppercase tracking-wider text-white/45">
                      <th className="py-2.5">Winning SKU</th>
                      <th className="py-2.5">Shopify Stores</th>
                      <th className="py-2.5">Amazon BSR</th>
                      <th className="py-2.5">Jaccard</th>
                      <th className="py-2.5 text-right">Est. Margin</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.06]">
                    {[
                      ["Portable Espresso Pro", "14 stores", "#18 Kitchen", "0.84", "+$24.10"],
                      ["LED Magnetic Neck Lamp", "11 stores", "#27 Home", "0.79", "+$19.80"],
                      ["Self-Cleaning Pet Brush", "19 stores", "#12 Pet", "0.88", "+$17.40"],
                      ["Posture Smart Sensor", "9 stores", "#34 Fitness", "0.74", "+$28.50"],
                    ].map(([name, stores, bsr, jaccard, margin]) => (
                      <tr key={name} className="hover:bg-white/[0.03]">
                        <td data-label="SKU" className="py-3 font-medium text-white">{name}</td>
                        <td data-label="Shopify" className="py-3 text-white/70">{stores}</td>
                        <td data-label="Amazon" className="py-3 text-white/70">{bsr}</td>
                        <td data-label="Jaccard" className="py-3 font-mono-code text-[#66c2ff]">{jaccard}</td>
                        <td data-label="Margin" className="py-3 text-right font-mono-code text-emerald-400">{margin}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="text-[11px] text-white/45">
                Live data loads automatically from <code className="font-mono-code text-white/70">GET /api/radar/unified</code> inside /app.
              </div>
            </div>
          )}
        </div>

        {/* Right Framer-Signature AI Agent Panel */}
        <div className="flex flex-col justify-between bg-[#08090c] p-5 lg:col-span-4">
          <div>
            {/* Agent | Style switch */}
            <div className="flex items-center justify-between">
              <div className="inline-flex rounded-lg border border-white/10 bg-black p-0.5 text-[12px]">
                <button
                  type="button"
                  onClick={() => setPanelTab("agent")}
                  className={`rounded-md px-3 py-1 font-medium transition-colors ${
                    panelTab === "agent" ? "bg-white/14 text-white" : "text-white/50 hover:text-white"
                  }`}
                >
                  Agent
                </button>
                <button
                  type="button"
                  onClick={() => setPanelTab("style")}
                  className={`rounded-md px-3 py-1 font-medium transition-colors ${
                    panelTab === "style" ? "bg-white/14 text-white" : "text-white/50 hover:text-white"
                  }`}
                >
                  Gates
                </button>
              </div>
              <span className="font-mono-code text-[11px] text-white/40">LangGraph v2</span>
            </div>

            {/* Scenario Selector Dropdown */}
            <div className="mt-3 flex gap-2">
              {AGENT_SCENARIOS.map((sc, idx) => (
                <button
                  key={sc.id}
                  type="button"
                  onClick={() => setScenarioIdx(idx)}
                  className={`flex-1 rounded-lg border px-2.5 py-1.5 text-left text-[12px] transition-colors ${
                    scenarioIdx === idx
                      ? "border-white/20 bg-white/[0.08] text-white"
                      : "border-white/[0.07] bg-black/40 text-white/55 hover:text-white"
                  }`}
                >
                  {sc.label}
                </button>
              ))}
            </div>

            {panelTab === "agent" ? (
              <>
                {/* Framer's Iconic Electric-Blue Focused Prompt Box */}
                <div className="mt-3 rounded-xl border border-[#0099ff] bg-[#061224]/80 p-3.5 shadow-[0_0_24px_rgba(0,153,255,0.22)]">
                  <p className="text-[12.5px] leading-relaxed text-white/95">{scenario.prompt}</p>
                  <div className="mt-2.5 flex items-center justify-between">
                    <span className="font-mono-code text-[10px] text-[#7cc8ff]">6 AGENTS · AUTO-OR-HITL</span>
                    <button
                      type="button"
                      onClick={() => onStartWithPrompt(scenario.prompt)}
                      className="flex h-6 w-6 items-center justify-center rounded-md bg-[#0099ff] text-white hover:opacity-90"
                      title="Run this in your workspace"
                    >
                      <CornerDownLeft size={12} />
                    </button>
                  </div>
                </div>

                {/* Thought Trace */}
                <div className="mt-3 flex items-center justify-between rounded-lg border border-white/10 bg-white/[0.03] px-3 py-2 text-[12px]">
                  <span className="flex items-center gap-2 text-white/85">
                    <Sparkles size={13} className="text-[#0099ff]" />
                    Created launch plan
                  </span>
                  <span className="font-mono-code text-[11px] text-white/45">{scenario.planTime}</span>
                </div>

                <div className="mt-3 px-1">
                  <div className="text-[11px] text-white/45">Thought · {scenario.planTime}</div>
                  <p className="mt-1 text-[12px] leading-relaxed text-white/75">{scenario.thought}</p>
                </div>

                {/* Live Agent Steps */}
                <div className="mt-3.5 space-y-2 border-t border-white/[0.07] pt-3">
                  {scenario.steps.map((st) => (
                    <div key={st.name} className="flex items-start justify-between gap-2 text-[12px]">
                      <div className="flex items-center gap-2">
                        {st.status === "done" ? (
                          <CheckCircle2 size={13} className="mt-0.5 shrink-0 text-emerald-400" />
                        ) : st.status === "active" ? (
                          <span className="mt-1 h-2 w-2 shrink-0 rounded-full bg-[#0099ff]" />
                        ) : (
                          <span className="mt-1 h-2 w-2 shrink-0 rounded-full bg-white/20" />
                        )}
                        <div>
                          <div className="font-medium text-white/90">{st.name}</div>
                          <div className="text-[11px] text-white/45">{st.detail}</div>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </>
            ) : (
              <div className="mt-4 space-y-2.5 text-[12px]">
                <div className="text-white/60">
                  5 Human-in-the-Loop checkpoints keep you in control before any dollar is spent:
                </div>
                {[
                  "Gate 1 · Winning Product & Deep Research",
                  "Gate 2 · 1688/CJ Supplier & Backup Failover",
                  "Gate 3 · AIDA Storefront & Pricing Check",
                  "Gate 4 · UGC Avatar & B-Roll Mode",
                  "Gate 5 · Final 9:16 Creative & Ad Approval",
                ].map((gate) => (
                  <div
                    key={gate}
                    className="flex items-center justify-between rounded-lg border border-white/[0.08] bg-white/[0.03] px-3 py-2"
                  >
                    <span className="text-white/85">{gate}</span>
                    <span className="font-mono-code text-[10px] text-[#66c2ff]">ARMED</span>
                  </div>
                ))}
              </div>
            )}
          </div>

          <button
            type="button"
            onClick={() => onStartWithPrompt(scenario.label)}
            className="btn-secondary mt-4 w-full !text-[12.5px]"
          >
            <Play size={12} />
            Run live pipeline in workspace
          </button>
        </div>
      </div>
    </div>
  );
}
