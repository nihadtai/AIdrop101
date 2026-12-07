"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, ExternalLink, Loader2, Search, Tag, XCircle } from "lucide-react";
import { apiJson } from "@/lib/pipelineApi";
import {
  AccordionSection,
  GateShell,
  cleanText,
  fmtUsd,
  hitlCard,
  hitlInp,
  hitlLbl,
} from "./GateShell";

interface GateProps {
  pending: any;
  fallbackMessage?: string;
  busy: boolean;
  error: string;
  setError: (msg: string) => void;
  submit: (decision: string, extra?: Record<string, any>) => Promise<void>;
}

const PILLARS: [string, string][] = [
  ["velocity", "Sales velocity"],
  ["trend", "Demand trend"],
  ["margin", "Margin score"],
  ["saturation", "Saturation (penalty)"],
  ["ads", "Ads"],
];

// Where a radar product was seen (backend: winning_score.source_badges).
const SOURCE_COLORS: Record<string, string> = {
  amazon: "#ff9900",
  shopify: "#95bf47",
  tiktok_shop: "#fe2c55",
  tiktok_video: "#25f4ee",
  instagram_post: "#e1306c",
  meta_ad: "#4a90f5",
  meta_ads: "#4a90f5",
};

function SourceBadges({ badges }: { badges: any[] }) {
  return (
    <div className="mb-1.5 flex flex-wrap gap-1.5">
      {badges.map((b) => {
        const color = SOURCE_COLORS[b.source] || "#8892b0";
        const style = { color, borderColor: color, background: `${color}1f` };
        const cls = "rounded-full border px-2 py-[1px] text-[10.5px] font-medium";
        return /^https?:\/\//i.test(b.url || "") ? (
          <a key={b.source} href={b.url} title={b.value} target="_blank" rel="noreferrer" className={`${cls} hover:underline`} style={style}>
            {b.label} ↗
          </a>
        ) : (
          <span key={b.source} title={b.value} className={cls} style={style}>
            {b.label}
          </span>
        );
      })}
    </div>
  );
}

