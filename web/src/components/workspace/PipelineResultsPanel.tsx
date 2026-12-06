"use client";

import { useState } from "react";
import { CheckCircle2, ExternalLink, Loader2, RefreshCw, ShieldCheck } from "lucide-react";
import { apiJson, withUid } from "@/lib/pipelineApi";

interface Props {
  results: any;
  onRefresh: () => void | Promise<void>;
  onNavigateTab?: (tab: "sourcing" | "store" | "ugc" | "social" | "ads") => void;
}

const usd = (n: any) => (n == null || n === "" || isNaN(Number(n)) ? "—" : `$${Number(n).toFixed(2)}`);

export function PipelineResultsPanel({ results, onRefresh, onNavigateTab }: Props) {
  const [watchMsg, setWatchMsg] = useState("");
  const [watchBusy, setWatchBusy] = useState(false);
  const [retryingIdx, setRetryingIdx] = useState<number | null>(null);

  if (!results || typeof results !== "object") return null;

  const product = results.product;
  const supplier = results.supplier;
  const ue = supplier?.unit_economics || results.unit_economics || {};
  const bindingSku = results.binding_sku || storeSku(results.store) || supplier?.binding_sku || "";
  const store = results.store;
  const creatives: any[] = Array.isArray(results.creative)
    ? results.creative
    : Array.isArray(results.creatives)
      ? results.creatives
      : [];
  const creativeAssets = results.creative_assets || {};
  const staticAds: any[] = Array.isArray(creativeAssets.static_ads) ? creativeAssets.static_ads : [];
  const brand = results.brand || results.social_media?.brand;
  const contentPlan: any[] =
    results.content_plan || results.social_media?.content_plan || [];
  const ads = results.ads || results.ad_campaigns || results.media_buyer;

  const hasAny =
    Boolean(product?.name) ||
    Boolean(supplier?.supplier_name || supplier?.platform) ||
    Boolean(store) ||
    creatives.length > 0 ||
    contentPlan.length > 0 ||
    Boolean(ads);

  if (!hasAny) return null;

  const handleRegisterWatch = async () => {
    setWatchBusy(true);
    setWatchMsg("");
    try {
      const r = await apiJson("/api/monitoring/register", { method: "POST" });
      setWatchMsg(`Registered Watch #${r.watch_id} in Phase 4 Monitor.`);
    } catch (e: any) {
      setWatchMsg(e?.message || "Could not register supplier watch.");
    } finally {
      setWatchBusy(false);
    }
  };

  const handleRetryVariant = async (c: any, idx: number) => {
    const rUid = c.run_uid || creativeAssets.run_uid;
    if (!rUid) return;
    setRetryingIdx(idx);
    try {
      await apiJson("/api/creative/retry-variant", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ run_uid: rUid, variant_index: c.variant_index ?? idx }),
      });
      await onRefresh();
    } catch {
      // handled on refresh
    } finally {
      setRetryingIdx(null);
    }
  };

  const liveStoreUrl = store?.store_url || (bindingSku ? `/store/${bindingSku}` : "");

  return (
    <div className="space-y-4 rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-5">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-hairline)] pb-3">
        <div className="flex items-center gap-2 text-[14px] font-medium">
          <CheckCircle2 size={16} className="text-emerald-400" />
          <span>Live 6-Agent Pipeline Outputs</span>
        </div>
        {bindingSku && (
          <span className="rounded border border-[var(--border-hairline)] bg-[var(--bg-canvas)] px-2 py-0.5 font-mono-code text-[11px] text-[#66c2ff]">
            SKU: {bindingSku}
          </span>
        )}
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        {/* Agent 01: Product */}
        {product?.name && (
          <div className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-4">
            <div className="text-[11px] uppercase tracking-wider text-[var(--ink-secondary)]">
              Agent 01 · Product &amp; Research
            </div>
            <div className="mt-2 flex gap-3">
              {product.image_url && (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={product.image_url} alt={product.name} className="h-20 w-20 shrink-0 rounded-md object-cover" />
              )}
              <div className="min-w-0">
                <div className="text-[13.5px] font-semibold">{product.name}</div>
                {product.english_name && (
                  <div className="text-[11.5px] text-[var(--ink-secondary)]">{product.english_name}</div>
                )}
                <p className="mt-1 line-clamp-2 text-[11.5px] text-[var(--ink-secondary)]">
                  {product.what_it_does || product.description}
                </p>
              </div>
            </div>
            {results.market_research_report && (
              <details className="mt-2 text-[11.5px] text-[var(--ink-secondary)]">
                <summary className="cursor-pointer text-[#66c2ff]">View Market Research Report</summary>
                <pre className="mt-1.5 max-h-48 overflow-auto whitespace-pre-wrap font-sans">
                  {String(results.market_research_report)}
                </pre>
              </details>
            )}
          </div>
        )}

        {/* Agent 02: Supplier & Economics */}
        {supplier && (
          <div className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-4">
            <div className="flex items-center justify-between">
              <span className="text-[11px] uppercase tracking-wider text-[var(--ink-secondary)]">
                Agent 02 · Sourcing &amp; Unit Economics
              </span>
              <button
                type="button"
                onClick={handleRegisterWatch}
                disabled={watchBusy}
                className="inline-flex items-center gap-1 text-[11px] text-[#66c2ff] hover:underline"
              >
                <ShieldCheck size={12} /> {watchBusy ? "Saving..." : "Watch Supplier"}
              </button>
            </div>
            <div className="mt-2 text-[13.5px] font-semibold">
              {supplier.supplier_name || supplier.platform || "Bound Supplier"}
            </div>
            <div className="text-[11.5px] text-[var(--ink-secondary)]">
              {supplier.platform || "Direct"} · {supplier.fulfillment_method || supplier.logistic_line || "3PL"}
            </div>
            <div className="mt-2 grid grid-cols-3 gap-2 font-mono-code text-[11.5px]">
              <div>
                <span className="block text-[10px] text-[var(--ink-secondary)]">Cost</span>
                <b>{usd(ue.product_cost ?? supplier.landed_cost_usd)}</b>
              </div>
              <div>
                <span className="block text-[10px] text-[var(--ink-secondary)]">Retail</span>
                <b className="text-[#66c2ff]">{usd(ue.selling_price)}</b>
              </div>
              <div>
                <span className="block text-[10px] text-[var(--ink-secondary)]">Net Profit</span>
                <b className="text-emerald-400">{usd(ue.estimated_profit_per_unit)}</b>
              </div>
            </div>
            {watchMsg && <div className="mt-1.5 text-[11px] text-emerald-400">{watchMsg}</div>}
          </div>
        )}
      </div>

      {/* Agent 03: Storefront */}
      {store && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-4">
          <div>
            <div className="text-[11px] uppercase tracking-wider text-[var(--ink-secondary)]">
              Agent 03 · Hosted DTC Storefront &amp; Exports
            </div>
            <div className="mt-1 text-[13.5px] font-semibold">
              {store.copy?.product_title || store.brand_name || product?.name || "Storefront Ready"}
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            {liveStoreUrl && (
              <a href={liveStoreUrl} target="_blank" rel="noreferrer" className="btn-blue !text-[12px]">
                <ExternalLink size={13} /> Open Live Store
              </a>
            )}
            <a href={withUid("/api/preview/wordpress")} target="_blank" rel="noreferrer" className="btn-secondary !text-[12px]">
              Preview WP <ExternalLink size={12} />
            </a>
            <a href={withUid("/api/export/wordpress")} className="btn-secondary !text-[12px]">
              Download WP HTML
            </a>
            <a href={withUid("/api/export/shopify")} className="btn-secondary !text-[12px]">
              Shopify CSV
            </a>
          </div>
        </div>
      )}

      {/* Agent 04: Creatives */}
      {(creatives.length > 0 || staticAds.length > 0) && (
        <div className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-4">
          <div className="mb-3 flex items-center justify-between">
            <span className="text-[11px] uppercase tracking-wider text-[var(--ink-secondary)]">
              Agent 04 · 9:16 AI UGC Videos ({creatives.length}) &amp; Static Ads ({staticAds.length})
            </span>
            {onNavigateTab && (
              <button type="button" onClick={() => onNavigateTab("ugc")} className="text-[11.5px] text-[#66c2ff] hover:underline">
                Open UGC Studio →
              </button>
            )}
          </div>
          <div className="grid gap-3 md:grid-cols-3">
            {creatives.map((c, i) => {
              const failed = c.status === "failed" || !c.video_url;
              return (
                <div key={i} className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-3">
                  <div className="mb-1.5 flex items-center justify-between text-[12px] font-medium">
                    <span>{c.hook_label || c.hook_type || `Variant #${i + 1}`}</span>
                    <span className="font-mono-code text-[10.5px] text-[var(--ink-secondary)]">
                      {String(c.quality_tier || "balanced").toUpperCase()}
                    </span>
                  </div>
                  {failed ? (
                    <div className="space-y-2">
                      <div className="text-[11px] text-red-300">{c.error || "Failed"}</div>
                      {(c.run_uid || creativeAssets.run_uid) && (
                        <button
                          type="button"
                          disabled={retryingIdx === i}
                          onClick={() => handleRetryVariant(c, i)}
                          className="btn-secondary w-full !text-[11.5px]"
                        >
                          {retryingIdx === i ? <Loader2 size={12} className="animate-spin" /> : <RefreshCw size={12} />}{" "}
                          Retry Cached Variant
                        </button>
                      )}
                    </div>
                  ) : (
                    <>
                      <video src={c.video_url} controls playsInline className="max-h-[340px] w-full rounded bg-black" />
                      <a href={c.video_url} download className="mt-1.5 inline-block text-[11px] text-[#66c2ff] underline">
                        Download MP4
                      </a>
                    </>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Agent 05 & Agent 06 */}
      {(brand || contentPlan.length > 0 || ads) && (
        <div className="grid gap-4 md:grid-cols-2">
          {(brand || contentPlan.length > 0) && (
            <div className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-4">
              <div className="flex items-center justify-between">
                <span className="text-[11px] uppercase tracking-wider text-[var(--ink-secondary)]">
                  Agent 05 · Brand &amp; 7-Day Social Plan
                </span>
                {onNavigateTab && (
                  <button type="button" onClick={() => onNavigateTab("social")} className="text-[11px] text-[#66c2ff] hover:underline">
                    Postiz Scheduler →
                  </button>
                )}
              </div>
              <div className="mt-1.5 text-[13px] font-semibold">
                {brand?.name || brand?.brand_name || "Brand Identity"}
                {brand?.slogan ? ` — "${brand.slogan}"` : ""}
              </div>
              <div className="mt-1 text-[11.5px] text-[var(--ink-secondary)]">
                Scheduled posts ready: {contentPlan.length} days
              </div>
            </div>
          )}

          {ads && (
            <div className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-4">
              <div className="flex items-center justify-between">
                <span className="text-[11px] uppercase tracking-wider text-[var(--ink-secondary)]">
                  Agent 06 · Meta Ads &amp; ROAS Rules
                </span>
                {onNavigateTab && (
                  <button type="button" onClick={() => onNavigateTab("ads")} className="text-[11px] text-[#66c2ff] hover:underline">
                    View Campaign Blueprint →
                  </button>
                )}
              </div>
              <div className="mt-1.5 text-[12px] text-emerald-400">
                {Array.isArray(ads) ? `${ads.length} Campaign Blueprint(s) Ready` : "CBO/ABO Campaign Blueprint Ready"}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function storeSku(store: any): string {
  if (!store || typeof store !== "object") return "";
  return String(store.binding_sku || "");
}
