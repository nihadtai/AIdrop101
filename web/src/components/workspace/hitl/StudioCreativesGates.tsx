"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { CheckCircle2, Loader2, RefreshCw, Sparkles, Upload, XCircle } from "lucide-react";
import { apiJson, uploadFile } from "@/lib/pipelineApi";
import {
  AccordionSection,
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

type StudioTabId = "settings" | "avatar" | "broll" | "script";

/* ═══════════════════════ 06. 9:16 UGC Studio Gate ═══════════════════════ */
export function StudioGate({ pending, fallbackMessage, busy, error, setError, submit }: GateProps) {
  const prev = pending?.previous_config || {};
  const avatars: any[] = pending?.avatar_presets || [];
  const gallery: string[] = pending?.gallery_images || [];
  const product = pending?.product || {};
  const prevFeedback: string = pending?.creative_feedback || "";

  const [activeTab, setActiveTab] = useState<StudioTabId>("settings");
  const [lang, setLang] = useState(prev.ad_language || "en");
  const [tier, setTier] = useState(prev.quality_tier || "balanced");
  const [variants, setVariants] = useState(Number(prev.variant_count || 3));
  const [broll, setBroll] = useState(prev.broll_mode || "auto");
  const [avatarId, setAvatarId] = useState<string>(prev.avatar_id || "");
  const [customAvatar, setCustomAvatar] = useState<string>(prev.custom_avatar_url || "");
  const [videoUrl, setVideoUrl] = useState<string>(product.video_ad_url || "");
  const [script, setScript] = useState("");
  const [brollImgs, setBrollImgs] = useState<string[]>([]);
  const [preflight, setPreflight] = useState<any>(pending?.preflight_status || null);
  const [avatarList, setAvatarList] = useState<any[]>(avatars);
  const [genBusy, setGenBusy] = useState(false);
  const [gender, setGender] = useState("female");
  const fileRef = useRef<HTMLInputElement>(null);

  const q = useMemo(
    () =>
      new URLSearchParams({
        quality_tier: tier,
        variant_count: String(variants),
        has_supplier_video: String(!!videoUrl.trim()),
        broll_mode: broll,
        ad_language: lang,
        image_count: String(brollImgs.length || gallery.length || 3),
      }).toString(),
    [tier, variants, videoUrl, broll, lang, brollImgs.length, gallery.length],
  );

  useEffect(() => {
    let alive = true;
    const t = setTimeout(() => {
      apiJson(`/api/creative/preflight?${q}`)
        .then((d) => {
          if (!alive) return;
          setPreflight(d);
          if (Array.isArray(d.avatar_presets)) setAvatarList(d.avatar_presets);
        })
        .catch(() => null);
    }, 300);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [q]);

  const est = preflight?.estimate || {};
  const breakdown = est.breakdown || est;
  const total = est.estimated_cost_usd;

  const doUpload = async (f: File) => {
    setGenBusy(true);
    setError("");
    try {
      const r = await uploadFile("/api/creative/upload-avatar", f);
      setCustomAvatar(r.url);
      setAvatarId("");
    } catch (e: any) {
      setError(e.message);
    } finally {
      setGenBusy(false);
    }
  };

  const generateAvatar = async () => {
    setGenBusy(true);
    setError("");
    try {
      const r = await apiJson("/api/creative/generate-avatar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ gender, niche: product.category || "lifestyle" }),
      });
      setCustomAvatar(r.url);
      setAvatarId("");
    } catch (e: any) {
      setError(e.message);
    } finally {
      setGenBusy(false);
    }
  };

  const toggleImg = (u: string) =>
    setBrollImgs((a) => (a.includes(u) ? a.filter((x) => x !== u) : [...a, u]));

  const approve = () => {
    const x: Record<string, any> = {
      ad_language: lang,
      quality_tier: tier,
      variant_count: variants,
      broll_mode: broll,
    };
    if (avatarId) x.avatar_id = avatarId;
    if (customAvatar) x.custom_avatar_url = customAvatar;
    if (videoUrl.trim()) x.video_url_1 = videoUrl.trim();
    if (script.trim()) x.custom_script = script.trim();
    if (brollImgs.length) x.broll_image_urls = brollImgs;
    submit("approved", x);
  };

  const selectedAvatarName = customAvatar
    ? "Custom Avatar"
    : avatarList.find((a) => a.id === avatarId)?.name || "Auto";

  return (
    <GateShell
      step="video_source_approval"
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
            <XCircle size={14} /> Back to Stage 1 Catalog
          </button>
          <button type="button" disabled={busy} onClick={approve} className="btn-blue !text-[12.5px]">
            <CheckCircle2 size={14} /> Approve &amp; Start Production (Agents 4 &amp; 5)
          </button>
        </>
      }
    >
      <div className="space-y-4">
        {prevFeedback && (
          <div className="rounded-lg border border-amber-500/35 bg-amber-500/10 px-3.5 py-2.5 text-[12px] text-[var(--status-warn-fg)]">
            <b>Previous rejection feedback:</b> {prevFeedback}
          </div>
        )}

        {/* Tabbed Studio Configuration */}
        <div className="overflow-hidden rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-elevated)]">
          <div role="tablist" className="flex border-b border-[var(--border-hairline)] px-3">
            {(
              [
                { id: "settings", label: "01 Production Settings" },
                { id: "avatar", label: `02 Creator Avatar (${selectedAvatarName})` },
                { id: "broll", label: `03 B-Roll & Video (${brollImgs.length || "Auto"})` },
                { id: "script", label: "04 Custom Script" },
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
            {activeTab === "settings" && (
              <div className="grid gap-3 md:grid-cols-2">
                <div>
                  <label className={hitlLbl}>Ad language</label>
                  <select className={hitlInp} value={lang} onChange={(e) => setLang(e.target.value)}>
                    <option value="en">English (US/EU)</option>
                    <option value="az">Azərbaycan (Lokal DTC)</option>
                    <option value="de">Deutsch (DACH)</option>
                    <option value="fr">Français (EU)</option>
                  </select>
                </div>
                <div>
                  <label className={hitlLbl}>Quality tier</label>
                  <select className={hitlInp} value={tier} onChange={(e) => setTier(e.target.value)}>
                    <option value="economy">Economy (EL v3 + Kling Std + Seedance Lite)</option>
                    <option value="balanced">Balanced (EL v4 + OmniHuman + Seedance 1.5 Pro)</option>
                    <option value="cinema">Cinema Pro (EL v4 + OmniHuman + Seedance 2.0)</option>
                  </select>
                </div>
                <div>
                  <label className={hitlLbl}>A/B variants</label>
                  <select
                    className={hitlInp}
                    value={variants}
                    onChange={(e) => setVariants(Number(e.target.value))}
                  >
                    <option value={1}>1 Variant (Single Hero)</option>
                    <option value={3}>3 Variants (3 Hooks A/B Test)</option>
                  </select>
                </div>
                <div>
                  <label className={hitlLbl}>B-Roll mode</label>
                  <select className={hitlInp} value={broll} onChange={(e) => setBroll(e.target.value)}>
                    <option value="auto">Auto (Supplier MP4 if available, else AI 9:16)</option>
                    <option value="ai_i2v">Force 3x AI Image-to-Video B-Roll</option>
                    <option value="1688_clean">Supplier / 1688 MP4 Only ($0 B-Roll)</option>
                    <option value="studio_only">Ken Burns Static Studio ($0 B-Roll)</option>
                  </select>
                </div>
              </div>
            )}

            {activeTab === "avatar" && (
              <div className="space-y-3">
                <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
                  {avatarList.map((a) => {
                    const selected = avatarId === a.id && !customAvatar;
                    return (
                      <button
                        key={a.id}
                        type="button"
                        onClick={() => {
                          setAvatarId(a.id);
                          setCustomAvatar("");
                        }}
                        className={`rounded-lg border p-1.5 text-left text-[10.5px] transition-colors ${
                          selected
                            ? "border-[#0099ff] bg-[#0099ff]/10 ring-1 ring-[#0099ff]"
                            : "border-[var(--border-hairline)] bg-[var(--bg-surface)] hover:border-[var(--border-strong)]"
                        }`}
                      >
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img
                          src={a.avatar_url}
                          alt={a.name}
                          className="mb-1 aspect-[3/4] w-full rounded object-cover"
                        />
                        <div className="truncate font-medium text-[var(--ink-primary)]">{a.name}</div>
                        <div className="truncate text-[9.5px] text-[var(--ink-tertiary)]">{a.style}</div>
                      </button>
                    );
                  })}
                </div>

                <div className="flex flex-wrap items-center gap-2 border-t border-[var(--border-hairline)] pt-3">
                  <button
                    type="button"
                    className="btn-secondary !min-h-[32px] !text-[12px]"
                    disabled={genBusy}
                    onClick={() => fileRef.current?.click()}
                  >
                    <Upload size={13} /> Upload Portrait
                  </button>
                  <input
                    ref={fileRef}
                    type="file"
                    accept="image/*"
                    hidden
                    onChange={(e) => e.target.files?.[0] && doUpload(e.target.files[0])}
                  />
                  <select
                    className={`${hitlInp} !w-auto`}
                    value={gender}
                    onChange={(e) => setGender(e.target.value)}
                  >
                    <option value="female">Female Creator</option>
                    <option value="male">Male Creator</option>
                  </select>
                  <button
                    type="button"
                    className="btn-secondary !min-h-[32px] !text-[12px]"
                    disabled={genBusy}
                    onClick={generateAvatar}
                  >
                    {genBusy ? <Loader2 size={13} className="animate-spin" /> : <Sparkles size={13} />}{" "}
                    Generate 1-Click AI Avatar (~$0.04)
                  </button>
                  {customAvatar && (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={customAvatar}
                      alt="custom avatar"
                      className="h-11 w-8 rounded object-cover ring-2 ring-[#0099ff]"
                    />
                  )}
                </div>
              </div>
            )}

            {activeTab === "broll" && (
              <div className="space-y-3">
                {gallery.length > 0 && (
                  <div>
                    <label className={hitlLbl}>
                      B-Roll product images ({brollImgs.length ? `${brollImgs.length} selected` : "click to override default"})
                    </label>
                    <div className="flex flex-wrap gap-2">
                      {gallery.map((u) => (
                        <button
                          type="button"
                          key={u}
                          onClick={() => toggleImg(u)}
                          className={`overflow-hidden rounded-lg border transition-all ${
                            brollImgs.includes(u)
                              ? "border-[#0099ff] ring-2 ring-[#0099ff]"
                              : "border-[var(--border-hairline)] opacity-80 hover:opacity-100"
                          }`}
                        >
                          {/* eslint-disable-next-line @next/next/no-img-element */}
                          <img src={u} alt="" className="h-16 w-16 object-cover" />
                        </button>
                      ))}
                    </div>
                  </div>
                )}
                <div>
                  <label className={hitlLbl}>Supplier video URL (.mp4, optional — makes B-Roll $0)</label>
                  <input
                    className={hitlInp}
                    value={videoUrl}
                    onChange={(e) => setVideoUrl(e.target.value)}
                    placeholder="https://...mp4"
                  />
                </div>
              </div>
            )}

            {activeTab === "script" && (
              <div>
                <label className={hitlLbl}>Custom script / creative direction (optional)</label>
                <textarea
                  className={hitlInp}
                  rows={4}
                  value={script}
                  onChange={(e) => setScript(e.target.value)}
                  placeholder="Leave empty for AI Creative Director synchronized storyboard..."
                />
              </div>
            )}
          </div>
        </div>

        {/* Persistent Live Preflight Cost Summary */}
        <div className={hitlCard}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[12.5px] font-medium text-[var(--ink-primary)]">
              Real-Time Studio Preflight &amp; Unit Cost Breakdown
            </span>
            <span className="font-mono-code text-[13.5px] font-medium text-[var(--status-success-fg)] tabular-nums">
              Est. Total: {fmtUsd(total)}
            </span>
          </div>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 font-mono-code text-[11px] text-[var(--ink-secondary)] tabular-nums">
            <span>Voice: {fmtUsd(breakdown.elevenlabs_voice_timestamps_usd)}</span>
            <span>Hooks Lip-Sync: {fmtUsd(breakdown.fal_lipsync_hooks_usd)}</span>
            <span>CTA Outro: {fmtUsd(breakdown.fal_cta_outro_usd)}</span>
            <span>Shared B-Roll: {fmtUsd(breakdown.fal_shared_ai_broll_usd)}</span>
            <span>Keyframes: {fmtUsd(breakdown.fal_scene_gen_usd)}</span>
            <span>Retry Cap: {fmtUsd(est.retry_fal_budget_cap_usd)}</span>
            {preflight?.fal && (
              <span className={preflight.fal.ok ? "text-[var(--status-success-fg)]" : "text-[var(--status-danger-fg)]"}>
                Fal.ai: {preflight.fal.ok ? "Ready" : "Missing Key"}
              </span>
            )}
            {preflight?.elevenlabs && (
              <span
                className={
                  preflight.elevenlabs.ok ? "text-[var(--status-success-fg)]" : "text-[var(--status-danger-fg)]"
                }
              >
                ElevenLabs: {preflight.elevenlabs.ok ? "Ready" : "Check Quota"}
              </span>
            )}
          </div>
          {Array.isArray(preflight?.errors) &&
            preflight.errors.map((w: string, i: number) => (
              <div key={i} className="mt-1.5 text-[11.5px] text-[var(--status-warn-fg)]">
                Warning: {w}
              </div>
            ))}
        </div>
      </div>
    </GateShell>
  );
}

/* ═══════════════════════ 07. Creatives Review Gate ═══════════════════════ */
export function CreativesGate({
  pending,
  fallbackMessage,
  busy,
  error,
  setError,
  submit,
  onDone,
}: GateProps & { onDone: () => void | Promise<void> }) {
  const [creatives, setCreatives] = useState<any[]>(pending?.creatives || []);
  const [retrying, setRetrying] = useState<number | null>(null);
  const [feedback, setFeedback] = useState("");

  useEffect(() => setCreatives(pending?.creatives || []), [pending?.creatives]);

  const assets = pending?.creative_assets || {};
  const staticAds: any[] = assets.static_ads || [];
  const plan: any[] = pending?.content_plan || [];
  const runUid = assets.run_uid;

  const retry = async (c: any, idx: number) => {
    const rUid = c.run_uid || runUid;
    if (!rUid) return;
    setRetrying(idx);
    setError("");
    try {
      const r = await apiJson("/api/creative/retry-variant", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ run_uid: rUid, variant_index: c.variant_index ?? idx }),
      });
      setCreatives((arr) => arr.map((v, i) => (i === idx ? r.variant : v)));
      await onDone();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setRetrying(null);
    }
  };

  return (
    <GateShell
      step="creatives_approval"
      backendMessage={pending?.message || fallbackMessage}
      error={error}
      footer={
        <>
          <button
            type="button"
            disabled={busy}
            onClick={() => submit("rejected", feedback.trim() ? { feedback: feedback.trim() } : {})}
            className="btn-secondary !border-red-500/35 !text-[12.5px] !text-[var(--status-danger-fg)]"
          >
            <XCircle size={14} /> Reject &amp; Reconfigure Studio
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => submit("approved")}
            className="btn-blue !text-[12.5px]"
          >
            <CheckCircle2 size={14} /> Approve &amp; Launch Meta Media Buyer (Agent 06)
          </button>
        </>
      }
    >
      <div className="space-y-4">
        <div className="grid gap-4 md:grid-cols-3">
          {creatives.map((c, idx) => {
            const failed = c.status === "failed" || !c.video_url;
            const durVal = c.qa_gate?.duration || c.duration_sec;
            return (
              <div
                key={idx}
                className={`${hitlCard} ${failed ? "!border-red-500/45" : ""}`}
              >
                <div className="mb-1.5 flex items-center justify-between gap-2">
                  <span className="text-[12.5px] font-medium text-[var(--ink-primary)]">
                    {c.hook_label || c.hook_type || `Variant #${idx + 1}`}
                  </span>
                  <span className="font-mono-code text-[10.5px] text-[var(--ink-secondary)] tabular-nums">
                    {String(c.language || c.ad_language || "en").toUpperCase()} ·{" "}
                    {String(c.quality_tier || "balanced")}
                    {durVal ? ` · ${Number(durVal).toFixed(1)}s` : ""}
                  </span>
                </div>
                <p className="mb-2.5 text-[11.5px] italic text-[var(--ink-secondary)]">
                  &ldquo;{c.hook_text}&rdquo;
                </p>
                {failed ? (
                  <div className="space-y-2.5">
                    <div className="rounded-lg border border-dashed border-red-500/40 bg-red-500/5 p-2.5 text-[11.5px] text-[var(--status-danger-fg)]">
                      {c.error || "Video generation failed"}
                    </div>
                    {c.retryable !== false && (c.run_uid || runUid) && (
                      <button
                        type="button"
                        disabled={retrying === idx}
                        onClick={() => retry(c, idx)}
                        className="btn-secondary w-full !min-h-[34px] !text-[12px]"
                      >
                        {retrying === idx ? (
                          <Loader2 size={13} className="animate-spin" />
                        ) : (
                          <RefreshCw size={13} />
                        )}{" "}
                        Retry Variant (Cached $0 B-Roll)
                      </button>
                    )}
                  </div>
                ) : (
                  <>
                    <video
                      controls
                      playsInline
                      src={c.video_url}
                      className="max-h-[380px] w-full rounded-lg border border-[var(--border-hairline)] bg-black"
                    />
                    <div className="mt-2 flex items-center justify-between text-[11.5px]">
                      <span className="text-[var(--ink-secondary)]">{c.avatar_name || "UGC Creator"}</span>
                      <a href={c.video_url} download className="text-[var(--status-info-fg)] hover:underline">
                        Download MP4
                      </a>
                    </div>
                  </>
                )}
              </div>
            );
          })}
        </div>

        {staticAds.length > 0 && (
          <AccordionSection title="Static Ad Banners" badge={`${staticAds.length} assets`} defaultOpen>
            <div className="flex flex-wrap gap-3">
              {staticAds.map((ad, i) => (
                <a
                  key={i}
                  href={ad.image_url}
                  download={`static_ad_${ad.format || i + 1}.png`}
                  target="_blank"
                  rel="noreferrer"
                  className="overflow-hidden rounded-lg border border-[var(--border-hairline)]"
                >
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={ad.image_url} alt={ad.format || "ad"} className="h-32 object-cover" />
                </a>
              ))}
            </div>
          </AccordionSection>
        )}

        {plan.length > 0 && (
          <AccordionSection title="Agent 05 Social Media Content Plan" badge={`${plan.length} days`}>
            <ul className="space-y-1.5 text-[12px] text-[var(--ink-secondary)]">
              {plan.map((d, i) => (
                <li key={i}>
                  <b className="text-[var(--ink-primary)]">Day {d.day ?? i + 1}:</b>{" "}
                  {d.caption || d.title || d.hook || JSON.stringify(d).slice(0, 140)}
                </li>
              ))}
            </ul>
          </AccordionSection>
        )}

        <div>
          <label className={hitlLbl}>Rejection feedback (optional — sent back to Studio AI Director)</label>
          <textarea
            className={hitlInp}
            rows={2}
            value={feedback}
            onChange={(e) => setFeedback(e.target.value)}
            placeholder="e.g. Change hook pacing, switch creator avatar, emphasize discount..."
          />
        </div>
      </div>
    </GateShell>
  );
}
