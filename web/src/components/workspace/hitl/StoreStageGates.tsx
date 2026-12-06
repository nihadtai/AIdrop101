"use client";

import { useRef, useState } from "react";
import { CheckCircle2, ExternalLink, Eye, Plus, Upload, XCircle } from "lucide-react";
import { uploadFile, withUid } from "@/lib/pipelineApi";
import {
  GateShell,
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

type StoreTabId = "brand" | "design" | "gallery";

/* ═══════════════════════ 03. Store Config Gate ═══════════════════════ */
export function StoreConfigGate({ pending, fallbackMessage, busy, error, setError, submit }: GateProps) {
  const prev = pending?.store_config || {};
  const brandObj = pending?.brand || {};
  const ue = pending?.unit_economics || {};
  const presets: any[] = pending?.design_presets || [];
  const fonts: any[] = pending?.font_pairs || [];
  const suggested: string[] = pending?.suggested_images || [];
  const recColors = pending?.recommended_design?.colors || {};

  const [mode, setMode] = useState<"auto" | "manual">(prev.mode === "manual" ? "manual" : "auto");
  const [activeTab, setActiveTab] = useState<StoreTabId>("brand");

  const [brandName, setBrandName] = useState(prev.brand_name || brandObj.brand_name || brandObj.name || "");
  const [logo, setLogo] = useState(prev.logo_url || brandObj.logo_url || "");
  const [price, setPrice] = useState(String(prev.selling_price ?? ue.selling_price ?? 39.99));
  const [cmp, setCmp] = useState(prev.compare_at_price ? String(prev.compare_at_price) : "");
  const [preset, setPreset] = useState(prev.design_preset || "auto");
  const [colorMode, setColorMode] = useState(prev.color_mode || "auto");
  const [primary, setPrimary] = useState(prev.primary_color || recColors.primary || "#059669");
  const [accent, setAccent] = useState(prev.accent_color || recColors.accent || "#EA580C");
  const [font, setFont] = useState(prev.font_pair || "auto");
  const [images, setImages] = useState<string[]>(
    prev.product_images?.length
      ? prev.product_images
      : [...suggested.slice(0, 4), "", "", "", ""].slice(0, Math.max(4, suggested.length)),
  );
  const [uploading, setUploading] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const logoRef = useRef<HTMLInputElement>(null);

  const upload = async (f: File, cb: (url: string) => void) => {
    setUploading(true);
    setError("");
    try {
      const r = await uploadFile("/api/store/upload-asset", f);
      cb(r.url);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setUploading(false);
    }
  };

  const validImgCount = images.map((s) => s.trim()).filter(Boolean).length;

  const submitManual = () => {
    const sp = parseFloat(price);
    if (!sp || sp <= 0) {
      setActiveTab("brand");
      return setError("Enter a valid selling price (> 0).");
    }
    const imgs = images.map((s) => s.trim()).filter(Boolean);
    if (imgs.length < 4) {
      setActiveTab("gallery");
      return setError(`Manual mode requires at least 4 product images (currently ${imgs.length}).`);
    }
    const cv = cmp ? parseFloat(cmp) : null;
    submit("approved", {
      store_config: {
        mode: "manual",
        brand_name: brandName.trim(),
        logo_url: logo.trim(),
        selling_price: sp,
        compare_at_price: cv && cv > sp ? cv : null,
        design_preset: preset,
        color_mode: colorMode,
        primary_color: primary,
        accent_color: accent,
        font_pair: font,
        product_images: imgs,
      },
    });
  };

  return (
    <GateShell
      step="store_config_approval"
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
            <XCircle size={14} /> Back to Supplier
          </button>
          {mode === "auto" ? (
            <button
              type="button"
              disabled={busy}
              onClick={() => submit("approved", { store_config: { mode: "auto" } })}
              className="btn-blue !text-[12.5px]"
            >
              <CheckCircle2 size={14} /> Build Store Automatically
            </button>
          ) : (
            <button type="button" disabled={busy} onClick={submitManual} className="btn-blue !text-[12.5px]">
              <CheckCircle2 size={14} /> Build Store With Selections
            </button>
          )}
        </>
      }
    >
      <div className="space-y-4">
        {/* Segmented Mode Switch */}
        <div className="inline-flex rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-1">
          {(
            [
              { id: "auto", label: "1-Click Auto (UI/UX Pro Max)" },
              { id: "manual", label: "Manual Customization" },
            ] as const
          ).map((m) => (
            <button
              key={m.id}
              type="button"
              onClick={() => setMode(m.id)}
              className={`rounded-md px-3.5 py-1.5 text-[12.5px] font-medium transition-colors ${
                mode === m.id
                  ? "bg-[#0099ff] text-white"
                  : "text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]"
              }`}
            >
              {m.label}
            </button>
          ))}
        </div>

        {mode === "auto" ? (
          <div className={`${hitlCard} text-[13px] text-[var(--ink-secondary)]`}>
            UI/UX Pro Max will automatically select niche-matched typography, color palette, AIDA copywriting, and product gallery images based on your Market Research report.
          </div>
        ) : (
          <div className="overflow-hidden rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-elevated)]">
            {/* Sub-tabs */}
            <div role="tablist" className="flex border-b border-[var(--border-hairline)] px-3">
              {(
                [
                  { id: "brand", label: "01 Brand & Pricing" },
                  { id: "design", label: "02 Design System" },
                  { id: "gallery", label: `03 Gallery (${validImgCount}/4+)` },
                ] as const
              ).map((t) => (
                <button
                  key={t.id}
                  type="button"
                  role="tab"
                  aria-selected={activeTab === t.id}
                  onClick={() => setActiveTab(t.id)}
                  className={`px-3.5 py-2.5 text-[12.5px] font-medium transition-colors ${
                    activeTab === t.id
                      ? "text-[var(--ink-primary)]"
                      : "text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]"
                  }`}
                >
                  {t.label}
                </button>
              ))}
            </div>

            <div className="p-4">
              {activeTab === "brand" && (
                <div className="grid gap-3 md:grid-cols-2">
                  <div>
                    <label className={hitlLbl}>Brand name</label>
                    <input
                      className={hitlInp}
                      value={brandName}
                      onChange={(e) => setBrandName(e.target.value)}
                      placeholder="e.g. LumaHome Studio"
                    />
                  </div>
                  <div>
                    <label className={hitlLbl}>Logo URL (optional)</label>
                    <div className="flex gap-2">
                      <input
                        className={hitlInp}
                        value={logo}
                        onChange={(e) => setLogo(e.target.value)}
                        placeholder="https://... or upload"
                      />
                      <button
                        type="button"
                        className="btn-secondary !px-3"
                        onClick={() => logoRef.current?.click()}
                        disabled={uploading}
                        title="Upload logo"
                      >
                        <Upload size={13} />
                      </button>
                      <input
                        ref={logoRef}
                        type="file"
                        accept="image/*"
                        hidden
                        onChange={(e) => e.target.files?.[0] && upload(e.target.files[0], setLogo)}
                      />
                    </div>
                  </div>
                  <div>
                    <label className={hitlLbl}>Selling price (USD)</label>
                    <input
                      className={`${hitlInp} font-mono-code tabular-nums`}
                      type="number"
                      step="0.01"
                      value={price}
                      onChange={(e) => setPrice(e.target.value)}
                    />
                  </div>
                  <div>
                    <label className={hitlLbl}>Compare-at price (optional)</label>
                    <input
                      className={`${hitlInp} font-mono-code tabular-nums`}
                      type="number"
                      step="0.01"
                      value={cmp}
                      onChange={(e) => setCmp(e.target.value)}
                      placeholder="e.g. 59.99"
                    />
                  </div>
                </div>
              )}

              {activeTab === "design" && (
                <div className="grid gap-3 md:grid-cols-2">
                  <div>
                    <label className={hitlLbl}>Design preset</label>
                    <select
                      className={hitlInp}
                      value={preset}
                      onChange={(e) => {
                        setPreset(e.target.value);
                        const p = presets.find((x) => x.id === e.target.value);
                        if (p?.primary) setPrimary(p.primary);
                        if (p?.accent) setAccent(p.accent);
                        if (p?.font_pair) setFont(p.font_pair);
                      }}
                    >
                      {(presets.length ? presets : [{ id: "auto", name: "Auto" }]).map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name || p.id}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className={hitlLbl}>Font pair</label>
                    <select className={hitlInp} value={font} onChange={(e) => setFont(e.target.value)}>
                      {(fonts.length ? fonts : [{ id: "auto", label: "Auto" }]).map((f) => (
                        <option key={f.id} value={f.id}>
                          {f.label || f.id}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className={hitlLbl}>Color mode</label>
                    <select className={hitlInp} value={colorMode} onChange={(e) => setColorMode(e.target.value)}>
                      <option value="auto">Auto</option>
                      <option value="light">Light</option>
                      <option value="dark">Dark</option>
                    </select>
                  </div>
                  <div className="flex gap-3">
                    <div className="flex-1">
                      <label className={hitlLbl}>Primary ({primary})</label>
                      <input
                        type="color"
                        className="h-9 w-full cursor-pointer rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-0.5"
                        value={primary}
                        onChange={(e) => setPrimary(e.target.value)}
                      />
                    </div>
                    <div className="flex-1">
                      <label className={hitlLbl}>Accent ({accent})</label>
                      <input
                        type="color"
                        className="h-9 w-full cursor-pointer rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-0.5"
                        value={accent}
                        onChange={(e) => setAccent(e.target.value)}
                      />
                    </div>
                  </div>
                </div>
              )}

              {activeTab === "gallery" && (
                <div>
                  <label className={hitlLbl}>Product gallery images (minimum 4 required)</label>
                  <div className="space-y-2">
                    {images.map((src, i) => (
                      <div key={i} className="flex items-center gap-2">
                        <input
                          className={hitlInp}
                          value={src}
                          placeholder={`Image URL #${i + 1}`}
                          onChange={(e) =>
                            setImages((arr) => arr.map((v, j) => (j === i ? e.target.value : v)))
                          }
                        />
                        {src && (
                          // eslint-disable-next-line @next/next/no-img-element
                          <img
                            src={src}
                            alt=""
                            className="h-9 w-9 shrink-0 rounded-md border border-[var(--border-hairline)] object-cover"
                          />
                        )}
                      </div>
                    ))}
                  </div>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <button
                      type="button"
                      className="btn-secondary !min-h-[32px] !text-[12px]"
                      onClick={() => setImages((a) => [...a, ""])}
                    >
                      <Plus size={13} /> Add Row
                    </button>
                    <button
                      type="button"
                      className="btn-secondary !min-h-[32px] !text-[12px]"
                      disabled={uploading}
                      onClick={() => fileRef.current?.click()}
                    >
                      <Upload size={13} /> {uploading ? "Uploading..." : "Upload Image"}
                    </button>
                    <input
                      ref={fileRef}
                      type="file"
                      accept="image/*"
                      hidden
                      onChange={(e) =>
                        e.target.files?.[0] &&
                        upload(e.target.files[0], (url) =>
                          setImages((arr) => {
                            const idx = arr.findIndex((v) => !v.trim());
                            return idx >= 0 ? arr.map((v, j) => (j === idx ? url : v)) : [...arr, url];
                          }),
                        )
                      }
                    />
                  </div>
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </GateShell>
  );
}

/* ═══════════════════════ 04. Store Preview Gate ═══════════════════════ */
export function StorePreviewGate({ pending, fallbackMessage, busy, error, submit }: GateProps) {
  const store = pending?.store || {};
  const copy = store.copy || {};
  const bSku = store.binding_sku || pending?.product?.binding_sku || "";
  const liveUrl = store.store_url || (bSku ? `/store/${bSku}` : "");

  const [showIframe, setShowIframe] = useState(false);
  const wpPreview = withUid("/api/preview/wordpress");
  const wpDownload = withUid("/api/export/wordpress");
  const shopifyCsv = withUid("/api/export/shopify");
  const previewSrc = liveUrl || wpPreview;

  return (
    <GateShell
      step="store_approval"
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
            <XCircle size={14} /> Back to Store Config
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => submit("approved")}
            className="btn-blue !text-[12.5px]"
          >
            <CheckCircle2 size={14} /> Approve Store &amp; Save Winning Product
          </button>
        </>
      }
    >
      <div className="space-y-3">
        <div className={`${hitlCard} space-y-2.5`}>
          <div className="text-[15px] font-medium text-[var(--ink-primary)]">
            {copy.product_title || copy.headline || store.brand_name || "Generated DTC Storefront"}
          </div>
          {copy.subheadline && (
            <p className="text-[12.5px] text-[var(--ink-secondary)]">{copy.subheadline}</p>
          )}
          <div className="flex flex-wrap gap-2 pt-1">
            {liveUrl && (
              <a href={liveUrl} target="_blank" rel="noreferrer" className="btn-primary !min-h-[32px] !text-[12px]">
                <ExternalLink size={13} /> Open Live Store
              </a>
            )}
            <a href={wpPreview} target="_blank" rel="noreferrer" className="btn-secondary !min-h-[32px] !text-[12px]">
              <ExternalLink size={13} /> Preview WP Landing
            </a>
            <a href={wpDownload} className="btn-secondary !min-h-[32px] !text-[12px]">
              Download WP HTML
            </a>
            <a href={shopifyCsv} className="btn-secondary !min-h-[32px] !text-[12px]">
              Export Shopify CSV
            </a>
            <button
              type="button"
              onClick={() => setShowIframe((v) => !v)}
              className="btn-secondary !min-h-[32px] !text-[12px]"
            >
              <Eye size={13} /> {showIframe ? "Hide Inline Preview" : "Show Inline Preview"}
            </button>
          </div>
        </div>

        {showIframe && (
          <div className="overflow-hidden rounded-xl border border-[var(--border-hairline)] bg-white">
            <iframe src={previewSrc} title="Storefront Preview" className="h-[520px] w-full" />
          </div>
        )}
      </div>
    </GateShell>
  );
}

/* ═══════════════════════ 05. Stage 1 Decision Gate ═══════════════════════ */
export function StageOneGate({ pending, fallbackMessage, busy, error, submit }: GateProps) {
  const catalog: any[] = pending?.winning_catalog || [];
  const [picked, setPicked] = useState<string>(pending?.active_catalog_id || catalog[0]?.id || "");

  return (
    <GateShell
      step="stage_one_decision"
      backendMessage={pending?.message || fallbackMessage}
      error={error}
      footer={
        <>
          <button
            type="button"
            disabled={busy}
            onClick={() => submit("add_another_product")}
            className="btn-secondary !text-[12.5px]"
          >
            <Plus size={14} /> Add Another Product (Agent 01)
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => submit("approved", picked ? { selected_catalog_id: picked } : {})}
            className="btn-blue !text-[12.5px]"
          >
            <CheckCircle2 size={14} /> Continue to Stage 2 (Agents 4 &amp; 5)
          </button>
        </>
      }
    >
      <div className="grid gap-3 md:grid-cols-3">
        {catalog.map((item) => {
          const p = item.product || {};
          const active = picked === item.id;
          const bSku = item.binding_sku || item.store?.binding_sku || "";
          const storeHref =
            item.store?.store_url || (bSku ? `/store/${bSku}` : `/api/catalog/${item.id}/preview`);
          return (
            <div
              key={item.id}
              onClick={() => setPicked(item.id)}
              className={`${hitlCard} cursor-pointer ${
                active ? "!border-[#0099ff] ring-1 ring-[#0099ff]" : "hover:border-[var(--border-strong)]"
              }`}
            >
              {p.image_url && (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={p.image_url}
                  alt={p.name}
                  className="mb-2.5 h-28 w-full rounded-lg border border-[var(--border-hairline)] object-cover"
                />
              )}
              <div className="text-[13.5px] font-medium text-[var(--ink-primary)]">
                {p.name || item.brand_name || "Winning product"}
              </div>
              <div className="mt-0.5 text-[11.5px] text-[var(--ink-secondary)]">{item.brand_name}</div>
              <div className="mt-2 flex items-center justify-between font-mono-code text-[11.5px] tabular-nums">
                <span className="text-[var(--status-success-fg)]">
                  {fmtUsd(item.store_config?.selling_price ?? item.unit_economics?.selling_price)}
                </span>
                <a
                  href={storeHref}
                  target="_blank"
                  rel="noreferrer"
                  onClick={(e) => e.stopPropagation()}
                  className="inline-flex items-center gap-1 text-[var(--status-info-fg)] hover:underline"
                >
                  Open Store <ExternalLink size={11} />
                </a>
              </div>
            </div>
          );
        })}
      </div>
    </GateShell>
  );
}
