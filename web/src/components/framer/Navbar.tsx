"use client";

import Link from "next/link";
import { useState } from "react";
import { ChevronDown, Menu, X } from "lucide-react";
import { BrandMark } from "./BrandMark";
import { BRAND_CONFIG } from "@/config/brand-assets";

interface NavbarProps {
  onOpenAuth: (mode: "register" | "login") => void;
}

const DROPDOWNS: Record<string, { title: string; desc: string; href: string }[]> = {
  Platform: [
    { title: "35s Product Film", desc: "See the full 6-agent ForzaDrop workflow in action", href: "/#film" },
    { title: "Interactive Scroll Story", desc: "Step-by-step autonomous launch overview", href: "/#scroll-story" },
    { title: "Key Outcomes & Benefits", desc: "Faster launches, higher net margins, zero blind spend", href: "/#benefits" },
    { title: "9:16 AI UGC Video Studio", desc: "3-scene vertical ads with Fal.ai 4K & ElevenLabs", href: "/app" },
  ],
  Workflows: [
    { title: "6-Agent LangGraph Pipeline", desc: "Research → Sourcing → Store → UGC → SMM → Ads", href: "/#film" },
    { title: "7 Human Approval Gates", desc: "Review every SKU, supplier, and video before launch", href: "/#benefits" },
    { title: "Plans & Quotas", desc: "Start free, then scale your stores", href: "/#pricing" },
  ],
  Resources: [
    { title: "Live Workspace (/app)", desc: "Open the real multi-tenant control panel", href: "/app" },
    { title: "Pricing & Quotas", desc: "Free Trial, Starter, Growth Pro & Agency", href: "/pricing" },
    { title: "Terms & Privacy", desc: "SaaS security, KMS encryption & policies", href: "/privacy" },
  ],
};

export function Navbar({ onOpenAuth }: NavbarProps) {
  const [openMenu, setOpenMenu] = useState<string | null>(null);
  const [mobileOpen, setMobileOpen] = useState(false);

  return (
    <header className="sticky top-0 z-40 h-16 border-b border-[var(--border-hairline)] bg-black/80 backdrop-blur-md">
      <div className="mx-auto flex h-full max-w-[1200px] items-center justify-between px-5">
        <div className="flex items-center gap-7">
          <Link href="/" className="flex items-center gap-2 text-[15px] font-medium tracking-[-0.02em] text-white">
            <BrandMark size={34} />
            <span>{BRAND_CONFIG.name}</span>
          </Link>

          <nav className="hidden items-center gap-1 md:flex" aria-label="Main navigation">
            {Object.keys(DROPDOWNS).map((label) => (
              <div
                key={label}
                className="relative"
                onMouseEnter={() => setOpenMenu(label)}
                onMouseLeave={() => setOpenMenu(null)}
              >
                <button
                  type="button"
                  onClick={() => setOpenMenu(openMenu === label ? null : label)}
                  className="flex h-10 items-center gap-1 rounded-md px-3 text-[13px] font-normal text-white/75 transition-colors hover:text-white"
                >
                  {label}
                  <ChevronDown size={13} className="opacity-60" />
                </button>
                {openMenu === label && (
                  <div className="absolute left-0 top-10 w-72 rounded-xl border border-[var(--border-strong)] bg-[#0a0a0a] p-2 shadow-2xl">
                    {DROPDOWNS[label].map((item) => (
                      <Link
                        key={item.title}
                        href={item.href}
                        onClick={() => setOpenMenu(null)}
                        className="block rounded-lg px-3 py-2.5 transition-colors hover:bg-white/[0.06]"
                      >
                        <div className="text-[13px] font-medium text-white">{item.title}</div>
                        <div className="mt-0.5 text-[12px] text-[var(--ink-secondary)]">{item.desc}</div>
                      </Link>
                    ))}
                  </div>
                )}
              </div>
            ))}
            <Link
              href="/app"
              className="flex h-10 items-center rounded-md px-3 text-[13px] text-white/75 transition-colors hover:text-white"
            >
              Workspace
            </Link>
            <Link
              href="/pricing"
              className="flex h-10 items-center rounded-md px-3 text-[13px] text-white/75 transition-colors hover:text-white"
            >
              Pricing
            </Link>
          </nav>
        </div>

        <div className="hidden items-center gap-4 md:flex">
          <button
            type="button"
            onClick={() => onOpenAuth("login")}
            className="text-[13px] text-white/65 transition-colors hover:text-white"
          >
            Log in
          </button>
          <button
            type="button"
            onClick={() => onOpenAuth("register")}
            className="btn-primary !min-h-[32px] !px-3 !py-1.5 !text-[13px]"
          >
            {BRAND_CONFIG.ctaPrimary}
          </button>
        </div>

        <button
          type="button"
          onClick={() => setMobileOpen(!mobileOpen)}
          aria-label="Toggle navigation"
          className="flex h-9 w-9 items-center justify-center rounded-lg border border-[var(--border-hairline)] text-white md:hidden"
        >
          {mobileOpen ? <X size={18} /> : <Menu size={18} />}
        </button>
      </div>

      {mobileOpen && (
        <div className="border-b border-[var(--border-hairline)] bg-black px-5 py-4 md:hidden">
          <div className="flex flex-col gap-3 text-[14px]">
            <Link href="/#agents" onClick={() => setMobileOpen(false)} className="text-white/80">
              6-Agent Pipeline
            </Link>
            <Link href="/#platform" onClick={() => setMobileOpen(false)} className="text-white/80">
              Platform Bento
            </Link>
            <Link href="/pricing" onClick={() => setMobileOpen(false)} className="text-white/80">
              Pricing
            </Link>
            <Link href="/app" onClick={() => setMobileOpen(false)} className="text-white/80">
              Workspace (/app)
            </Link>
            <div className="mt-2 flex gap-2 border-t border-[var(--border-hairline)] pt-3">
              <button
                type="button"
                onClick={() => {
                  setMobileOpen(false);
                  onOpenAuth("login");
                }}
                className="btn-secondary flex-1"
              >
                Log in
              </button>
              <button
                type="button"
                onClick={() => {
                  setMobileOpen(false);
                  onOpenAuth("register");
                }}
                className="btn-primary flex-1"
              >
                {BRAND_CONFIG.ctaPrimary}
              </button>
            </div>
          </div>
        </div>
      )}
    </header>
  );
}
