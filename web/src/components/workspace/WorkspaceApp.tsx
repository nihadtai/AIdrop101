"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  BarChart3,
  Box,
  CheckCircle2,
  ExternalLink,
  Film,
  KeyRound,
  Loader2,
  LogOut,
  Mail,
  Moon,
  Play,
  Radar,
  RefreshCw,
  Share2,
  Square,
  Store,
  Sun,
  Terminal,
  Upload,
} from "lucide-react";
import { BrandMark } from "@/components/framer/BrandMark";
import { AuthModal } from "@/components/framer/AuthModal";
import { BRAND_CONFIG } from "@/config/brand-assets";
import { apiFetch, apiJson, uploadFile, withUid } from "@/lib/pipelineApi";
import { ApprovalPanel } from "@/components/workspace/ApprovalPanel";
import { PipelineResultsPanel } from "@/components/workspace/PipelineResultsPanel";
import { SourcingModule } from "@/components/workspace/SourcingModule";

type TabId =
  | "pipeline"
  | "radar"
  | "sourcing"
  | "store"
  | "ugc"
  | "social"
  | "ads"
  | "settings";

interface LogEntry {
  timestamp: string;
  message: string;
  level: string;
}

interface WorkspaceOverview {
  authenticated?: boolean;
  workspace_id: string;
  name: string;
  slug: string;
  plan: { tier: string; name: string; billing_cycle: string; price_monthly: number };
  quotas: {
    pipelines: { used: number; limit: number };
    videos: { used: number; limit: number };
    stores: { used: number; limit: number };
    radar_scans: { used: number; limit: number };
  };
}

const NAV_ITEMS: { id: TabId; label: string; icon: typeof Activity }[] = [
  { id: "pipeline", label: "Pipeline & HITL", icon: Activity },
  { id: "radar", label: "Trend Radar", icon: Radar },
  { id: "sourcing", label: "Sourcing & 3PL", icon: Box },
  { id: "store", label: "Store & Catalog", icon: Store },
  { id: "ugc", label: "9:16 UGC Studio", icon: Film },
  { id: "social", label: "Social & Postiz", icon: Share2 },
  { id: "ads", label: "Meta Ads & ROAS", icon: BarChart3 },
  { id: "settings", label: "Settings & Keys", icon: KeyRound },
];

const MODELS = [
  { id: "gemini-3.5-flash-lite", label: "gemini-3.5-flash-lite (Fast & Stable)" },
  { id: "gemini-3.5-flash", label: "gemini-3.5-flash" },
  { id: "gemini-3.8-flash", label: "gemini-3.8-flash" },
];

const CATEGORIES = [
  "all",
  "electronics",
  "home",
  "beauty",
  "fashion",
  "kitchen",
  "fitness",
  "kids",
  "pet",
  "automotive",
  "outdoor",
];

const MARKETS = ["US", "UK", "DE", "CA", "AU", "AZ"];

const inp =
  "w-full rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] px-3 py-2 text-[13px] text-[var(--ink-primary)]";
const lbl = "mb-1 block text-[11px] text-[var(--ink-secondary)]";
const usd = (n: any) => (n == null || n === "" || isNaN(Number(n)) ? "—" : `$${Number(n).toFixed(2)}`);

