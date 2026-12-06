"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowRight, Check, Lock, ShieldCheck, Sparkles } from "lucide-react";

interface PipelineScrollStoryProps {
  onStart?: () => void;
}

interface StageSpec {
  id: string;
  num: string;
  shortLabel: string;
  title: string;
  agentLabel: string;
  description: string;
  gateLabel: string;
  photoBadge: string;
  imageSrc: string;
  imageAlt: string;
}

const STAGES: StageSpec[] = [
  {
    id: "stage-01",
    num: "01",
    shortLabel: "Discover",
    title: "Product Discovery",
    agentLabel: "Agent 1 · Trend Radar",
    description:
      "Spots breakout winning products early across top Shopify stores and Amazon Movers before the market saturates.",
    gateLabel: "Human Approval Gate",
    photoBadge: "Winner Found",
    imageSrc: "/brand/pipeline/stage-01.webp",
    imageAlt: "Dark studio showcase highlighting a winning e-commerce product under a crisp cyan spotlight",
  },
  {
    id: "stage-02",
    num: "02",
    shortLabel: "Source",
    title: "Automated Sourcing",
    agentLabel: "Agent 2 · 1688 & 3PL",
    description:
      "Matches verified factories visually and locks in reliable fulfillment pricing and fast global shipping routes.",
    gateLabel: "Human Approval Gate",
    photoBadge: "Verified Factory",
    imageSrc: "/brand/pipeline/stage-02.webp",
    imageAlt: "Matte-black luxury parcel box scanned with a soft cyan laser line in a modern 3PL warehouse",
  },
  {
    id: "stage-03",
    num: "03",
    shortLabel: "Store",
    title: "Storefront & Shopify",
    agentLabel: "Agent 3 · Store Builder",
    description:
      "Builds a ready-to-convert dark luxury product storefront with hosted preview and 1-click Shopify export.",
    gateLabel: "Human Approval Gate",
    photoBadge: "Live Store",
    imageSrc: "/brand/pipeline/stage-03.webp",
    imageAlt: "Space-black laptop and upright smartphone on a dark desk displaying a minimalist product storefront",
  },
  {
    id: "stage-04",
    num: "04",
    shortLabel: "UGC Ads",
    title: "9:16 AI UGC Studio",
    agentLabel: "Agent 4 · UGC Director",
    description:
      "Produces scroll-stopping vertical creator video ads ready for TikTok, Reels, and Meta in minutes.",
    gateLabel: "Human Approval Gate",
    photoBadge: "9:16 Ready",
    imageSrc: "/brand/pipeline/stage-04.webp",
    imageAlt: "Three fanned frameless smartphones displaying vertical 9:16 UGC creator product video ads",
  },
  {
    id: "stage-05",
    num: "05",
    shortLabel: "Social & Meta",
    title: "Social & Meta Ads",
    agentLabel: "Agents 5 & 6 · Growth",
    description:
      "Schedules daily organic posts across channels while automated Meta rules pause losers and scale winners.",
    gateLabel: "Human Approval Gate",
    photoBadge: "Auto-Scaling",
    imageSrc: "/brand/pipeline/stage-05.webp",
    imageAlt: "Minimalist dark desk with an ultrawide rising growth display and a smartphone playing a product reel",
  },
];

