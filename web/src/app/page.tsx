"use client";

import { useState } from "react";
import { BRAND_CONFIG } from "@/config/brand-assets";
import { Navbar } from "@/components/framer/Navbar";
import { AuthModal } from "@/components/framer/AuthModal";
import { PromoFilmSection } from "@/components/framer/PromoFilmSection";
import { PrimaryCtaBand } from "@/components/framer/PrimaryCtaBand";
import { PipelineScrollStory } from "@/components/framer/PipelineScrollStory";
import { KeyBenefitsSection } from "@/components/framer/KeyBenefitsSection";
import { PricingGrid } from "@/components/framer/PricingGrid";
import { RepeatedCtaSection } from "@/components/framer/RepeatedCtaSection";
import { MegaFooter } from "@/components/framer/MegaFooter";

export default function HomePage() {
  const [authOpen, setAuthOpen] = useState(false);
  const [authMode, setAuthMode] = useState<"register" | "login">("register");
  const [queuedPrompt, setQueuedPrompt] = useState("");

  const openAuth = (mode: "register" | "login", niche = "") => {
    setAuthMode(mode);
    setQueuedPrompt(niche);
    setAuthOpen(true);
  };

  return (
    <div className="min-h-screen bg-black text-white">
      <Navbar onOpenAuth={(m) => openAuth(m)} />

      <main>
        {/* 1. Hero Headline — Unified Full-Bleed 3D Robotic Scene */}
        <section id="hero" className="w-full bg-black">
          <div className="relative flex min-h-[540px] w-full items-center overflow-hidden bg-black sm:min-h-[600px]">
            <video
              autoPlay
              loop
              muted
              playsInline
              preload="metadata"
              poster={BRAND_CONFIG.heroHeadlinePoster}
              aria-hidden="true"
              className="pointer-events-none absolute inset-0 h-full w-full object-cover object-[64%_50%] sm:object-[62%_50%]"
            >
              <source src={BRAND_CONFIG.heroHeadlineVideoWebm} type="video/webm" />
              <source src={BRAND_CONFIG.heroHeadlineVideoMp4} type="video/mp4" />
            </video>

            {/* Left-to-right readability veil */}
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-0"
              style={{
                background:
                  "linear-gradient(90deg, rgba(3,6,11,0.88) 0%, rgba(3,6,11,0.62) 38%, rgba(3,6,11,0.16) 62%, rgba(3,6,11,0) 82%)",
              }}
            />

            {/* Top & bottom seamless dissolve into #000000 */}
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-0"
              style={{
                background:
                  "linear-gradient(to top, #000000 0%, rgba(0,0,0,0.65) 12%, transparent 32%), linear-gradient(to bottom, rgba(0,0,0,0.55) 0%, transparent 18%)",
              }}
            />

            <div className="relative z-10 mx-auto w-full max-w-[1200px] px-5 py-16 sm:py-24">
              <div className="max-w-[680px]">
                <h1 className="font-display text-[40px] font-medium leading-[1.03] tracking-[-0.04em] text-white drop-shadow-[0_4px_24px_rgba(0,0,0,0.65)] sm:text-[54px]">
                  ForzaDrop is the pro dropshipping OS with a 6-agent launch crew
                </h1>
                <p className="mt-4 max-w-[560px] text-[16px] leading-[1.5] text-white/78 drop-shadow-[0_2px_14px_rgba(0,0,0,0.7)] sm:text-[18px]">
                  Discover converging products, match 1688 &amp; CJ factories, publish AIDA stores, and render 9:16 UGC ads — with 5 human approval gates.
                </p>
              </div>

              <div className="mt-7 flex flex-wrap items-center gap-4">
                <button
                  type="button"
                  onClick={() => openAuth("register")}
                  className="btn-primary shadow-[0_8px_24px_rgba(0,0,0,0.45)]"
                >
                  {BRAND_CONFIG.ctaPrimary}
                </button>
                <div className="flex flex-wrap items-center gap-2.5 text-[12px] text-white/65">
                  <span>Connect with:</span>
                  {[
                    { name: "Shopify", src: "/brand/logos/shopify.png", cls: "h-5 w-5 object-contain" },
                    { name: "TikTok", src: "/brand/logos/tiktok.png", cls: "h-5 w-5 rounded-full object-contain" },
                    { name: "Meta", src: "/brand/logos/meta.png", cls: "h-5 w-5 object-contain" },
                    { name: "Higgsfield", src: "/brand/higgsfield-logo.png", cls: "h-5 w-5 rounded-[5px] object-contain" },
                    { name: "Google Trends", src: "/brand/logos/google-trends.png", cls: "h-5 w-5 object-contain" },
                  ].map((item) => (
                    <span
                      key={item.name}
                      title={item.name}
                      aria-label={item.name}
                      className="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-white/15 bg-[#0a0c12]/70 shadow-[inset_0_1px_0_rgba(255,255,255,0.08)] backdrop-blur-md transition-all duration-150 hover:-translate-y-0.5 hover:border-white/30 hover:bg-white/15"
                    >
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img src={item.src} alt={item.name} className={item.cls} />
                    </span>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* 2. Hero Visual — 35S Product Film */}
        <PromoFilmSection />

        {/* 3. Primary CTA */}
        <PrimaryCtaBand onStart={() => openAuth("register")} />

        {/* 4. Scroll-Triggered Animation — Stacking 3D Depth Deck */}
        <PipelineScrollStory onStart={() => openAuth("register")} />

        {/* 5. Key Benefits (Outcome-Driven Summary) */}
        <KeyBenefitsSection />

        {/* 6. Pricing — "Start free, then scale your stores" */}
        <PricingGrid onSelectPlan={() => openAuth("register")} />

        {/* 7. Repeated CTA */}
        <RepeatedCtaSection onStart={() => openAuth("register")} />
      </main>

      <MegaFooter />

      <AuthModal
        open={authOpen}
        initialMode={authMode}
        initialNiche={queuedPrompt}
        onClose={() => setAuthOpen(false)}
      />
    </div>
  );
}