export function WorkspaceApp() {
  const searchParams = useSearchParams();
  const initialNiche = searchParams.get("niche") || "";

  const [tab, setTab] = useState<TabId>("pipeline");
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const [authOpen, setAuthOpen] = useState(false);

  // Workspace / Auth state
  const [workspace, setWorkspace] = useState<WorkspaceOverview | null>(null);

  // Pipeline state
  const [model, setModel] = useState("gemini-3.5-flash-lite");
  const [category, setCategory] = useState("all");
  const [market, setMarket] = useState("US");
  const [autoApprove, setAutoApprove] = useState(false);
  const [pipelineStatus, setPipelineStatus] = useState<any>({
    status: "idle",
    is_running: false,
    logs: [],
  });
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [sseConnected, setSseConnected] = useState(false);
  const [pipelineResults, setPipelineResults] = useState<any>(null);
  const logContainerRef = useRef<HTMLDivElement>(null);

  // Radar state
  const [radarData, setRadarData] = useState<any>(null);
  const [radarSource, setRadarSource] = useState<"all" | "shopify" | "amazon">("all");
  const [radarLoading, setRadarLoading] = useState(false);
  const [radarSubs, setRadarSubs] = useState<any>(null);
  const [digestEmail, setDigestEmail] = useState("");
  const [digestMsg, setDigestMsg] = useState("");

  // Store & Catalog state
  const [catalog, setCatalog] = useState<any[]>([]);

  // UGC Studio Explorer state
  const [ugcLang, setUgcLang] = useState("en");
  const [ugcTier, setUgcTier] = useState("balanced");
  const [ugcVariants, setUgcVariants] = useState(3);
  const [ugcBroll, setUgcBroll] = useState("auto");
  const [preflight, setPreflight] = useState<any>(null);
  const [ugcCustomAvatar, setUgcCustomAvatar] = useState("");
  const [ugcGender, setUgcGender] = useState("female");
  const [ugcBusy, setUgcBusy] = useState(false);
  const [ugcMsg, setUgcMsg] = useState("");
  const ugcFileRef = useRef<HTMLInputElement>(null);

  // Social & Postiz state
  const [postizStatus, setPostizStatus] = useState<any>(null);
  const [postizUrl, setPostizUrl] = useState("http://localhost:5000");
  const [postizKey, setPostizKey] = useState("");
  const [chProvider, setChProvider] = useState("tiktok");
  const [chHandle, setChHandle] = useState("@mybrand");
  const [smmProduct, setSmmProduct] = useState("");
  const [smmDesc, setSmmDesc] = useState("");
  const [smmBusy, setSmmBusy] = useState(false);
  const [smmMsg, setSmmMsg] = useState("");

  // Settings / Integrations state
  const [integrations, setIntegrations] = useState<any[]>([]);
  const [keyDrafts, setKeyDrafts] = useState<Record<string, string>>({});
  const [saveMsg, setSaveMsg] = useState("");
  const [testMsg, setTestMsg] = useState("");

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    return () => document.documentElement.removeAttribute("data-theme");
  }, [theme]);

  const fetchOverview = useCallback(async () => {
    try {
      const res = await fetch("/api/workspace/overview", { credentials: "include" });
      if (res.ok) setWorkspace(await res.json());
    } catch {
      // standby
    }
  }, []);

  const fetchPipelineStatus = useCallback(async () => {
    try {
      const res = await apiFetch("/api/pipeline/status", { credentials: "include" });
      if (res.ok) {
        const data = await res.json();
        setPipelineStatus(data);
        if (Array.isArray(data.logs) && data.logs.length > 0) {
          setLogs((prev) => {
            if (
              prev.length === data.logs.length &&
              prev[prev.length - 1]?.message === data.logs[data.logs.length - 1]?.message &&
              prev[prev.length - 1]?.timestamp === data.logs[data.logs.length - 1]?.timestamp
            ) {
              return prev;
            }
            return data.logs;
          });
        }
      }
      const rRes = await apiFetch("/api/pipeline/results", { credentials: "include" });
      if (rRes.ok) setPipelineResults(await rRes.json());
    } catch {
      // standby
    }
  }, []);

  const fetchCatalog = useCallback(async () => {
    const r = await apiFetch("/api/catalog").catch(() => null);
    if (r?.ok) {
      const d = await r.json();
      setCatalog(d?.items || d?.products || (Array.isArray(d) ? d : []));
    }
  }, []);

  const fetchSettingsIntegrations = useCallback(async () => {
    const r = await apiFetch("/api/settings/integrations").catch(() => null);
    if (r?.ok) {
      const d = await r.json();
      if (Array.isArray(d?.items)) {
        setIntegrations(d.items);
        return;
      }
    }
    const w = await fetch("/api/workspace/integrations", { credentials: "include" }).catch(() => null);
    if (w?.ok) {
      const wd = await w.json();
      setIntegrations(wd?.integrations || []);
    }
  }, []);

  useEffect(() => {
    fetchOverview();
    fetchPipelineStatus();
    const timer = setInterval(fetchPipelineStatus, 3500);
    return () => clearInterval(timer);
  }, [fetchOverview, fetchPipelineStatus]);

  // Live SSE log stream
  useEffect(() => {
    let es: EventSource | null = null;
    try {
      es = new EventSource(withUid("/api/pipeline/logs"));
      es.onopen = () => setSseConnected(true);
      es.onerror = () => setSseConnected(false);
      es.onmessage = (ev) => {
        try {
          const entry = JSON.parse(ev.data);
          if (entry && entry.message) {
            setLogs((prev) => [...prev.slice(-180), entry]);
          }
        } catch {
          // keepalive
        }
      };
    } catch {
      setSseConnected(false);
    }
    return () => es?.close();
  }, []);

  useEffect(() => {
    const el = logContainerRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [logs.length]);

  // Load module data on tab switch
  useEffect(() => {
    if (tab === "radar") {
      setRadarLoading(true);
      Promise.all([
        apiFetch("/api/radar/unified").then((r) => (r.ok ? r.json() : null)),
        apiFetch("/api/radar/subscribers").then((r) => (r.ok ? r.json() : null)),
      ])
        .then(([u, s]) => {
          if (u) setRadarData(u);
          if (s) setRadarSubs(s);
        })
        .catch(() => null)
        .finally(() => setRadarLoading(false));
    } else if (tab === "store") {
      fetchCatalog();
    } else if (tab === "social") {
      apiFetch("/api/social/postiz/status")
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          setPostizStatus(d);
          if (d?.api_url) setPostizUrl(d.api_url);
        })
        .catch(() => null);
    } else if (tab === "settings") {
      fetchSettingsIntegrations();
    }
  }, [tab, fetchCatalog, fetchSettingsIntegrations]);

  // Live UGC Studio preflight refresh
  useEffect(() => {
    if (tab !== "ugc") return;
    const qs = new URLSearchParams({
      quality_tier: ugcTier,
      variant_count: String(ugcVariants),
      broll_mode: ugcBroll,
      ad_language: ugcLang,
    }).toString();
    apiFetch(`/api/creative/preflight?${qs}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => d && setPreflight(d))
      .catch(() => null);
  }, [tab, ugcLang, ugcTier, ugcVariants, ugcBroll]);

  // Merged live results from `/api/pipeline/results` and `/api/pipeline/status`
  const liveResults = useMemo(() => {
    const r = pipelineResults && Object.keys(pipelineResults).length > 0
      ? pipelineResults
      : pipelineStatus?.results || {};
    return r;
  }, [pipelineResults, pipelineStatus]);

  const liveCreatives: any[] = useMemo(() => {
    const c =
      liveResults?.creative ||
      liveResults?.creatives ||
      liveResults?.creative_assets?.ad_scripts ||
      pipelineStatus?.pending_approval?.creatives;
    return Array.isArray(c) ? c : [];
  }, [liveResults, pipelineStatus]);

  const liveStaticAds: any[] = useMemo(() => {
    const s =
      liveResults?.creative_assets?.static_ads ||
      pipelineStatus?.pending_approval?.creative_assets?.static_ads;
    return Array.isArray(s) ? s : [];
  }, [liveResults, pipelineStatus]);

  const radarItems: any[] = useMemo(() => {
    if (!radarData) return [];
    return (
      radarData.signals ||
      radarData.cross_matches ||
      radarData.converging_products ||
      radarData.products ||
      []
    );
  }, [radarData]);

  // Handlers
  const handleStartPipeline = async () => {
    try {
      await apiFetch("/api/pipeline/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          model,
          category,
          target_country: market,
          auto_approve: autoApprove,
        }),
      });
      await fetchPipelineStatus();
    } catch {
      // ignore
    }
  };

  const handleAbortPipeline = async () => {
    await apiFetch("/api/pipeline/abort", { method: "POST" }).catch(() => null);
    await fetchPipelineStatus();
  };

  const handleResetPipeline = async () => {
    await apiFetch("/api/pipeline/reset", { method: "POST" }).catch(() => null);
    setLogs([]);
    setPipelineResults(null);
    await fetchPipelineStatus();
  };

  // Radar handlers
  const handleTriggerRadarScan = async () => {
    setRadarLoading(true);
    try {
      await apiFetch("/api/radar/scan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ source: radarSource, top_n: 20 }),
      });
      const r = await apiFetch("/api/radar/unified");
      if (r.ok) setRadarData(await r.json());
    } finally {
      setRadarLoading(false);
    }
  };

  const handleSubscribeDigest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!digestEmail) return;
    const res = await apiFetch("/api/radar/subscribe", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: digestEmail, category }),
    }).catch(() => null);
    setDigestMsg(res?.ok ? "Subscribed to daily 09:00 Trend Radar digest." : "Subscription failed.");
    const s = await apiFetch("/api/radar/subscribers").catch(() => null);
    if (s?.ok) setRadarSubs(await s.json());
  };

  const handleSendInstantRadarEmail = async () => {
    if (!digestEmail) {
      setDigestMsg("Enter an email address first.");
      return;
    }
    try {
      const r = await apiJson("/api/radar/send-email", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: digestEmail }),
      });
      setDigestMsg(r.message || "Trend Radar report dispatched.");
    } catch (e: any) {
      setDigestMsg(e.message);
    }
  };

  const handleUnsubscribeRadar = async () => {
    if (!digestEmail) return;
    await apiFetch("/api/radar/unsubscribe", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: digestEmail }),
    }).catch(() => null);
    setDigestMsg("Unsubscribed email from daily digest.");
    const s = await apiFetch("/api/radar/subscribers").catch(() => null);
    if (s?.ok) setRadarSubs(await s.json());
  };

  // UGC Studio standalone helpers
  const handleUgcUploadAvatar = async (file: File) => {
    setUgcBusy(true);
    setUgcMsg("");
    try {
      const r = await uploadFile("/api/creative/upload-avatar", file);
      setUgcCustomAvatar(r.url);
      setUgcMsg(`Uploaded custom avatar: ${r.url}`);
    } catch (e: any) {
      setUgcMsg(e.message);
    } finally {
      setUgcBusy(false);
    }
  };

  const handleUgcGenerateAvatar = async () => {
    setUgcBusy(true);
    setUgcMsg("");
    try {
      const r = await apiJson("/api/creative/generate-avatar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ gender: ugcGender, niche: category === "all" ? "lifestyle" : category }),
      });
      setUgcCustomAvatar(r.url);
      setUgcMsg(`Generated hyper-realistic AI creator (${usd(r.cost_usd)}).`);
    } catch (e: any) {
      setUgcMsg(e.message);
    } finally {
      setUgcBusy(false);
    }
  };

  // Social & Postiz handlers
  const handleGenerateSocialOnDemand = async () => {
    setSmmBusy(true);
    setSmmMsg("");
    try {
      await apiJson("/api/social/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          product_name: smmProduct.trim() || undefined,
          description: smmDesc.trim() || undefined,
          model,
        }),
      });
      setSmmMsg("Agent 05 generated brand identity & 7-day social plan.");
      await fetchPipelineStatus();
    } catch (e: any) {
      setSmmMsg(e.message);
    } finally {
      setSmmBusy(false);
    }
  };

  const handleSavePostizConfig = async () => {
    try {
      const r = await apiJson("/api/social/postiz/config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ api_url: postizUrl, api_key: postizKey }),
      });
      setSmmMsg(`Postiz config updated (${r.api_url}).`);
      const s = await apiFetch("/api/social/postiz/status").then((x) => (x.ok ? x.json() : null));
      if (s) setPostizStatus(s);
    } catch (e: any) {
      setSmmMsg(e.message);
    }
  };

  const handleAutoPostizKey = async () => {
    try {
      const r = await apiJson("/api/social/postiz/auto-key", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ api_url: postizUrl }),
      });
      setSmmMsg(r.message || "Auto-provisioned Postiz API key.");
      if (r.status) setPostizStatus(r.status);
    } catch (e: any) {
      setSmmMsg(e.message);
    }
  };

  const handleConnectChannel = async () => {
    try {
      const r = await apiJson("/api/social/postiz/connect-channel", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ provider: chProvider, account_handle: chHandle }),
      });
      setSmmMsg(r.message || "Channel connected.");
      if (r.status) setPostizStatus(r.status);
    } catch (e: any) {
      setSmmMsg(e.message);
    }
  };

  const handleDisconnectChannel = async (channelId: string) => {
    try {
      const r = await apiJson("/api/social/postiz/disconnect-channel", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ channel_id: channelId }),
      });
      if (r.status) setPostizStatus(r.status);
    } catch (e: any) {
      setSmmMsg(e.message);
    }
  };

  const handleSchedulePostiz = async () => {
    setSmmBusy(true);
    try {
      const r = await apiJson("/api/social/postiz/schedule", { method: "POST" });
      setSmmMsg(r.message || "Scheduled 7-day plan to Postiz.");
    } catch (e: any) {
      setSmmMsg(e.message);
    } finally {
      setSmmBusy(false);
    }
  };

  // Settings handlers
  const handleSaveIntegrations = async () => {
    setSaveMsg("");
    try {
      const r = await apiJson("/api/settings/integrations/save", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ updates: keyDrafts }),
      });
      if (workspace?.authenticated) {
        await fetch("/api/workspace/integrations", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          credentials: "include",
          body: JSON.stringify({ keys: keyDrafts }),
        }).catch(() => null);
      }
      setSaveMsg(r.message || "API keys saved and applied live.");
      setKeyDrafts({});
      await fetchSettingsIntegrations();
    } catch (e: any) {
      setSaveMsg(e.message);
    }
  };

  const handleTestProvider = async (provider: string) => {
    setTestMsg(`Testing ${provider}...`);
    try {
      const r = await apiJson("/api/settings/integrations/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ provider }),
      });
      setTestMsg(`${r.ok ? "✓" : "⚠"} [${provider.toUpperCase()}] ${r.message}`);
    } catch (e: any) {
      setTestMsg(e.message);
    }
  };

  const handleLogout = async () => {
    await fetch("/api/auth/logout", { method: "POST", credentials: "include" }).catch(() => null);
    await fetchOverview();
  };

  const stages = [
    { key: "research", label: "01 Research" },
    { key: "sourcing", label: "02 1688 & 3PL" },
    { key: "store", label: "03 Storefront" },
    { key: "creative", label: "04 9:16 UGC" },
    { key: "social", label: "05 Postiz SMM" },
    { key: "ads", label: "06 Meta Ads" },
  ];

  const curStage = (pipelineStatus?.current_stage || "").toLowerCase();
  const curPhase = (pipelineStatus?.current_phase || "").toLowerCase();

  const socialPlan: any[] =
    liveResults?.content_plan || liveResults?.social_media?.content_plan || [];
  const socialBrand = liveResults?.brand || liveResults?.social_media?.brand;
  const adsData = liveResults?.ads || liveResults?.ad_campaigns || liveResults?.media_buyer;

  return (
    <div className="flex min-h-screen bg-[var(--bg-canvas)] text-[var(--ink-primary)]">
      {/* Sidebar */}
      <aside className="hidden w-[260px] shrink-0 flex-col justify-between border-r border-[var(--border-hairline)] bg-[var(--bg-surface)] md:flex">
        <div>
          <div className="flex h-14 items-center justify-between border-b border-[var(--border-hairline)] px-4">
            <Link href="/" className="flex items-center gap-2 text-[14px] font-medium tracking-tight">
              <BrandMark size={17} />
              <span>{BRAND_CONFIG.name}</span>
            </Link>
            <span className="rounded border border-[var(--border-hairline)] px-1.5 py-0.5 font-mono-code text-[10px] text-[var(--ink-secondary)]">
              {workspace?.plan?.name || "Free Trial"}
            </span>
          </div>

          <nav className="space-y-0.5 p-2.5" aria-label="Workspace sections">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const active = tab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setTab(item.id)}
                  className={`flex h-[34px] w-full items-center gap-2.5 rounded-lg px-2.5 text-[13px] transition-colors ${
                    active
                      ? "bg-[#0099ff]/15 font-medium text-[#0099ff]"
                      : "text-[var(--ink-secondary)] hover:bg-[var(--bg-subtle)] hover:text-[var(--ink-primary)]"
                  }`}
                >
                  <Icon size={16} strokeWidth={1.5} />
                  <span>{item.label}</span>
                </button>
              );
            })}
          </nav>
        </div>

        {/* Quota Footer */}
        <div className="border-t border-[var(--border-hairline)] p-3.5 text-[12px]">
          <div className="flex items-center justify-between text-[var(--ink-secondary)]">
            <span>Workspace</span>
            <span className="truncate font-mono-code text-[11px] text-[var(--ink-primary)]">
              {workspace?.slug || "local-workspace"}
            </span>
          </div>
          <div className="mt-3 space-y-2 tabular-nums">
            <div>
              <div className="flex justify-between text-[11px] text-[var(--ink-secondary)]">
                <span>AI Pipelines</span>
                <span>
                  {workspace?.quotas?.pipelines?.used ?? 0} / {workspace?.quotas?.pipelines?.limit ?? 3}
                </span>
              </div>
              <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-[var(--bg-elevated)]">
                <div
                  className="h-full bg-[#0099ff]"
                  style={{
                    width: `${Math.min(
                      100,
                      ((workspace?.quotas?.pipelines?.used ?? 0) /
                        Math.max(1, workspace?.quotas?.pipelines?.limit ?? 3)) *
                        100,
                    )}%`,
                  }}
                />
              </div>
            </div>
            <div>
              <div className="flex justify-between text-[11px] text-[var(--ink-secondary)]">
                <span>9:16 UGC Renders</span>
                <span>
                  {workspace?.quotas?.videos?.used ?? 0} / {workspace?.quotas?.videos?.limit ?? 3}
                </span>
              </div>
              <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-[var(--bg-elevated)]">
                <div
                  className="h-full bg-emerald-500"
                  style={{
                    width: `${Math.min(
                      100,
                      ((workspace?.quotas?.videos?.used ?? 0) /
                        Math.max(1, workspace?.quotas?.videos?.limit ?? 3)) *
                        100,
                    )}%`,
                  }}
                />
              </div>
            </div>
          </div>

          <div className="mt-3.5 flex gap-2">
            {workspace?.authenticated ? (
              <button
                type="button"
                onClick={handleLogout}
                className="flex flex-1 items-center justify-center gap-1.5 rounded-lg border border-[var(--border-hairline)] py-1.5 text-[12px] text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]"
              >
                <LogOut size={13} /> Sign out
              </button>
            ) : (
              <button
                type="button"
                onClick={() => setAuthOpen(true)}
                className="btn-blue w-full !min-h-[30px] !py-1 !text-[12px]"
              >
                Sign in / Free Trial
              </button>
            )}
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 items-center justify-between border-b border-[var(--border-hairline)] bg-[var(--bg-surface)] px-5">
          <div className="flex items-center gap-3">
            <h1 className="text-[14px] font-medium tracking-tight">
              {NAV_ITEMS.find((n) => n.id === tab)?.label}
            </h1>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border-hairline)] px-2.5 py-0.5 font-mono-code text-[11px] text-[var(--ink-secondary)]">
              <span className={`h-1.5 w-1.5 rounded-full ${sseConnected ? "bg-emerald-400" : "bg-amber-400"}`} />
              {sseConnected ? "SSE Live" : "Standby"}
            </span>
            {pipelineStatus?.status === "pending_approval" && tab !== "pipeline" && (
              <button
                type="button"
                onClick={() => setTab("pipeline")}
                className="rounded-full bg-[#0099ff]/20 px-2.5 py-0.5 text-[11px] font-medium text-[#66c2ff]"
              >
                Gate Waiting → Open Pipeline
              </button>
            )}
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
              aria-label="Toggle light/dark theme"
              className="flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--border-hairline)] text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]"
            >
              {theme === "dark" ? <Sun size={15} /> : <Moon size={15} />}
            </button>
            <Link href="/pricing" className="btn-secondary !min-h-[32px] !px-3 !text-[12px]">
              Upgrade Plan
            </Link>
          </div>
        </header>

        {/* Mobile Tab Strip */}
        <div role="tablist" className="flex overflow-x-auto border-b border-[var(--border-hairline)] bg-[var(--bg-surface)] px-3 md:hidden">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={tab === item.id}
              onClick={() => setTab(item.id)}
              className={`shrink-0 px-3 py-2.5 text-[12px] ${
                tab === item.id ? "font-medium text-[#0099ff]" : "text-[var(--ink-secondary)]"
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>

        <main className="flex-1 overflow-y-auto p-5">
          {/* ═══════════════════ 1. PIPELINE & HITL ═══════════════════ */}
          {tab === "pipeline" && (
            <div className="mx-auto max-w-[1100px] space-y-5">
              <div className="grid gap-3 rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-5 md:grid-cols-12">
                <div className="md:col-span-3">
                  <label className={lbl}>Gemini Model</label>
                  <select value={model} onChange={(e) => setModel(e.target.value)} className={inp}>
                    {MODELS.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="md:col-span-2">
                  <label className={lbl}>Category</label>
                  <select value={category} onChange={(e) => setCategory(e.target.value)} className={inp}>
                    {CATEGORIES.map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="md:col-span-2">
                  <label className={lbl}>Target Market</label>
                  <select value={market} onChange={(e) => setMarket(e.target.value)} className={inp}>
                    {MARKETS.map((m) => (
                      <option key={m} value={m}>
                        {m}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="flex items-end md:col-span-2">
                  <label className="flex w-full cursor-pointer items-center gap-2 rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] px-3 py-2 text-[12px]">
                    <input
                      type="checkbox"
                      checked={autoApprove}
                      onChange={(e) => setAutoApprove(e.target.checked)}
                      className="accent-[#0099ff]"
                    />
                    <span>Autopilot</span>
                  </label>
                </div>
                <div className="flex items-end justify-end gap-2 md:col-span-3">
                  <button
                    type="button"
                    onClick={handleStartPipeline}
                    disabled={pipelineStatus?.is_running}
                    className="btn-blue"
                  >
                    <Play size={13} />
                    {pipelineStatus?.is_running ? "Running..." : "Start 6-Agent Run"}
                  </button>
                  <button
                    type="button"
                    onClick={handleAbortPipeline}
                    className="btn-secondary !px-3"
                    title="Abort run"
                  >
                    <Square size={13} />
                  </button>
                  <button
                    type="button"
                    onClick={handleResetPipeline}
                    className="btn-secondary !px-3"
                    title="Reset state"
                  >
                    <RefreshCw size={13} />
                  </button>
                </div>
              </div>

              {/* 6-Stage Progress Strip */}
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-6">
                {stages.map((st) => {
                  const isParallelCreativeSocial =
                    curStage === "creative" &&
                    (st.key === "creative" || (st.key === "social" && curPhase.includes("social")));
                  const isCurrent =
                    curStage === st.key ||
                    isParallelCreativeSocial ||
                    (pipelineStatus?.status === "completed" && st.key === "ads");
                  return (
                    <div
                      key={st.key}
                      className={`rounded-lg border px-3 py-2.5 font-mono-code text-[11px] ${
                        isCurrent
                          ? "border-[#0099ff] bg-[#0099ff]/15 text-[#66c2ff]"
                          : "border-[var(--border-hairline)] bg-[var(--bg-surface)] text-[var(--ink-secondary)]"
                      }`}
                    >
                      {st.label}
                    </div>
                  );
                })}
              </div>

              {/* Active HITL Approval Panel */}
              {pipelineStatus?.status === "pending_approval" && pipelineStatus?.pending_approval && (
                <ApprovalPanel
                  pending={pipelineStatus.pending_approval}
                  fallbackMessage={pipelineStatus?.message}
                  targetCountry={market}
                  onDone={fetchPipelineStatus}
                />
              )}

              {/* Live / Final 6-Agent Outputs */}
              <PipelineResultsPanel
                results={liveResults}
                onRefresh={fetchPipelineStatus}
                onNavigateTab={(t) => setTab(t)}
              />

              {/* Live SSE Terminal */}
              <div className="rounded-xl border border-[var(--border-hairline)] bg-[#060709] p-4">
                <div className="flex items-center justify-between border-b border-white/[0.08] pb-2.5">
                  <span className="flex items-center gap-2 font-mono-code text-[11px] text-white/60">
                    <Terminal size={13} /> LIVE LANGGRAPH SSE LOGS
                  </span>
                  <span className="font-mono-code text-[11px] text-white/45">
                    Status: {pipelineStatus?.status || "idle"}
                    {pipelineStatus?.current_phase ? ` · ${pipelineStatus.current_phase}` : ""}
                  </span>
                </div>
                <div
                  ref={logContainerRef}
                  className="mt-3 max-h-[340px] space-y-1.5 overflow-y-auto font-mono-code text-[12px]"
                >
                  {logs.length === 0 ? (
                    <div className="py-6 text-center text-white/40">
                      Click &ldquo;Start 6-Agent Run&rdquo; to stream real-time Product Research, 1688 dHash, Store Builder, and 9:16 UGC logs.
                    </div>
                  ) : (
                    logs.map((entry, idx) => (
                      <div key={idx} className="flex gap-2.5 text-white/80">
                        <span className="shrink-0 text-white/35">{entry.timestamp}</span>
                        <span
                          className={
                            entry.level === "error"
                              ? "text-red-400"
                              : entry.level === "warn"
                                ? "text-amber-300"
                                : entry.level === "success"
                                  ? "text-emerald-400"
                                  : "text-white/85"
                          }
                        >
                          {entry.message}
                        </span>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </div>
          )}

          {/* ═══════════════════ 2. TREND RADAR ═══════════════════ */}
          {tab === "radar" && (
            <div className="mx-auto max-w-[1100px] space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-4">
                <div>
                  <div className="text-[14px] font-medium">172 Shopify Stores × Amazon Movers &amp; Shakers</div>
                  <div className="text-[12px] text-[var(--ink-secondary)]">
                    Dual-market Jaccard convergence radar with hourly drip-scan.
                    {radarData?.stats && (
                      <span className="ml-2 font-mono-code text-[#66c2ff]">
                        Cross-matches: {radarData.stats.cross_matches_count ?? 0} · Shopify:{" "}
                        {radarData.stats.shopify_signals_count ?? 0} · Amazon:{" "}
                        {radarData.stats.amazon_signals_count ?? 0}
                      </span>
                    )}
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    value={radarSource}
                    onChange={(e) => setRadarSource(e.target.value as any)}
                    className={`${inp} !w-auto`}
                  >
                    <option value="all">Unified (Shopify + Amazon)</option>
                    <option value="shopify">Shopify Only</option>
                    <option value="amazon">Amazon Only</option>
                  </select>
                  <button type="button" onClick={handleTriggerRadarScan} disabled={radarLoading} className="btn-blue">
                    <RefreshCw size={13} className={radarLoading ? "animate-spin" : ""} />
                    {radarLoading ? "Scanning..." : "Run Live Scan"}
                  </button>
                  <a
                    href="/api/radar/preview-email"
                    target="_blank"
                    rel="noreferrer"
                    className="btn-secondary !text-[12px]"
                  >
                    Preview Digest HTML <ExternalLink size={12} />
                  </a>
                </div>
              </div>

              <div className="table-container rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-4">
                {radarItems.length === 0 ? (
                  <div className="py-10 text-center text-[13px] text-[var(--ink-secondary)]">
                    No cached radar signals yet. Click &ldquo;Run Live Scan&rdquo; to fetch fresh Shopify &amp; Amazon signals.
                  </div>
                ) : (
                  <table className="responsive-table w-full text-left text-[13px] tabular-nums">
                    <thead className="border-b border-[var(--border-hairline)] text-[11px] uppercase text-[var(--ink-secondary)]">
                      <tr>
                        <th className="py-2.5">Product</th>
                        <th className="py-2.5">Source / Category</th>
                        <th className="py-2.5">Price</th>
                        <th className="py-2.5">Score</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border-hairline)]">
                      {radarItems.slice(0, 25).map((item: any, i: number) => (
                        <tr key={i}>
                          <td data-label="Product" className="py-3 font-medium">
                            <div className="flex items-center gap-2">
                              {item.url ? (
                                <a href={item.url} target="_blank" rel="noreferrer" className="hover:text-[#66c2ff] hover:underline">
                                  {item.title || item.name || item.product_name || "Trending SKU"}
                                </a>
                              ) : (
                                <span>{item.title || item.name || item.product_name || "Trending SKU"}</span>
                              )}
                              {item.is_cross_match && (
                                <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 font-mono-code text-[10px] text-emerald-400">
                                  DUAL-MARKET
                                </span>
                              )}
                            </div>
                          </td>
                          <td data-label="Category" className="py-3 text-[var(--ink-secondary)]">
                            {item.source || item.platform || "radar"} · {item.category || "general"}
                          </td>
                          <td data-label="Price" className="py-3 font-mono-code">
                            {item.price_usd != null
                              ? usd(item.price_usd)
                              : item.price
                                ? `$${String(item.price).replace(/^\$/, "")}`
                                : "—"}
                          </td>
                          <td data-label="Score" className="py-3 font-mono-code text-[#0099ff]">
                            {item.score ?? item.convergence_score ?? "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>

              <form
                onSubmit={handleSubscribeDigest}
                className="flex flex-wrap items-center gap-2.5 rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-4"
              >
                <input
                  type="email"
                  value={digestEmail}
                  onChange={(e) => setDigestEmail(e.target.value)}
                  placeholder="Email for daily 09:00 radar digest or instant report..."
                  className="min-w-[240px] flex-1 rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] px-3 py-2 text-[13px]"
                />
                <button type="submit" className="btn-blue !text-[12px]">
                  Subscribe 09:00 Digest ({radarSubs?.subscribers_count ?? 0})
                </button>
                <button type="button" onClick={handleSendInstantRadarEmail} className="btn-secondary !text-[12px]">
                  <Mail size={13} /> Send Now
                </button>
                <button type="button" onClick={handleUnsubscribeRadar} className="btn-secondary !text-[12px]">
                  Unsubscribe
                </button>
                {digestMsg && <span className="w-full text-[12px] text-emerald-400">{digestMsg}</span>}
              </form>
            </div>
          )}

          {/* ═══════════════════ 3. SOURCING & 3PL ═══════════════════ */}
          {tab === "sourcing" && <SourcingModule targetCountry={market} />}

          {/* ═══════════════════ 4. STORE & CATALOG ═══════════════════ */}
          {tab === "store" && (
            <div className="mx-auto max-w-[1100px] space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-5">
                <div>
                  <h2 className="text-[14px] font-medium">1-Click AIDA Store Builder &amp; Winning Catalog</h2>
                  <p className="mt-1 text-[12px] text-[var(--ink-secondary)]">
                    Export directly to WordPress/WooCommerce HTML, Shopify CSV, or open live hosted storefront.
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <button type="button" onClick={fetchCatalog} className="btn-secondary !text-[12px]">
                    <RefreshCw size={12} /> Refresh
                  </button>
                  <a
                    href={withUid("/api/preview/wordpress")}
                    target="_blank"
                    rel="noreferrer"
                    className="btn-secondary !text-[12px]"
                  >
                    Preview WP Store <ExternalLink size={12} />
                  </a>
                  <a href={withUid("/api/export/wordpress")} className="btn-secondary !text-[12px]">
                    Download WP HTML
                  </a>
                  <a href={withUid("/api/export/shopify")} className="btn-blue !text-[12px]">
                    Export Shopify CSV
                  </a>
                </div>
              </div>

              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {catalog.length === 0 ? (
                  <div className="col-span-full rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-8 text-center text-[13px] text-[var(--ink-secondary)]">
                    Your Winning Catalog populates automatically as soon as Agent 03 publishes and saves a product.
                  </div>
                ) : (
                  catalog.map((item: any, idx: number) => {
                    const p = item.product || {};
                    const price = item.unit_economics?.selling_price;
                    const href = item.store_url || (item.id ? `/api/catalog/${item.id}/preview` : "");
                    return (
                      <div
                        key={item.id || idx}
                        className="rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-4"
                      >
                        {p.image_url && (
                          // eslint-disable-next-line @next/next/no-img-element
                          <img
                            src={p.image_url}
                            alt={p.name}
                            className="mb-3 h-36 w-full rounded-lg object-cover"
                          />
                        )}
                        <div className="text-[14px] font-medium">
                          {p.name || item.brand_name || `SKU #${idx + 1}`}
                        </div>
                        <div className="text-[11.5px] text-[var(--ink-secondary)]">
                          {item.brand_name} {item.binding_sku ? `· ${item.binding_sku}` : ""}
                        </div>
                        <div className="mt-1 font-mono-code text-[12px] text-emerald-400">
                          {price ? usd(price) : "Hosted Ready"}
                        </div>
                        <div className="mt-3 flex items-center justify-between">
                          {href && (
                            <a
                              href={href}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-1 text-[12px] text-[#0099ff] hover:underline"
                            >
                              Open Store <ExternalLink size={12} />
                            </a>
                          )}
                          {item.id && (
                            <button
                              type="button"
                              className="text-[11.5px] text-red-300 hover:underline"
                              onClick={async () => {
                                if (!confirm("Delete this catalog entry?")) return;
                                await apiFetch(`/api/catalog/${item.id}`, { method: "DELETE" }).catch(() => null);
                                setCatalog((arr) => arr.filter((x: any) => x.id !== item.id));
                              }}
                            >
                              Delete
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          )}

          {/* ═══════════════════ 5. 9:16 UGC STUDIO ═══════════════════ */}
          {tab === "ugc" && (
            <div className="mx-auto max-w-[1100px] space-y-5">
              <div className="rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-[14px] font-medium">3-Scene 9:16 AI UGC Video Studio &amp; Preflight</h2>
                    <p className="mt-1 text-[12px] text-[var(--ink-secondary)]">
                      0–4s Talking Creator Anchor · 4–15s Canonical Hero Product B-Roll · 15–20s Live CTA Outro.
                    </p>
                  </div>
                  <div className="flex items-center gap-3 font-mono-code text-[11.5px]">
                    <span className={preflight?.fal?.ok ? "text-emerald-400" : "text-amber-300"}>
                      Fal.ai: {preflight?.fal?.ok ? "Ready" : "Check Key"}
                    </span>
                    <span className={preflight?.elevenlabs?.ok ? "text-emerald-400" : "text-amber-300"}>
                      ElevenLabs: {preflight?.elevenlabs?.ok ? "Ready" : "Check Key"}
                    </span>
                    <span className="text-[#66c2ff]">
                      Est: {usd(preflight?.estimate?.estimated_cost_usd)}
                    </span>
                  </div>
                </div>

                {/* Live Preflight Controls */}
                <div className="mt-4 grid gap-3 sm:grid-cols-4">
                  <div>
                    <label className={lbl}>Language</label>
                    <select className={inp} value={ugcLang} onChange={(e) => setUgcLang(e.target.value)}>
                      <option value="en">English (US/EU)</option>
                      <option value="az">Azərbaycan</option>
                      <option value="de">Deutsch</option>
                      <option value="fr">Français</option>
                    </select>
                  </div>
                  <div>
                    <label className={lbl}>Quality Tier</label>
                    <select className={inp} value={ugcTier} onChange={(e) => setUgcTier(e.target.value)}>
                      <option value="economy">Economy</option>
                      <option value="balanced">Balanced</option>
                      <option value="cinema">Cinema Pro</option>
                    </select>
                  </div>
                  <div>
                    <label className={lbl}>Variants</label>
                    <select
                      className={inp}
                      value={ugcVariants}
                      onChange={(e) => setUgcVariants(Number(e.target.value))}
                    >
                      <option value={1}>1 Variant</option>
                      <option value={3}>3 Variants (A/B)</option>
                    </select>
                  </div>
                  <div>
                    <label className={lbl}>B-Roll Mode</label>
                    <select className={inp} value={ugcBroll} onChange={(e) => setUgcBroll(e.target.value)}>
                      <option value="auto">Auto</option>
                      <option value="ai_i2v">3x AI 9:16 B-Roll</option>
                      <option value="1688_clean">Supplier MP4 ($0)</option>
                      <option value="studio_only">Static Ken Burns ($0)</option>
                    </select>
                  </div>
                </div>

                {/* Tier comparison strip */}
                {preflight?.all_tiers && (
                  <div className="mt-3 grid gap-2 sm:grid-cols-3 text-[11.5px]">
                    {Object.entries(preflight.all_tiers).map(([tid, info]: [string, any]) => (
                      <div
                        key={tid}
                        className={`rounded-lg border p-2.5 font-mono-code ${
                          tid === ugcTier
                            ? "border-[#0099ff] bg-[#0099ff]/10 text-[#66c2ff]"
                            : "border-[var(--border-hairline)] bg-[var(--bg-canvas)] text-[var(--ink-secondary)]"
                        }`}
                      >
                        <span className="uppercase">{tid}</span>: {usd(info?.estimated_cost_usd)} (cap{" "}
                        {usd(info?.retry_fal_budget_cap_usd)})
                      </div>
                    ))}
                  </div>
                )}

                {/* Avatar presets + AI Avatar generator */}
                {Array.isArray(preflight?.avatar_presets) && preflight.avatar_presets.length > 0 && (
                  <div className="mt-4">
                    <label className={lbl}>Localized UGC Creators ({preflight.avatar_presets.length})</label>
                    <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
                      {preflight.avatar_presets.map((a: any) => (
                        <div
                          key={a.id}
                          className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-1.5 text-[10.5px]"
                        >
                          {/* eslint-disable-next-line @next/next/no-img-element */}
                          <img src={a.avatar_url} alt={a.name} className="mb-1 aspect-[3/4] w-full rounded object-cover" />
                          <div className="truncate font-medium">{a.name}</div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={ugcBusy}
                    onClick={() => ugcFileRef.current?.click()}
                    className="btn-secondary !text-[12px]"
                  >
                    <Upload size={13} /> Upload Custom Portrait
                  </button>
                  <input
                    ref={ugcFileRef}
                    type="file"
                    accept="image/*"
                    hidden
                    onChange={(e) => e.target.files?.[0] && handleUgcUploadAvatar(e.target.files[0])}
                  />
                  <select className={`${inp} !w-auto`} value={ugcGender} onChange={(e) => setUgcGender(e.target.value)}>
                    <option value="female">Female Creator</option>
                    <option value="male">Male Creator</option>
                  </select>
                  <button
                    type="button"
                    disabled={ugcBusy}
                    onClick={handleUgcGenerateAvatar}
                    className="btn-blue !text-[12px]"
                  >
                    {ugcBusy ? <Loader2 size={13} className="animate-spin" /> : null} Generate 1-Click AI Avatar (~$0.04)
                  </button>
                  {ugcCustomAvatar && (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={ugcCustomAvatar} alt="Custom creator" className="h-12 w-9 rounded object-cover ring-2 ring-[#0099ff]" />
                  )}
                  {ugcMsg && <span className="text-[12px] text-emerald-400">{ugcMsg}</span>}
                </div>
              </div>

              {liveCreatives.length > 0 && (
                <div className="rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-5">
                  <h3 className="mb-3 text-[13px] font-medium">Generated Ad Creatives ({liveCreatives.length})</h3>
                  <div className="grid gap-4 md:grid-cols-3">
                    {liveCreatives.map((c: any, i: number) => (
                      <div key={i} className="rounded-lg border border-[var(--border-hairline)] p-3">
                        <div className="mb-1 text-[12px] font-medium">
                          {c.hook_label || c.hook_type || `Variant #${i + 1}`}
                        </div>
                        {c.video_url ? (
                          <>
                            <video src={c.video_url} controls playsInline className="max-h-[380px] w-full rounded bg-black" />
                            <a href={c.video_url} download className="mt-1.5 inline-block text-[11.5px] text-[#66c2ff] underline">
                              Download MP4
                            </a>
                          </>
                        ) : (
                          <div className="text-[11.5px] text-red-300">{c.error || "Not generated"}</div>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {liveStaticAds.length > 0 && (
                <div className="rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-5">
                  <h3 className="mb-3 text-[13px] font-medium">Static Ad Banners ({liveStaticAds.length})</h3>
                  <div className="flex flex-wrap gap-3">
                    {liveStaticAds.map((ad: any, i: number) => (
                      <a key={i} href={ad.image_url} download target="_blank" rel="noreferrer">
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img src={ad.image_url} alt={ad.format || "ad"} className="h-36 rounded-lg border border-[var(--border-hairline)]" />
                      </a>
                    ))}
                  </div>
                </div>
              )}

              <div className="grid gap-5 md:grid-cols-2">
                {BRAND_CONFIG.screenshots.ugcSamples.map((clip) => (
                  <div
                    key={clip.src}
                    className="overflow-hidden rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)]"
                  >
                    <video
                      src={clip.src}
                      controls
                      muted
                      playsInline
                      className="aspect-[9/14] max-h-[400px] w-full bg-black object-cover"
                    />
                    <div className="flex items-center justify-between p-4 text-[13px]">
                      <span className="font-medium">{clip.title}</span>
                      <span className="font-mono-code text-[11px] text-emerald-400">{clip.roas} ROAS</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* ═══════════════════ 6. SOCIAL & POSTIZ ═══════════════════ */}
          {tab === "social" && (
            <div className="mx-auto max-w-[1100px] space-y-5">
              {smmMsg && (
                <div className="rounded-lg border border-[#0099ff]/40 bg-[#0099ff]/10 px-4 py-2.5 text-[12.5px] text-[#7cc8ff]">
                  {smmMsg}
                </div>
              )}

              <div className="grid gap-5 md:grid-cols-2">
                {/* On-demand Agent 05 */}
                <div className="rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-5">
                  <h2 className="text-[14px] font-medium">Agent 05 · On-Demand Brand &amp; 7-Day SMM Generator</h2>
                  <p className="mt-1 text-[12px] text-[var(--ink-secondary)]">
                    Generate brand identity &amp; 7-day TikTok / Reels / Shorts schedule from active product or custom input.
                  </p>
                  <div className="mt-3 space-y-2">
                    <input
                      className={inp}
                      value={smmProduct}
                      onChange={(e) => setSmmProduct(e.target.value)}
                      placeholder="Product name (leave blank to use active pipeline product)"
                    />
                    <input
                      className={inp}
                      value={smmDesc}
                      onChange={(e) => setSmmDesc(e.target.value)}
                      placeholder="Short description (optional)"
                    />
                    <div className="flex flex-wrap gap-2 pt-1">
                      <button
                        type="button"
                        disabled={smmBusy}
                        onClick={handleGenerateSocialOnDemand}
                        className="btn-blue !text-[12px]"
                      >
                        {smmBusy ? <Loader2 size={13} className="animate-spin" /> : null} Generate 7-Day Plan
                      </button>
                      {socialPlan.length > 0 && (
                        <button
                          type="button"
                          disabled={smmBusy}
                          onClick={handleSchedulePostiz}
                          className="btn-secondary !text-[12px]"
                        >
                          Push Plan to Postiz Queue
                        </button>
                      )}
                    </div>
                  </div>
                </div>

                {/* Postiz Server & Channels */}
                <div className="rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-5">
                  <div className="flex items-center justify-between">
                    <h2 className="text-[14px] font-medium">Self-Hosted Postiz Server &amp; Channels</h2>
                    <span
                      className={`rounded px-2 py-0.5 font-mono-code text-[11px] ${
                        postizStatus?.connected ? "bg-emerald-500/15 text-emerald-400" : "bg-amber-500/15 text-amber-300"
                      }`}
                    >
                      {postizStatus?.connected ? "Connected" : "Offline / Local"}
                    </span>
                  </div>
                  <div className="mt-3 grid gap-2 sm:grid-cols-2">
                    <input
                      className={inp}
                      value={postizUrl}
                      onChange={(e) => setPostizUrl(e.target.value)}
                      placeholder="http://localhost:5000"
                    />
                    <input
                      type="password"
                      className={inp}
                      value={postizKey}
                      onChange={(e) => setPostizKey(e.target.value)}
                      placeholder="Postiz API Key"
                    />
                  </div>
                  <div className="mt-2 flex flex-wrap gap-2">
                    <button type="button" onClick={handleSavePostizConfig} className="btn-secondary !text-[11.5px]">
                      Save Postiz URL/Key
                    </button>
                    <button type="button" onClick={handleAutoPostizKey} className="btn-secondary !text-[11.5px]">
                      1-Click Auto API Key
                    </button>
                  </div>

                  <div className="mt-3 flex flex-wrap gap-2 border-t border-[var(--border-hairline)] pt-3">
                    <select
                      className={`${inp} !w-auto`}
                      value={chProvider}
                      onChange={(e) => setChProvider(e.target.value)}
                    >
                      <option value="tiktok">TikTok</option>
                      <option value="instagram">Instagram</option>
                      <option value="youtube">YouTube Shorts</option>
                      <option value="facebook">Facebook</option>
                    </select>
                    <input
                      className={`${inp} !w-40`}
                      value={chHandle}
                      onChange={(e) => setChHandle(e.target.value)}
                      placeholder="@handle"
                    />
                    <button type="button" onClick={handleConnectChannel} className="btn-blue !text-[11.5px]">
                      Connect Channel
                    </button>
                  </div>

                  {Array.isArray(postizStatus?.channels) && postizStatus.channels.length > 0 && (
                    <div className="mt-2.5 flex flex-wrap gap-1.5">
                      {postizStatus.channels.map((ch: any) => (
                        <span
                          key={ch.id}
                          className="inline-flex items-center gap-1.5 rounded border border-[var(--border-hairline)] bg-[var(--bg-canvas)] px-2 py-0.5 text-[11px]"
                        >
                          {ch.provider}: {ch.handle || ch.name}
                          <button
                            type="button"
                            onClick={() => handleDisconnectChannel(ch.id)}
                            className="text-red-300 hover:text-red-400"
                          >
                            ×
                          </button>
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </div>

              {(socialBrand || socialPlan.length > 0) && (
                <div className="rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-5">
                  {socialBrand && (
                    <div className="mb-3 border-b border-[var(--border-hairline)] pb-3">
                      <div className="text-[14px] font-semibold">
                        {socialBrand.name || socialBrand.brand_name}{" "}
                        {socialBrand.slogan ? `— "${socialBrand.slogan}"` : ""}
                      </div>
                      {socialBrand.tone && (
                        <div className="text-[12px] text-[var(--ink-secondary)]">Tone: {socialBrand.tone}</div>
                      )}
                    </div>
                  )}
                  <div className="grid gap-3 md:grid-cols-2">
                    {socialPlan.map((d: any, i: number) => (
                      <div
                        key={i}
                        className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-3 text-[12px]"
                      >
                        <div className="font-semibold text-[#66c2ff]">
                          Day {d.day ?? i + 1} · {d.platform || "Reels / TikTok"}
                        </div>
                        <div className="mt-1 text-[var(--ink-primary)]">
                          {d.caption || d.hook || d.title || JSON.stringify(d)}
                        </div>
                        {d.hashtags && (
                          <div className="mt-1 text-[11px] text-[var(--ink-secondary)]">
                            {Array.isArray(d.hashtags) ? d.hashtags.join(" ") : d.hashtags}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* ═══════════════════ 7. META ADS & ROAS ═══════════════════ */}
          {tab === "ads" && (
            <div className="mx-auto max-w-[1100px] space-y-5">
              <div className="rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-6">
                <h2 className="text-[14px] font-medium">Agent 06 · Meta Ads CBO/ABO &amp; Kill/Scale Automation</h2>
                <p className="mt-1 text-[12px] text-[var(--ink-secondary)]">
                  Conversion campaign blueprints, ad sets, audience targeting, and automated CPA/ROAS rules.
                </p>

                {!adsData ? (
                  <div className="mt-4 rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-6 text-center text-[13px] text-[var(--ink-secondary)]">
                    Complete Stage 2 of the pipeline to populate Agent 06 Meta Ads campaigns and Kill/Scale rules.
                  </div>
                ) : (
                  <>
                    {Array.isArray(adsData) && (
                      <div className="mt-4 grid gap-3 md:grid-cols-2">
                        {adsData.map((camp: any, i: number) => (
                          <div
                            key={i}
                            className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-4 text-[12.5px]"
                          >
                            <div className="font-semibold text-[#66c2ff]">
                              {camp.campaign_name || camp.name || `Campaign #${i + 1}`}
                            </div>
                            <div className="mt-1 text-[11.5px] text-[var(--ink-secondary)]">
                              Objective: {camp.objective || "OUTCOME_SALES"} · Daily Budget:{" "}
                              {usd(camp.daily_budget_usd ?? camp.daily_budget ?? camp.budget)}
                            </div>
                            {camp.status && (
                              <div className="mt-1 font-mono-code text-[11px] text-emerald-400">
                                Status: {camp.status}
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                    <details className="mt-4" open={!Array.isArray(adsData)}>
                      <summary className="cursor-pointer text-[12px] text-[#66c2ff]">
                        Full Campaign &amp; Kill/Scale JSON Blueprint
                      </summary>
                      <pre className="mt-2 max-h-96 overflow-auto rounded-lg bg-black p-4 font-mono-code text-[11.5px] text-white/80">
                        {JSON.stringify(adsData, null, 2)}
                      </pre>
                    </details>
                  </>
                )}
              </div>
            </div>
          )}

          {/* ═══════════════════ 8. SETTINGS & KEYS ═══════════════════ */}
          {tab === "settings" && (
            <div className="mx-auto max-w-[1100px] space-y-5">
              <div className="rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-5">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-[14px] font-medium">
                      API Keys &amp; Live SaaS Integrations ({integrations.filter((i) => i.configured).length}/
                      {integrations.length})
                    </h2>
                    <p className="mt-1 text-[12px] text-[var(--ink-secondary)]">
                      Applies immediately to runtime environment (and encrypted per-workspace KMS when signed in).
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {(["gemini", "cj", "apify", "shopify", "telegram"] as const).map((prov) => (
                      <button
                        key={prov}
                        type="button"
                        onClick={() => handleTestProvider(prov)}
                        className="btn-secondary !text-[11.5px]"
                      >
                        Test {prov.toUpperCase()}
                      </button>
                    ))}
                    <button type="button" onClick={handleSaveIntegrations} className="btn-blue">
                      <CheckCircle2 size={14} /> Save &amp; Apply Keys
                    </button>
                  </div>
                </div>

                {saveMsg && <div className="mt-3 text-[12px] text-emerald-400">{saveMsg}</div>}
                {testMsg && <div className="mt-2 font-mono-code text-[12px] text-[#66c2ff]">{testMsg}</div>}

                <div className="mt-5 grid gap-3 sm:grid-cols-2">
                  {integrations.map((item) => (
                    <div
                      key={item.key}
                      className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-3"
                    >
                      <div className="flex items-center justify-between text-[12px]">
                        <div>
                          <span className="font-mono-code font-medium">{item.key}</span>
                          {item.label && (
                            <span className="ml-2 text-[11px] text-[var(--ink-secondary)]">{item.label}</span>
                          )}
                        </div>
                        <span
                          className={`rounded px-1.5 py-0.5 font-mono-code text-[10px] ${
                            item.configured
                              ? "bg-emerald-500/15 text-emerald-400"
                              : "bg-white/10 text-[var(--ink-secondary)]"
                          }`}
                        >
                          {item.configured ? item.source || item.group || "active" : "unset"}
                        </span>
                      </div>
                      <input
                        type={item.secret === false ? "text" : "password"}
                        value={keyDrafts[item.key] || ""}
                        onChange={(e) => setKeyDrafts((prev) => ({ ...prev, [item.key]: e.target.value }))}
                        placeholder={
                          item.masked_value || item.masked || item.current_non_secret || `Enter ${item.key}...`
                        }
                        className="mt-2 w-full rounded-md border border-[var(--border-hairline)] bg-[var(--bg-surface)] px-2.5 py-1.5 font-mono-code text-[12px] outline-none focus:border-[#0099ff]"
                      />
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}
        </main>
      </div>

      <AuthModal
        open={authOpen}
        initialMode="register"
        initialNiche={initialNiche}
        onClose={() => {
          setAuthOpen(false);
          fetchOverview();
        }}
      />
    </div>
  );
}