// The "Meta" badge already opens the Ad Library (the ad check's search, or the advertised
// product's own ad): no second link to it.
function hasAdLibraryBadge(p: any): boolean {
  return (p.source_badges || []).some(
    (b: any) =>
      (b.source === "meta_ads" && /^https?:\/\//i.test(b.url || "")) ||
      (b.source === "meta_ad" && /facebook\.com\/ads\/library/i.test(b.url || "")),
  );
}

// Winning score, pillars, margin and evidence links of a radar product (values come from the backend).
function ProductScore({ product: p }: { product: any }) {
  if (p.winning_score == null || !p.pillars) {
    return <div className="mt-3 text-[11.5px] text-[var(--ink-tertiary)]">Score: no data</div>;
  }
  const hasMargin = p.margin_multiple && p.retail_price_usd != null && p.landed_cost_usd != null;
  const badges: any[] = p.source_badges || [];
  // the badges already link to where it was seen; without them the first velocity proof does
  const links = (
    [
      ...(badges.length ? [] : [["velocity", 0]]),
      ["trend", 0],
      ["margin", -1],
    ] as [string, number][]
  )
    .map(([key, pick]) => p.pillars[key]?.evidence?.at(pick))
    .filter((e: any) => /^https?:\/\//i.test(e?.url || ""));

  return (
    <div className="mt-3 rounded-lg border border-[var(--border-hairline)] p-2.5 font-mono-code text-[10.5px] tabular-nums text-[var(--ink-secondary)]">
      <div className="mb-1.5 flex justify-between gap-2">
        <span className="text-[12.5px] font-medium text-[var(--ink-primary)]">
          Score {p.winning_score}/100
        </span>
        <span className="text-[var(--ink-tertiary)]">
          data coverage {Math.round((p.score_confidence || 0) * 100)}%
        </span>
      </div>
      {badges.length > 0 && <SourceBadges badges={badges} />}
      {PILLARS.map(([key, label]) => {
        const pillar = p.pillars[key];
        const flags = [pillar?.partial && "partial", pillar?.stale && "stale"].filter(Boolean).join(", ");
        return (
          <div key={key} className="flex justify-between gap-2">
            <span className="text-[var(--ink-tertiary)]">{label}</span>
            <span>
              {pillar?.available ? Math.round(pillar.score) : "no data"}
              {pillar?.available && flags ? ` (${flags})` : ""}
            </span>
          </div>
        );
      })}
      <div className="flex justify-between gap-2">
        <span className="text-[var(--ink-tertiary)]">Retail / landed</span>
        <span>
          {hasMargin
            ? `${fmtUsd(p.retail_price_usd)} / ${fmtUsd(p.landed_cost_usd)} = ${p.margin_multiple}x${p.margin_verified ? "" : " (est.)"}`
            : "no data"}
        </span>
      </div>
      {links.length > 0 && (
        <div className="mt-1.5 flex flex-wrap gap-3">
          {links.map((e: any) => (
            <a
              key={e.url}
              href={e.url}
              title={e.value}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-[var(--status-info-fg)] hover:underline"
            >
              {e.source} <ExternalLink size={10} />
            </a>
          ))}
        </div>
      )}
    </div>
  );
}

// "Mark as brand": the term (the backend's brand guess, editable) is blocked for every later search.
function BrandMark({
  index,
  guess,
  busy,
  submit,
}: {
  index: number;
  guess: string;
  busy: boolean;
  submit: GateProps["submit"];
}) {
  const [term, setTerm] = useState(guess || "");
  const clean = term.trim();
  return (
    <div className="flex gap-2">
      <input
        value={term}
        maxLength={60}
        onChange={(e) => setTerm(e.target.value)}
        placeholder="Brand name, e.g. HydroJug"
        title="Products with this word are never offered again"
        aria-label={`Brand of option ${index + 1}`}
        className={`${hitlInp} min-w-0 flex-1 !py-1.5 !text-[12px]`}
      />
      <button
        type="button"
        disabled={busy || clean.length < 3}
        onClick={() => {
          if (window.confirm(`Block "${clean}" as a brand? Products with this word are never offered again.`)) {
            void submit(`brand_${index}`, { brand_term: clean });
          }
        }}
        className="btn-secondary !min-h-[34px] whitespace-nowrap !text-[12px] !text-[var(--status-danger-fg)]"
      >
        <Tag size={13} /> Mark as brand
      </button>
    </div>
  );
}

// Optional reason per product when re-running Agent 01 (backend: score_calibration.REJECT_REASONS).
// Agent 01's dropship-fit check learns only from rejections that carry a reason.
const REJECT_REASONS: [string, string][] = [
  ["", "No reason"],
  ["brand", "Brand / licensed"],
  ["commodity", "Ordinary product"],
  ["low_margin", "Low margin"],
  ["saturated", "Saturated"],
  ["other", "Other"],
];

/* ═══════════════════════ 01. Product Gate ═══════════════════════ */
export function ProductGate({ pending, fallbackMessage, busy, error, submit }: GateProps) {
  const products: any[] = pending?.products || [];
  const [reasons, setReasons] = useState<Record<string, string>>({});
  useEffect(() => setReasons({}), [pending]); // new products, new reasons
  const picked = Object.fromEntries(Object.entries(reasons).filter(([, v]) => v));

  return (
    <GateShell
      step="product_approval"
      backendMessage={pending?.message || fallbackMessage}
      error={error}
      footer={
        <>
          <button
            type="button"
            disabled={busy}
            onClick={() => submit("rejected", Object.keys(picked).length ? { reject_reasons: picked } : {})}
            className="btn-secondary !border-red-500/35 !text-[12.5px] !text-[var(--status-danger-fg)]"
          >
            <XCircle size={14} /> Re-run Agent 01 Research
          </button>
          <span className="font-mono-code text-[11px] text-[var(--ink-tertiary)]">
            Choose one of {products.length} candidates above
          </span>
        </>
      }
    >
      <div className="space-y-4">
        {pending?.market_research && (
          <AccordionSection
            title="Deep Market Research Report"
            badge={pending.researched_product || "Agent 01"}
            defaultOpen
          >
            <pre className="max-h-64 overflow-auto whitespace-pre-wrap font-sans text-[12.5px] leading-relaxed text-[var(--ink-secondary)]">
              {cleanText(pending.market_research)}
            </pre>
          </AccordionSection>
        )}

        <div className="grid gap-4 md:grid-cols-3">
          {products.map((p, i) => (
            <div key={i} className={`${hitlCard} flex flex-col justify-between`}>
              <div>
                {p.image_url && (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={p.image_url}
                    alt={p.name}
                    className="mb-3 aspect-[16/10] w-full rounded-lg border border-[var(--border-hairline)] object-cover"
                  />
                )}
                <div className="text-[14px] font-medium leading-snug text-[var(--ink-primary)]">
                  {p.name}
                </div>
                {p.english_name && (
                  <div className="mt-0.5 text-[11.5px] text-[var(--ink-tertiary)]">{p.english_name}</div>
                )}
                <p className="mt-2 line-clamp-3 text-[12px] leading-relaxed text-[var(--ink-secondary)]">
                  {p.what_it_does || p.description || p.wow_factor || ""}
                </p>

                <ProductScore product={p} />

                {(p.tiktok_search_url || (p.meta_ads_url && !hasAdLibraryBadge(p))) && (
                  <div className="mt-3 flex flex-wrap gap-3 text-[11.5px]">
                    {p.tiktok_search_url && (
                      <a
                        href={p.tiktok_search_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-[var(--status-info-fg)] hover:underline"
                      >
                        TikTok <ExternalLink size={11} />
                      </a>
                    )}
                    {p.meta_ads_url && !hasAdLibraryBadge(p) && (
                      <a
                        href={p.meta_ads_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-[var(--status-info-fg)] hover:underline"
                      >
                        Meta Ads Library <ExternalLink size={11} />
                      </a>
                    )}
                  </div>
                )}
              </div>

              <div className="mt-4 flex flex-col gap-2 border-t border-[var(--border-hairline)] pt-3">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => submit(`research_${i}`)}
                  className="btn-secondary w-full !min-h-[34px] !text-[12px]"
                >
                  Deep Market Research
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => submit(`approved_${i}`)}
                  className="btn-primary w-full !min-h-[34px] !text-[12px]"
                >
                  <CheckCircle2 size={13} /> Select Option #{i + 1}
                </button>
                <BrandMark key={p.radar_cluster_id || i} index={i} guess={p.brand_guess || ""} busy={busy} submit={submit} />
                <select
                  value={reasons[String(i)] || ""}
                  disabled={busy}
                  onChange={(e) => setReasons((r) => ({ ...r, [String(i)]: e.target.value }))}
                  title="Optional: why this product is not wanted, sent with Re-run Agent 01"
                  aria-label={`Reject reason of option ${i + 1}`}
                  className={`${hitlInp} !py-1.5 !text-[12px]`}
                >
                  {REJECT_REASONS.map(([value, label]) => (
                    <option key={value} value={value}>
                      {value ? `If re-run: ${label}` : "If re-run: no reason"}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          ))}
        </div>
      </div>
    </GateShell>
  );
}

/* ═══════════════════════ 02. Supplier Gate ═══════════════════════ */
export function SupplierGate({
  pending,
  fallbackMessage,
  busy,
  error,
  setError,
  submit,
  targetCountry = "US",
}: GateProps & { targetCountry?: string }) {
  const suppliers: any[] = pending?.suppliers || (pending?.supplier ? [pending.supplier] : []);
  const product = pending?.product || {};
  const [link, setLink] = useState("");
  const [backup, setBackup] = useState("");
  const [failover, setFailover] = useState(true);
  const [costUsd, setCostUsd] = useState("");
  const [priceCny, setPriceCny] = useState("");

  // 1688 Visual Search state
  const [vsBusy, setVsBusy] = useState(false);
  const [vsResult, setVsResult] = useState<any>(null);
  const [cookiesJson, setCookiesJson] = useState("");
  const [cookieMsg, setCookieMsg] = useState("");

  const manual = () => {
    const x: Record<string, any> = { auto_failover: failover };
    if (link.trim()) x.manual_link = link.trim();
    if (backup.trim()) x.backup_link = backup.trim();
    if (costUsd !== "") x.manual_cost_usd = Number(costUsd);
    if (priceCny !== "") x.manual_price_cny = Number(priceCny);
    return x;
  };

  const run1688Search = async () => {
    setVsBusy(true);
    setError("");
    try {
      const data = await apiJson("/api/sourcing/1688-visual-search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          image_url: product.image_url || "",
          keyword:
            product.chinese_keywords ||
            product.sourcing_search_query ||
            product.english_name ||
            product.name ||
            "",
          target_country: targetCountry || "US",
        }),
      });
      setVsResult(data);
    } catch (e: any) {
      setError(e?.message || "1688 visual search failed");
    } finally {
      setVsBusy(false);
    }
  };

  const save1688Cookies = async () => {
    if (!cookiesJson.trim()) return;
    setCookieMsg("");
    try {
      await apiJson("/api/sourcing/1688-session/cookies", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ cookies_json: cookiesJson.trim() }),
      });
      setCookieMsg("1688 session cookies saved. Re-running search...");
      setCookiesJson("");
      await run1688Search();
    } catch (e: any) {
      setCookieMsg(e?.message || "Invalid cookies JSON");
    }
  };

  return (
    <GateShell
      step="supplier_approval"
      backendMessage={pending?.message || fallbackMessage}
      error={error}
      footer={
        <>
          <button
            type="button"
            disabled={busy}
            onClick={() => submit("rejected")}
            className="btn-secondary !border-red-500/35 !text-[12.5px] !text-[var(--status-danger-fg)]"
          >
            <XCircle size={14} /> Back to Product Selection
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => submit("approved", manual())}
            className="btn-blue !text-[12.5px]"
          >
            <CheckCircle2 size={14} /> Approve Best / Manual Supplier
          </button>
        </>
      }
    >
      <div className="space-y-4">
        <div className="grid gap-3 md:grid-cols-3">
          {suppliers.map((s, i) => {
            const ue = s.unit_economics || {};
            return (
              <div key={i} className={`${hitlCard} flex flex-col justify-between`}>
                <div>
                  {s.product_image_url && (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={s.product_image_url}
                      alt=""
                      className="mb-2.5 h-28 w-full rounded-lg border border-[var(--border-hairline)] object-cover"
                    />
                  )}
                  <div className="text-[13.5px] font-medium text-[var(--ink-primary)]">
                    {s.supplier_name || s.platform || `Supplier #${i + 1}`}
                  </div>
                  <div className="mt-0.5 text-[11.5px] text-[var(--ink-secondary)]">
                    {s.platform || "Direct"} · {s.fulfillment_method || s.logistic_line || "Dropship"}
                    {s.delivery_days ? ` · ${s.delivery_days}d` : ""}
                  </div>
                  <div className="mt-2.5 space-y-1 font-mono-code text-[11.5px] tabular-nums">
                    <div className="flex justify-between">
                      <span className="text-[var(--ink-tertiary)]">Landed</span>
                      <span className="font-medium text-[var(--ink-primary)]">
                        {fmtUsd(s.landed_cost_usd ?? ue.product_cost)}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[var(--ink-tertiary)]">Retail</span>
                      <span className="font-medium text-[var(--ink-primary)]">
                        {fmtUsd(ue.selling_price)}
                      </span>
                    </div>
                    {ue.profit_margin_pct != null && (
                      <div className="flex justify-between text-[var(--status-success-fg)]">
                        <span>Net Margin</span>
                        <span>
                          {Number(ue.profit_margin_pct).toFixed(1)}% ({fmtUsd(ue.estimated_profit_per_unit)})
                        </span>
                      </div>
                    )}
                  </div>
                  {(s.product_url || s.url) && (
                    <a
                      href={s.product_url || s.url}
                      target="_blank"
                      rel="noreferrer"
                      className="mt-2 inline-flex items-center gap-1 text-[11.5px] text-[var(--status-info-fg)] hover:underline"
                    >
                      View Listing <ExternalLink size={11} />
                    </a>
                  )}
                </div>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => submit(`approved_${i}`, manual())}
                  className="btn-primary mt-3 w-full !min-h-[34px] !text-[12px]"
                >
                  <CheckCircle2 size={13} /> Select Supplier #{i + 1}
                </button>
              </div>
            );
          })}
        </div>

        <AccordionSection title="1688 Visual Factory Search" badge="YunExpress 3PL">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-[12px] text-[var(--ink-secondary)]">
              Match product image against 1688 factories and bind Primary (#1) or Backup (#2) links.
            </p>
            <button
              type="button"
              onClick={run1688Search}
              disabled={vsBusy}
              className="btn-secondary !min-h-[32px] !text-[12px]"
            >
              {vsBusy ? <Loader2 size={13} className="animate-spin" /> : <Search size={13} />} Search 1688 by Image
            </button>
          </div>

          {vsResult && (
            <div className="mt-3 space-y-2">
              {Array.isArray(vsResult.suppliers) && vsResult.suppliers.length > 0 ? (
                <div className="grid gap-2 md:grid-cols-2">
                  {vsResult.suppliers.map((item: any, idx: number) => (
                    <div
                      key={idx}
                      className="flex items-center justify-between gap-2 rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-2.5 text-[11.5px]"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="truncate font-medium text-[var(--ink-primary)]">
                          {item.product_name || "1688 Factory Offer"}
                        </div>
                        <div className="font-mono-code text-[11px] text-[var(--ink-secondary)] tabular-nums">
                          {item.price_cny != null ? `¥${item.price_cny}` : "Quote"} · Landed{" "}
                          {fmtUsd(item.total_landed_usd)} · MOQ {item.moq || 1}
                        </div>
                      </div>
                      <div className="flex shrink-0 gap-1.5">
                        <button
                          type="button"
                          onClick={() => {
                            setLink(item.product_url || "");
                            if (item.price_cny != null) setPriceCny(String(item.price_cny));
                          }}
                          className="rounded-md border border-emerald-500/30 bg-emerald-500/15 px-2 py-1 text-[11px] font-medium text-[var(--status-success-fg)]"
                        >
                          Set #1
                        </button>
                        <button
                          type="button"
                          onClick={() => setBackup(item.product_url || "")}
                          className="rounded-md border border-amber-500/30 bg-amber-500/15 px-2 py-1 text-[11px] font-medium text-[var(--status-warn-fg)]"
                        >
                          Set #2
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-[12px]">
                  <div className="text-[var(--status-warn-fg)]">
                    {vsResult.reason || "No direct 1688 image matches returned."}
                  </div>
                  {vsResult.fallback_search_url && (
                    <a
                      href={vsResult.fallback_search_url}
                      target="_blank"
                      rel="noreferrer"
                      className="mt-1.5 inline-flex items-center gap-1 text-[var(--status-info-fg)] underline"
                    >
                      Open 1688 keyword search <ExternalLink size={11} />
                    </a>
                  )}
                  <details className="mt-2">
                    <summary className="cursor-pointer text-[11.5px] text-[var(--ink-secondary)]">
                      Admin: Save shared 1688 cookie JSON session
                    </summary>
                    <textarea
                      rows={3}
                      value={cookiesJson}
                      onChange={(e) => setCookiesJson(e.target.value)}
                      placeholder='[{"name":"_tb_token_","value":"...","domain":".1688.com","path":"/"}]'
                      className={`${hitlInp} mt-2 font-mono-code !text-[11px]`}
                    />
                    <div className="mt-1.5 flex items-center gap-2">
                      <button
                        type="button"
                        onClick={save1688Cookies}
                        className="btn-secondary !min-h-[30px] !text-[11.5px]"
                      >
                        Save Cookies &amp; Retry
                      </button>
                      {cookieMsg && (
                        <span className="text-[11px] text-[var(--status-success-fg)]">{cookieMsg}</span>
                      )}
                    </div>
                  </details>
                </div>
              )}
            </div>
          )}
        </AccordionSection>

        <AccordionSection title="Manual Supplier Link, Cost Override & Auto-Failover" badge="Optional">
          <div className="grid gap-3 md:grid-cols-2">
            <div>
              <label className={hitlLbl}>Primary supplier link (#1)</label>
              <input
                className={hitlInp}
                value={link}
                onChange={(e) => setLink(e.target.value)}
                placeholder="https://detail.1688.com/offer/..."
              />
            </div>
            <div>
              <label className={hitlLbl}>Backup #2 link (auto-failover)</label>
              <input
                className={hitlInp}
                value={backup}
                onChange={(e) => setBackup(e.target.value)}
                placeholder="https://..."
              />
            </div>
            <div>
              <label className={hitlLbl}>Manual unit cost (USD)</label>
              <input
                className={hitlInp}
                type="number"
                step="0.01"
                value={costUsd}
                onChange={(e) => setCostUsd(e.target.value)}
                placeholder="Optional override"
              />
            </div>
            <div>
              <label className={hitlLbl}>Manual factory price (CNY)</label>
              <input
                className={hitlInp}
                type="number"
                step="0.01"
                value={priceCny}
                onChange={(e) => setPriceCny(e.target.value)}
                placeholder="Calculates YunExpress landed cost"
              />
            </div>
            <label className="flex items-center gap-2 text-[12px] text-[var(--ink-secondary)] md:col-span-2">
              <input
                type="checkbox"
                checked={failover}
                onChange={(e) => setFailover(e.target.checked)}
                className="accent-[#0099ff]"
              />
              Enable automatic failover to Backup #2 on stockout or &gt;10% price spike
            </label>
          </div>
        </AccordionSection>
      </div>
    </GateShell>
  );
}
