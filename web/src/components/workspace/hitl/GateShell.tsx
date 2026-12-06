"use client";

import { useState, type ReactNode } from "react";
import { ChevronDown, ShieldAlert } from "lucide-react";

export const hitlInp =
  "w-full rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] px-3 py-2 text-[13px] text-[var(--ink-primary)] placeholder:text-[var(--ink-tertiary)] outline-none transition-colors focus:border-[#0099ff]";
export const hitlLbl = "mb-1.5 block text-[11px] font-medium text-[var(--ink-secondary)]";
export const hitlCard =
  "rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-elevated)] p-4 transition-colors";

export const fmtUsd = (n: any) =>
  n == null || n === "" || isNaN(Number(n)) ? "—" : `$${Number(n).toFixed(2)}`;

export const cleanText = (s: any) => String(s ?? "").replace(/\*\*/g, "").trim();

const GATE_META: Record<string, { index: number; title: string; subtitle: string }> = {
  product_approval: {
    index: 1,
    title: "Select Winning Product",
    subtitle: "Review Agent 01 viral candidates, run optional deep market research, and lock your hero SKU.",
  },
  supplier_approval: {
    index: 2,
    title: "Confirm Supplier & 3PL Binding",
    subtitle: "Compare landed unit economics, run 1688 visual factory search, or bind a manual primary & backup link.",
  },
  store_config_approval: {
    index: 3,
    title: "Configure DTC Storefront",
    subtitle: "Build automatically with UI/UX Pro Max or customize brand identity, typography, and product gallery.",
  },
  store_approval: {
    index: 4,
    title: "Review Live Storefront",
    subtitle: "Inspect the generated landing page, preview exports, and save to your Winning Catalog.",
  },
  stage_one_decision: {
    index: 5,
    title: "Stage 1 Complete — Choose Next Action",
    subtitle: "Add another winning product to your catalog or proceed to Stage 2 AI UGC & Social production.",
  },
  video_source_approval: {
    index: 6,
    title: "9:16 AI UGC & Social Studio",
    subtitle: "Configure language, quality tier, creator avatar, B-Roll visuals, and review real-time unit cost.",
  },
  creatives_approval: {
    index: 7,
    title: "Review Generated Ad Creatives",
    subtitle: "Audit rendered 9:16 UGC videos, retry any failed variants at $0 shared cost, or launch Agent 06.",
  },
};

interface GateShellProps {
  step: string;
  backendMessage?: string;
  error?: string;
  footer?: ReactNode;
  children: ReactNode;
}

export function GateShell({ step, backendMessage, error, footer, children }: GateShellProps) {
  const meta = GATE_META[step] || {
    index: 0,
    title: "Human-in-the-Loop Review",
    subtitle: "Review the current agent output and approve to continue.",
  };

  const cleanedMsg = cleanText(backendMessage);

  return (
    <section
      aria-label={meta.title}
      className="relative overflow-hidden rounded-[14px] border border-[var(--border-strong)] bg-[var(--bg-surface)] shadow-sm"
    >
      {/* Subtle 2px top accent bar */}
      <div className="h-[2px] w-full bg-[#0099ff]" />

      {/* Header + 7-step progress indicator */}
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-[var(--border-hairline)] px-5 py-4">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-md border border-[#0099ff]/30 bg-[#0099ff]/10 px-2 py-0.5 font-mono-code text-[10.5px] font-medium text-[var(--status-info-fg)]">
              <ShieldAlert size={12} />
              {meta.index > 0 ? `GATE 0${meta.index} / 07` : "HITL GATE"}
            </span>
            <span className="font-mono-code text-[11px] text-[var(--ink-tertiary)]">{step}</span>
          </div>
          <h2 className="font-display mt-2 text-[17px] font-medium tracking-tight text-[var(--ink-primary)]">
            {meta.title}
          </h2>
          <p className="mt-0.5 text-[12.5px] text-[var(--ink-secondary)]">{meta.subtitle}</p>
        </div>

        {/* 7-dot gate stepper */}
        <div className="flex items-center gap-1.5 pt-1" aria-label="Approval progress">
          {[1, 2, 3, 4, 5, 6, 7].map((n) => {
            const done = meta.index > n;
            const current = meta.index === n;
            return (
              <span
                key={n}
                title={`Gate 0${n}`}
                className={`h-1.5 rounded-full transition-all ${
                  current
                    ? "w-5 bg-[#0099ff]"
                    : done
                      ? "w-2 bg-emerald-500/70"
                      : "w-2 bg-[var(--border-strong)]"
                }`}
              />
            );
          })}
        </div>
      </div>

      {/* Collapsible agent note (when backend provides extra context) */}
      {cleanedMsg && (
        <details className="border-b border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-5 py-2.5 text-[12px]">
          <summary className="cursor-pointer select-none font-medium text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]">
            Agent Checkpoint Note
          </summary>
          <p className="mt-1.5 whitespace-pre-line leading-relaxed text-[var(--ink-secondary)]">
            {cleanedMsg}
          </p>
        </details>
      )}

      {/* Main gate body */}
      <div className="p-5">{children}</div>

      {/* Error alert */}
      {error && (
        <div className="mx-5 mb-4 rounded-lg border border-red-500/35 bg-red-500/10 px-3.5 py-2.5 text-[12.5px] text-[var(--status-danger-fg)]">
          {error}
        </div>
      )}

      {/* Unified footer action bar */}
      {footer && (
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-5 py-3.5">
          {footer}
        </div>
      )}
    </section>
  );
}

interface AccordionSectionProps {
  title: string;
  badge?: string;
  defaultOpen?: boolean;
  children: ReactNode;
}

export function AccordionSection({
  title,
  badge,
  defaultOpen = false,
  children,
}: AccordionSectionProps) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="overflow-hidden rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-elevated)]">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors hover:bg-[var(--bg-subtle)]"
      >
        <div className="flex items-center gap-2.5">
          <span className="text-[13px] font-medium text-[var(--ink-primary)]">{title}</span>
          {badge && (
            <span className="rounded border border-[var(--border-hairline)] bg-[var(--bg-surface)] px-2 py-0.5 font-mono-code text-[10.5px] text-[var(--ink-secondary)]">
              {badge}
            </span>
          )}
        </div>
        <ChevronDown
          size={15}
          className={`shrink-0 text-[var(--ink-secondary)] transition-transform ${
            open ? "rotate-180" : ""
          }`}
        />
      </button>
      {open && <div className="border-t border-[var(--border-hairline)] p-4">{children}</div>}
    </div>
  );
}