export function PipelineScrollStory({ onStart }: PipelineScrollStoryProps) {
  const [activeIndex, setActiveIndex] = useState(0);
  const slotAnchorRefs = useRef<(HTMLDivElement | null)[]>([]);

  useEffect(() => {
    let rafId = 0;

    const computeActive = () => {
      rafId = 0;
      const anchors = slotAnchorRefs.current;
      let current = 0;
      for (let i = 0; i < anchors.length; i++) {
        const anchor = anchors[i];
        if (!anchor) continue;
        const stickyTop = 148 + i * 26;
        const rect = anchor.getBoundingClientRect();
        // Because the anchor sentinel is non-sticky, its rect.top always reflects true document scroll position
        if (rect.top <= stickyTop + 140) {
          current = i;
        }
      }
      setActiveIndex((prev) => (prev === current ? prev : current));
    };

    const onScroll = () => {
      if (rafId) return;
      rafId = window.requestAnimationFrame(computeActive);
    };

    computeActive();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll, { passive: true });
    return () => {
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
      if (rafId) window.cancelAnimationFrame(rafId);
    };
  }, []);

  const jumpToStage = (index: number) => {
    const anchor = slotAnchorRefs.current[index];
    if (!anchor) return;
    setActiveIndex(index);
    const stickyTop = 148 + index * 26;
    const targetDocY = anchor.getBoundingClientRect().top + window.scrollY - stickyTop;
    window.scrollTo({ top: Math.max(0, targetDocY), behavior: "smooth" });
  };

  const progressPct = ((activeIndex + 1) / STAGES.length) * 100;

  return (
    <section
      id="scroll-story"
      aria-labelledby="scroll-story-heading"
      className="deck-section relative isolate z-10 mx-auto max-w-[1200px] px-5 py-20 sm:py-24"
    >
      {/* Section Header */}
      <div className="mx-auto max-w-[720px] text-center">
        <span className="inline-flex items-center gap-1.5 rounded-full border border-[#22d3ee]/25 bg-[#22d3ee]/[0.07] px-3 py-1 font-mono-code text-[11px] tracking-[0.06em] text-[#67e8f9]">
          <Sparkles size={12} />
          5-STAGE AUTONOMOUS PIPELINE
        </span>
        <h2
          id="scroll-story-heading"
          className="font-display mt-4 text-[30px] font-medium leading-[1.12] tracking-[-0.03em] text-white sm:text-[42px]"
        >
          From winning product to scaling ads in five calm steps.
        </h2>
        <p className="mx-auto mt-3 max-w-[560px] text-[14.5px] leading-relaxed text-white/60 sm:text-[15.5px]">
          Scroll or select any stage below. Every handoff pauses at a{" "}
          <span className="text-emerald-300">Human Approval Gate</span> so you stay in control.
        </p>
      </div>

      {/* Sticky Horizontal 5-Step Progress Bar with HITL Lock Connectors */}
      <div className="sticky top-[70px] z-30 mt-10">
        <div className="relative overflow-hidden rounded-2xl border border-white/12 bg-black/90 px-3 py-2.5 shadow-[0_14px_40px_rgba(0,0,0,0.82)] backdrop-blur-xl sm:px-4 sm:py-3">
          {/* Desktop 5-pill pipeline bar with HITL locks */}
          <div
            role="tablist"
            aria-label="Pipeline stages"
            className="hidden items-center justify-between gap-1 lg:flex"
          >
            {STAGES.map((stage, idx) => {
              const isActive = idx === activeIndex;
              const isDone = idx < activeIndex;
              return (
                <div key={stage.id} className="flex items-center gap-1.5">
                  <button
                    type="button"
                    role="tab"
                    aria-selected={isActive}
                    aria-current={isActive ? "step" : undefined}
                    onClick={() => jumpToStage(idx)}
                    className={`inline-flex cursor-pointer items-center gap-2 rounded-full border px-3.5 py-1.5 text-[12.5px] font-medium transition-all duration-200 ${
                      isActive
                        ? "border-[#22d3ee]/80 bg-[#071824] text-white shadow-[0_0_22px_rgba(34,211,238,0.28)]"
                        : isDone
                          ? "border-emerald-400/30 bg-emerald-500/10 text-emerald-200 hover:border-emerald-400/60 hover:bg-emerald-500/15"
                          : "border-white/10 bg-white/[0.03] text-white/55 hover:border-white/25 hover:text-white/85"
                    }`}
                  >
                    <span
                      className={`inline-flex h-5 w-5 items-center justify-center rounded-full font-mono-code text-[10.5px] font-semibold ${
                        isActive
                          ? "bg-[#22d3ee] text-black"
                          : isDone
                            ? "bg-emerald-400/25 text-emerald-300"
                            : "bg-white/10 text-white/60"
                      }`}
                    >
                      {isDone ? <Check size={11} /> : stage.num}
                    </span>
                    <span>{stage.shortLabel}</span>
                  </button>

                  {idx < STAGES.length - 1 && (
                    <span
                      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 font-mono-code text-[9.5px] transition-colors ${
                        idx < activeIndex
                          ? "border-emerald-400/40 bg-emerald-500/12 text-emerald-300"
                          : "border-white/10 bg-white/[0.03] text-white/40"
                      }`}
                      title="Human Approval Gate between stages"
                    >
                      <Lock size={9} />
                      HITL
                      <Check size={9} />
                    </span>
                  )}
                </div>
              );
            })}
          </div>

          {/* Mobile / Tablet compact progress bar */}
          <div className="flex items-center justify-between gap-2 lg:hidden">
            <div className="flex items-center gap-1.5">
              {STAGES.map((stage, idx) => {
                const isActive = idx === activeIndex;
                const isDone = idx < activeIndex;
                return (
                  <button
                    key={stage.id}
                    type="button"
                    aria-label={`Jump to stage ${stage.num} ${stage.title}`}
                    aria-current={isActive ? "step" : undefined}
                    onClick={() => jumpToStage(idx)}
                    className={`inline-flex h-7 w-7 cursor-pointer items-center justify-center rounded-full border font-mono-code text-[11px] font-semibold transition-all ${
                      isActive
                        ? "border-[#22d3ee] bg-[#22d3ee] text-black shadow-[0_0_16px_rgba(34,211,238,0.4)]"
                        : isDone
                          ? "border-emerald-400/40 bg-emerald-500/15 text-emerald-300"
                          : "border-white/12 bg-white/[0.04] text-white/55"
                    }`}
                  >
                    {stage.num}
                  </button>
                );
              })}
            </div>
            <span className="truncate font-mono-code text-[11px] text-[#67e8f9]">
              {STAGES[activeIndex]?.shortLabel} · HITL ✓
            </span>
          </div>

          {/* Bottom scroll-linked neon progress rail */}
          <div className="mt-2.5 h-[2px] w-full overflow-hidden rounded-full bg-white/10">
            <div
              className="deck-scroll-rail-fill h-full rounded-full bg-gradient-to-r from-[#22d3ee] via-[#0099ff] to-[#a855f7] transition-all duration-300"
              style={{ width: `${progressPct}%` }}
            />
          </div>
        </div>
      </div>

      {/* Stacking 3D Depth Deck Track */}
      <div className="deck-track relative mt-8 pb-6">
        {STAGES.map((stage, idx) => {
          const isActive = idx === activeIndex;
          const depthBehind = Math.max(0, activeIndex - idx);
          const scale = depthBehind === 0 ? 1 : Math.max(0.91, 1 - depthBehind * 0.025);
          const brightness = depthBehind === 0 ? 1 : Math.max(0.55, 1 - depthBehind * 0.13);
          const stickyTopPx = 148 + idx * 26;

          return (
            <div key={stage.id} className="contents">
              {/* Non-sticky anchor sentinel: preserves true document scroll Y for accurate back/forward jumps */}
              <div
                ref={(el) => {
                  slotAnchorRefs.current[idx] = el;
                }}
                id={`${stage.id}-anchor`}
                aria-hidden="true"
                className="pointer-events-none h-0 w-full"
              />

              <div
                id={stage.id}
                data-stage-index={idx}
                className="deck-card-wrap sticky mb-12 last:mb-0 sm:mb-16"
                style={{
                  top: `${stickyTopPx}px`,
                  zIndex: 10 + idx,
                }}
              >
                <div
                  className="deck-card-motion deck-card-shell origin-top transition-all duration-300 ease-out"
                  style={{
                    transform: `scale(${scale})`,
                    filter: `brightness(${brightness})`,
                  }}
                >
                  {/* Gradient Neon Rim Wrapper */}
                  <div
                    className={`rounded-[22px] p-[1.5px] transition-all duration-300 ${
                      isActive
                        ? "bg-gradient-to-br from-[#22d3ee]/80 via-[#0099ff]/50 to-[#a855f7]/75 shadow-[0_24px_80px_rgba(0,0,0,0.9),0_0_40px_rgba(34,211,238,0.16)]"
                        : "bg-gradient-to-b from-white/20 to-white/8 shadow-[0_18px_50px_rgba(0,0,0,0.85)]"
                    }`}
                  >
                    <article
                      className="overflow-hidden rounded-[20.5px] bg-[#06080d]"
                      style={{
                        backgroundColor: "#06080d",
                        backgroundImage:
                          "radial-gradient(circle at 0% 0%, rgba(34,211,238,0.08), transparent 40%), radial-gradient(circle at 100% 100%, rgba(168,85,247,0.09), transparent 44%)",
                      }}
                    >
                      {/* Clickable Top Peek Header Strip (clicking any peeking card header smoothly opens it) */}
                      <button
                        type="button"
                        onClick={() => jumpToStage(idx)}
                        aria-label={`Open stage ${stage.num}: ${stage.title}`}
                        className="flex w-full cursor-pointer items-center justify-between gap-2 border-b border-white/[0.07] bg-white/[0.02] px-5 py-2.5 text-left transition-colors hover:bg-white/[0.05] sm:px-7"
                      >
                        <div className="flex min-w-0 items-center gap-2.5">
                          <span className="inline-flex h-5 shrink-0 items-center justify-center rounded-md border border-[#22d3ee]/35 bg-[#22d3ee]/12 px-1.5 font-mono-code text-[10.5px] font-semibold text-[#67e8f9]">
                            {stage.num}
                          </span>
                          <span className="font-display truncate text-[13.5px] font-medium text-white/90">
                            {stage.title}
                          </span>
                        </div>
                        <span
                          className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-0.5 font-mono-code text-[10.5px] ${
                            idx < activeIndex
                              ? "bg-emerald-500/15 text-emerald-300"
                              : isActive
                                ? "bg-[#22d3ee]/15 text-[#67e8f9]"
                                : "bg-white/[0.05] text-white/45"
                          }`}
                        >
                          {idx < activeIndex ? (
                            <>
                              <Check size={10} /> Completed
                            </>
                          ) : isActive ? (
                            "Active"
                          ) : (
                            `Step ${stage.num}`
                          )}
                        </span>
                      </button>

                      {/* Visual-First 35% Copy / 65% Frameless Photo Layout */}
                      <div className="grid grid-cols-1 lg:grid-cols-[0.72fr_1.28fr]">
                        {/* Left Column (35%): Calm, Minimal Copy + Human Approval Pill */}
                        <div className="flex flex-col justify-between gap-6 p-6 sm:p-8 lg:p-9">
                          <div>
                            <div className="font-mono-code text-[11px] uppercase tracking-[0.09em] text-[#67e8f9]/85">
                              {stage.agentLabel}
                            </div>
                            <h3 className="font-display mt-2.5 text-[26px] font-semibold leading-[1.12] tracking-[-0.03em] text-white sm:text-[32px]">
                              {stage.title}
                            </h3>
                            <p className="mt-3.5 text-[14.5px] leading-relaxed text-white/62 sm:text-[15.5px]">
                              {stage.description}
                            </p>

                            <div className="mt-5">
                              <span className="inline-flex items-center gap-2 rounded-full border border-emerald-400/30 bg-emerald-500/10 px-3.5 py-1.5 text-[12px] font-medium text-emerald-300">
                                <ShieldCheck size={14} className="shrink-0" />
                                <span>{stage.gateLabel}</span>
                                <Check size={12} className="shrink-0" />
                              </span>
                            </div>
                          </div>

                          <div className="pt-2">
                            {idx === STAGES.length - 1 && onStart ? (
                              <button
                                type="button"
                                onClick={onStart}
                                className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-[#0099ff] px-4 py-2.5 text-[13px] font-semibold text-white transition-colors hover:bg-[#1aa3ff]"
                              >
                                Launch Your Pipeline Free
                                <ArrowRight size={14} />
                              </button>
                            ) : (
                              <button
                                type="button"
                                onClick={() => jumpToStage(Math.min(idx + 1, STAGES.length - 1))}
                                className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-white/12 bg-white/[0.04] px-3.5 py-2 font-mono-code text-[11.5px] text-white/80 transition-colors hover:border-[#22d3ee]/50 hover:text-white"
                              >
                                Next · {STAGES[idx + 1]?.shortLabel}
                                <ArrowRight size={12} />
                              </button>
                            )}
                          </div>
                        </div>

                        {/* Right Column (65%): Frameless Dark-Studio Photorealistic Image + 1 Minimalist Glass Badge */}
                        <div className="relative min-h-[250px] overflow-hidden bg-[#04060b] sm:min-h-[340px] lg:min-h-[410px]">
                          {/* eslint-disable-next-line @next/next/no-img-element */}
                          <img
                            src={stage.imageSrc}
                            alt={stage.imageAlt}
                            loading={idx === 0 ? "eager" : "lazy"}
                            className="h-full w-full object-cover object-center"
                          />

                          {/* Seamless left-edge obsidian fade into the copy column */}
                          <div
                            aria-hidden="true"
                            className="pointer-events-none absolute inset-0 hidden lg:block"
                            style={{
                              background:
                                "linear-gradient(90deg, #06080d 0%, rgba(6,8,13,0.5) 11%, rgba(6,8,13,0) 28%)",
                            }}
                          />
                          {/* Subtle top-edge fade on mobile where image stacks below copy */}
                          <div
                            aria-hidden="true"
                            className="pointer-events-none absolute inset-0 lg:hidden"
                            style={{
                              background:
                                "linear-gradient(180deg, #06080d 0%, rgba(6,8,13,0.4) 14%, rgba(6,8,13,0) 32%)",
                            }}
                          />

                          {/* Single minimalist glass corner badge */}
                          <div className="pointer-events-none absolute right-4 top-4 sm:right-5 sm:top-5">
                            <span className="inline-flex items-center gap-1.5 rounded-full border border-white/18 bg-black/55 px-3 py-1 font-mono-code text-[11px] font-medium tracking-[0.03em] text-white/90 shadow-[0_8px_24px_rgba(0,0,0,0.45)] backdrop-blur-md">
                              <span className="h-1.5 w-1.5 rounded-full bg-[#22d3ee]" />
                              {stage.photoBadge}
                            </span>
                          </div>
                        </div>
                      </div>
                    </article>
                  </div>
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
