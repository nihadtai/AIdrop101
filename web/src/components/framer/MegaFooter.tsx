"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { BrandMark } from "./BrandMark";
import { BRAND_CONFIG } from "@/config/brand-assets";

const FOOTER_COLUMNS = [
  {
    title: "Product",
    links: [
      { label: "6-Agent Pipeline", href: "/#agents" },
      { label: "Trend Radar", href: "/#platform" },
      { label: "1688 Visual dHash", href: "/#workflow" },
      { label: "AIDA Store Builder", href: "/#platform" },
      { label: "9:16 UGC Studio", href: "/#showcase" },
      { label: "Postiz SMM", href: "/#agents" },
    ],
  },
  {
    title: "Workflows",
    links: [
      { label: "5 HITL Approval Gates", href: "/#platform" },
      { label: "3PL Auto-Failover", href: "/#platform" },
      { label: "Shopify CSV Export", href: "/app" },
      { label: "WordPress HTML", href: "/app" },
      { label: "Meta Kill/Scale", href: "/#platform" },
    ],
  },
  {
    title: "Workspace",
    links: [
      { label: "Open /app Panel", href: "/app" },
      { label: "Pricing & Quotas", href: "/pricing" },
      { label: "14 Encrypted Keys", href: "/app" },
      { label: "Daily 09:00 Digest", href: "/app" },
    ],
  },
  {
    title: "Solutions",
    links: [
      { label: "Solo Dropshippers", href: "/pricing" },
      { label: "Multi-Store Brands", href: "/pricing" },
      { label: "E-Commerce Agencies", href: "/pricing" },
      { label: "UGC Performance Teams", href: "/#showcase" },
    ],
  },
  {
    title: "Compare",
    links: [
      { label: "Manual Sourcing", href: "/#workflow" },
      { label: "Separate Spy Tools", href: "/#platform" },
      { label: "Freelance UGC", href: "/#showcase" },
      { label: "Legacy Spreadsheets", href: "/app" },
    ],
  },
  {
    title: "Company",
    links: [
      { label: "Privacy Policy", href: "/privacy" },
      { label: "Terms of Service", href: "/terms" },
      { label: "Security (Fernet KMS)", href: "/privacy" },
      { label: BRAND_CONFIG.supportEmail, href: `mailto:${BRAND_CONFIG.supportEmail}` },
    ],
  },
];

export function MegaFooter() {
  const [online, setOnline] = useState<boolean | null>(null);

  useEffect(() => {
    fetch("/api/health")
      .then((r) => setOnline(r.ok))
      .catch(() => setOnline(false));
  }, []);

  return (
    <footer className="border-t border-[var(--border-hairline)] bg-black">
      <div className="mx-auto max-w-[1200px] px-5 py-16">
        <div className="grid grid-cols-2 gap-10 sm:grid-cols-3 lg:grid-cols-6">
          {FOOTER_COLUMNS.map((col) => (
            <div key={col.title}>
              <div className="text-[13px] font-medium text-white">{col.title}</div>
              <ul className="mt-4 space-y-2.5 text-[13px] text-white/50">
                {col.links.map((item) => (
                  <li key={item.label}>
                    <Link href={item.href} className="transition-colors hover:text-white">
                      {item.label}
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>

        <div className="mt-16 flex flex-col items-start justify-between gap-4 border-t border-[var(--border-hairline)] pt-8 text-[12px] text-white/45 sm:flex-row sm:items-center">
          <div className="flex items-center gap-2.5">
            <BrandMark size={16} />
            <span>
              © {new Date().getFullYear()} {BRAND_CONFIG.name}. Autonomous Dropshipping OS.
            </span>
          </div>

          <div className="flex items-center gap-5">
            <Link href="/privacy" className="hover:text-white">
              Privacy
            </Link>
            <Link href="/terms" className="hover:text-white">
              Terms
            </Link>
            <span className="inline-flex items-center gap-2 text-white/65">
              <span
                className={`h-2 w-2 rounded-full ${
                  online === false ? "bg-amber-400" : "bg-emerald-400"
                }`}
              />
              {online === false ? "Local API standby" : "All services online"}
            </span>
          </div>
        </div>
      </div>
    </footer>
  );
}
