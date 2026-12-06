"use client";

import { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  ExternalLink,
  Loader2,
  Package,
  RefreshCw,
  Search,
  Send,
  ShieldAlert,
} from "lucide-react";
import { apiFetch, apiJson } from "@/lib/pipelineApi";

const inp =
  "w-full rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] px-3 py-2 text-[13px] text-[var(--ink-primary)]";
const lbl = "mb-1 block text-[11px] text-[var(--ink-secondary)]";
const card = "rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-5";
const usd = (n: any) => (n == null || n === "" || isNaN(Number(n)) ? "—" : `$${Number(n).toFixed(2)}`);

export function SourcingModule({ targetCountry = "US" }: { targetCountry?: string }) {
  // Statuses & lists
  const [orders, setOrders] = useState<any[]>([]);
  const [monitor, setMonitor] = useState<{ watches?: any[]; alerts?: any[] }>({});
  const [bindings, setBindings] = useState<any[]>([]);
  const [s1688Status, setS1688Status] = useState<any>(null);
  const [aeStatus, setAeStatus] = useState<any>(null);
  const [msg, setMsg] = useState("");

  // 1688 Visual Search
  const [vsImg, setVsImg] = useState("");
  const [vsKw, setVsKw] = useState("");
  const [vsBusy, setVsBusy] = useState(false);
  const [vsRes, setVsRes] = useState<any>(null);
  const [cookiesJson, setCookiesJson] = useState("");

  // Bulk vs Dropship Compare (BulkCompareRequest schema)
  const [unitCost, setUnitCost] = useState("6.50");
  const [shipCost, setShipCost] = useState("5.20");
  const [sellPrice, setSellPrice] = useState("29.99");
  const [batchQty, setBatchQty] = useState("100");
  const [estCpa, setEstCpa] = useState("14.00");
  const [bulkRes, setBulkRes] = useState<any>(null);
  const [bulkBusy, setBulkBusy] = useState(false);

  // Order creation
  const [orderType, setOrderType] = useState<"sample" | "customer">("sample");
  const [qty, setQty] = useState("1");
  const [custName, setCustName] = useState("");
  const [address, setAddress] = useState("");
  const [city, setCity] = useState("");
  const [province, setProvince] = useState("");
  const [zip, setZip] = useState("");
  const [country, setCountry] = useState(targetCountry || "US");
  const [phone, setPhone] = useState("");
  const [orderBusy, setOrderBusy] = useState(false);

  // Monitor busy
  const [monBusy, setMonBusy] = useState(false);

  const loadAll = useCallback(async () => {
    apiFetch("/api/orders")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => setOrders(d?.orders || []))
      .catch(() => null);
    apiFetch("/api/monitoring/status")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => d && setMonitor(d))
      .catch(() => null);
    apiFetch("/api/sourcing/bindings")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => setBindings(d?.bindings || []))
      .catch(() => null);
    apiFetch("/api/sourcing/1688-session/status")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => setS1688Status(d))
      .catch(() => null);
    apiFetch("/api/sourcing/aliexpress/status")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => setAeStatus(d))
      .catch(() => null);
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleBulkCompare = async () => {
    setBulkBusy(true);
    setMsg("");
    try {
      const r = await apiJson("/api/sourcing/bulk-compare", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          unit_cost_usd: parseFloat(unitCost) || 5,
          single_shipping_usd: parseFloat(shipCost) || 5.2,
          selling_price_usd: parseFloat(sellPrice) || 24.99,
          batch_qty: parseInt(batchQty, 10) || 100,
          estimated_cpa_usd: parseFloat(estCpa) || 15,
        }),
      });
      setBulkRes(r);
    } catch (e: any) {
      setMsg(e.message);
    } finally {
      setBulkBusy(false);
    }
  };

  const handleVisualSearch = async () => {
    setVsBusy(true);
    setMsg("");
    try {
      const r = await apiJson("/api/sourcing/1688-visual-search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          image_url: vsImg.trim(),
          keyword: vsKw.trim(),
          target_country: targetCountry || "US",
        }),
      });
      setVsRes(r);
    } catch (e: any) {
      setMsg(e.message);
    } finally {
      setVsBusy(false);
    }
  };

  const handleSaveCookies = async () => {
    if (!cookiesJson.trim()) return;
    try {
      const r = await apiJson("/api/sourcing/1688-session/cookies", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ cookies_json: cookiesJson.trim() }),
      });
      setS1688Status(r);
      setCookiesJson("");
      setMsg("1688 shared server cookies saved.");
    } catch (e: any) {
      setMsg(e.message);
    }
  };

  const handleConnectAliExpress = async () => {
    try {
      const r = await apiJson("/api/sourcing/aliexpress/auth-url");
      if (r.auth_url || r.url) {
        window.open(r.auth_url || r.url, "_blank", "noopener,noreferrer");
      }
    } catch (e: any) {
      setMsg(e.message);
    }
  };

  const handleCreateOrder = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!custName.trim() || !address.trim() || !city.trim() || !zip.trim()) {
      setMsg("Fill customer name, address, city, and ZIP code.");
      return;
    }
    setOrderBusy(true);
    setMsg("");
    try {
      const r = await apiJson("/api/orders/create", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          order_type: orderType,
          quantity: Math.max(1, parseInt(qty, 10) || 1),
          customer_name: custName.trim(),
          address: address.trim(),
          city: city.trim(),
          province: province.trim(),
          zip_code: zip.trim(),
          country_code: country.trim() || "US",
          phone: phone.trim(),
        }),
      });
      setMsg(`Order ${r.order_number} created: ${r.status}`);
      await loadAll();
    } catch (e: any) {
      setMsg(e.message);
    } finally {
      setOrderBusy(false);
    }
  };

  const handleSyncOrder = async (orderNumber: string) => {
    try {
      const r = await apiJson(`/api/orders/${orderNumber}/sync`, { method: "POST" });
      setMsg(`Synced ${orderNumber}: ${r.status || "OK"}`);
      await loadAll();
    } catch (e: any) {
      setMsg(e.message);
    }
  };

  const handlePushTracking = async (orderNumber: string) => {
    const shopifyId = window.prompt("Enter Shopify Order ID to push tracking:");
    if (!shopifyId?.trim()) return;
    try {
      await apiJson(`/api/orders/${orderNumber}/push-shopify-tracking`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ shopify_order_id: shopifyId.trim() }),
      });
      setMsg(`Tracking pushed to Shopify order #${shopifyId.trim()}.`);
    } catch (e: any) {
      setMsg(e.message);
    }
  };

  const runMonitorAction = async (fn: () => Promise<any>, successText?: string) => {
    setMonBusy(true);
    setMsg("");
    try {
      const res = await fn();
      setMsg(successText || res?.message || "Monitor action completed.");
      await loadAll();
    } catch (e: any) {
      setMsg(e.message);
    } finally {
      setMonBusy(false);
    }
  };

  const watches = monitor?.watches || [];
  const alerts = monitor?.alerts || [];

  return (
    <div className="mx-auto max-w-[1100px] space-y-5">
      {msg && (
        <div className="rounded-lg border border-[#0099ff]/40 bg-[#0099ff]/10 px-4 py-2.5 text-[12.5px] text-[#7cc8ff]">
          {msg}
        </div>
      )}

      {/* Channel Status Strip: 1688 Session + AliExpress DS OAuth */}
      <div className="grid gap-4 md:grid-cols-2">
        <div className={card}>
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-[14px] font-medium">1688 Visual Factory Search &amp; YunExpress 3PL</h2>
              <p className="mt-0.5 text-[11.5px] text-[var(--ink-secondary)]">
                Cookie session:{" "}
                <span className={s1688Status?.active || s1688Status?.configured ? "text-emerald-400" : "text-amber-300"}>
                  {s1688Status?.active || s1688Status?.configured ? "Active" : "Keyword/Fallback Mode"}
                </span>
              </p>
            </div>
          </div>
          <div className="mt-3 grid gap-2 sm:grid-cols-2">
            <input
              className={inp}
              value={vsImg}
              onChange={(e) => setVsImg(e.target.value)}
              placeholder="Product image URL (https://...)"
            />
            <input
              className={inp}
              value={vsKw}
              onChange={(e) => setVsKw(e.target.value)}
              placeholder="Keyword / Chinese term"
            />
          </div>
          <div className="mt-2.5 flex flex-wrap items-center gap-2">
            <button type="button" onClick={handleVisualSearch} disabled={vsBusy} className="btn-blue !text-[12px]">
              {vsBusy ? <Loader2 size={13} className="animate-spin" /> : <Search size={13} />} Search 1688 Factories
            </button>
            <details className="text-[11.5px] text-[var(--ink-secondary)]">
              <summary className="cursor-pointer hover:text-[var(--ink-primary)]">Configure 1688 Cookies</summary>
              <div className="mt-2 flex gap-2">
                <input
                  className={`${inp} font-mono-code !text-[11px]`}
                  value={cookiesJson}
                  onChange={(e) => setCookiesJson(e.target.value)}
                  placeholder='[{"name":"_tb_token_","value":"..."}]'
                />
                <button type="button" onClick={handleSaveCookies} className="btn-secondary shrink-0 !text-[11.5px]">
                  Save
                </button>
              </div>
            </details>
          </div>
          {vsRes && (
            <div className="mt-3 max-h-48 space-y-1.5 overflow-auto text-[11.5px]">
              {(vsRes.suppliers || []).length > 0 ? (
                vsRes.suppliers.map((s: any, i: number) => (
                  <div
                    key={i}
                    className="flex items-center justify-between rounded border border-[var(--border-hairline)] bg-[var(--bg-canvas)] px-2.5 py-1.5"
                  >
                    <span className="truncate">{s.product_name || "1688 Offer"}</span>
                    <span className="shrink-0 font-mono-code text-emerald-400">
                      {s.price_cny != null ? `¥${s.price_cny}` : ""} → {usd(s.total_landed_usd)}
                    </span>
                    {s.product_url && (
                      <a href={s.product_url} target="_blank" rel="noreferrer" className="text-[#66c2ff]">
                        <ExternalLink size={12} />
                      </a>
                    )}
                  </div>
                ))
              ) : (
                <div className="text-amber-300">
                  {vsRes.reason || "No direct matches."}{" "}
                  {vsRes.fallback_search_url && (
                    <a href={vsRes.fallback_search_url} target="_blank" rel="noreferrer" className="underline">
                      Open 1688 Search ↗
                    </a>
                  )}
                </div>
              )}
            </div>
          )}
        </div>

        <div className={card}>
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-[14px] font-medium">AliExpress Dropshipping API &amp; OAuth</h2>
              <p className="mt-0.5 text-[11.5px] text-[var(--ink-secondary)]">
                Direct product feed, live shipping matrix, and automated DS order placement.
              </p>
            </div>
            <span
              className={`rounded px-2 py-0.5 font-mono-code text-[11px] ${
                aeStatus?.token_configured || aeStatus?.connected
                  ? "bg-emerald-500/15 text-emerald-400"
                  : "bg-amber-500/15 text-amber-300"
              }`}
            >
              {aeStatus?.token_configured || aeStatus?.connected ? "OAuth Connected" : "Setup Available"}
            </span>
          </div>
          <div className="mt-4 flex flex-wrap gap-2">
            <button type="button" onClick={handleConnectAliExpress} className="btn-secondary !text-[12px]">
              Connect AliExpress OAuth <ExternalLink size={12} />
            </button>
            <button type="button" onClick={loadAll} className="btn-secondary !text-[12px]">
              <RefreshCw size={12} /> Refresh Status
            </button>
          </div>
        </div>
      </div>

      {/* Dropship vs Bulk 1688 + 3PL Margin Compare */}
      <div className={card}>
        <h2 className="text-[14px] font-medium">1-by-1 Dropshipping vs Bulk 1688 MOQ + US/EU 3PL Calculator</h2>
        <p className="mt-0.5 text-[12px] text-[var(--ink-secondary)]">
          Calculate net profit scale-up when transitioning winning products from single-parcel dropship to 3PL batch inventory.
        </p>
        <div className="mt-3 grid gap-3 sm:grid-cols-5">
          <div>
            <label className={lbl}>Unit Cost ($)</label>
            <input className={inp} type="number" step="0.1" value={unitCost} onChange={(e) => setUnitCost(e.target.value)} />
          </div>
          <div>
            <label className={lbl}>1-pc Shipping ($)</label>
            <input className={inp} type="number" step="0.1" value={shipCost} onChange={(e) => setShipCost(e.target.value)} />
          </div>
          <div>
            <label className={lbl}>Selling Price ($)</label>
            <input className={inp} type="number" step="0.1" value={sellPrice} onChange={(e) => setSellPrice(e.target.value)} />
          </div>
          <div>
            <label className={lbl}>3PL Batch Qty</label>
            <input className={inp} type="number" value={batchQty} onChange={(e) => setBatchQty(e.target.value)} />
          </div>
          <div>
            <label className={lbl}>Est. Meta CPA ($)</label>
            <input className={inp} type="number" step="0.5" value={estCpa} onChange={(e) => setEstCpa(e.target.value)} />
          </div>
        </div>
        <button type="button" onClick={handleBulkCompare} disabled={bulkBusy} className="btn-blue mt-3 !text-[12px]">
          {bulkBusy ? "Calculating..." : "Compare Dropship vs 3PL Economics"}
        </button>

        {bulkRes && (
          <div className="mt-4 grid gap-3 sm:grid-cols-3 text-[12px]">
            <div className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-3">
              <div className="text-[11px] text-[var(--ink-secondary)]">1-by-1 Dropshipping</div>
              <div className="mt-1 font-mono-code text-[14px] font-semibold">
                {usd(bulkRes.dropship?.net_profit_per_unit ?? bulkRes.dropship_profit_per_unit)} / unit
              </div>
              <div className="text-[11px] text-[var(--ink-secondary)]">
                Landed: {usd(bulkRes.dropship?.landed_cost_usd)}
              </div>
            </div>
            <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-3">
              <div className="text-[11px] text-emerald-300">Bulk 1688 + Local 3PL</div>
              <div className="mt-1 font-mono-code text-[14px] font-semibold text-emerald-400">
                {usd(bulkRes.bulk_3pl?.net_profit_per_unit ?? bulkRes.bulk_profit_per_unit)} / unit
              </div>
              <div className="text-[11px] text-[var(--ink-secondary)]">
                Landed: {usd(bulkRes.bulk_3pl?.landed_cost_usd)}
              </div>
            </div>
            <div className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-3">
              <div className="text-[11px] text-[var(--ink-secondary)]">Batch Extra Gain &amp; Verdict</div>
              <div className="mt-1 font-mono-code text-[14px] font-semibold text-[#66c2ff]">
                +{usd(bulkRes.extra_batch_profit_usd ?? bulkRes.savings_total_usd)}
              </div>
              <div className="truncate text-[11px] text-[var(--ink-secondary)]">
                {bulkRes.recommendation || "Scale to 3PL after 30+ validated orders"}
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Phase 4 Supplier Monitor & Auto-Failover */}
      <div className={card}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-[14px] font-medium">Phase 4 · Supplier Price/Stock Monitor &amp; Backup #2 Failover</h2>
            <p className="mt-0.5 text-[12px] text-[var(--ink-secondary)]">
              Hourly check for &gt;10% price spikes, stockouts, and Telegram alerts.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={monBusy}
              onClick={() => runMonitorAction(() => apiJson("/api/monitoring/register", { method: "POST" }), "Active supplier added to monitor.")}
              className="btn-secondary !text-[12px]"
            >
              + Watch Active Supplier
            </button>
            <button
              type="button"
              disabled={monBusy}
              onClick={() => runMonitorAction(() => apiJson("/api/monitoring/check-now", { method: "POST" }), "Immediate supply check completed.")}
              className="btn-blue !text-[12px]"
            >
              <RefreshCw size={12} className={monBusy ? "animate-spin" : ""} /> Check Now
            </button>
            <button
              type="button"
              disabled={monBusy}
              onClick={() => runMonitorAction(() => apiJson("/api/monitoring/test-telegram", { method: "POST" }), "Telegram test triggered.")}
              className="btn-secondary !text-[12px]"
            >
              <Send size={12} /> Test Telegram
            </button>
          </div>
        </div>

        {watches.length === 0 ? (
          <div className="mt-4 rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-4 text-[12.5px] text-[var(--ink-secondary)]">
            No watched suppliers yet. Approve a supplier in Agent 02 or click &ldquo;+ Watch Active Supplier&rdquo;.
          </div>
        ) : (
          <div className="mt-4 space-y-2">
            {watches.map((w: any) => (
              <div
                key={w.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-3 text-[12px]"
              >
                <div>
                  <div className="font-medium">
                    #{w.id} {w.product_name || "Product"} —{" "}
                    <span className="text-[#66c2ff]">{w.primary?.supplier_name || w.primary?.platform}</span>
                  </div>
                  <div className="font-mono-code text-[11px] text-[var(--ink-secondary)]">
                    Baseline: {usd(w.baseline_cost_usd)} · Last: {usd(w.last_cost_usd)} · Status: {w.status} · Backups: {(w.backups || []).length}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <label className="flex items-center gap-1.5 text-[11.5px]">
                    <input
                      type="checkbox"
                      checked={Boolean(w.auto_failover)}
                      onChange={(e) =>
                        runMonitorAction(() =>
                          apiJson("/api/monitoring/toggle-auto-failover", {
                            method: "POST",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ watch_id: w.id, enabled: e.target.checked }),
                          }),
                        )
                      }
                      className="accent-[#0099ff]"
                    />
                    Auto-Failover
                  </label>
                  {(w.backups || []).length > 0 && (
                    <button
                      type="button"
                      onClick={() =>
                        runMonitorAction(() =>
                          apiJson("/api/monitoring/switch-backup", {
                            method: "POST",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ watch_id: w.id, backup_index: 0 }),
                          }),
                        )
                      }
                      className="btn-secondary !py-1 !text-[11px]"
                    >
                      Switch to Backup #2
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}

        {alerts.length > 0 && (
          <div className="mt-3 space-y-1">
            {alerts.slice(0, 5).map((a: any, i: number) => (
              <div key={i} className="flex items-center gap-2 text-[11.5px] text-amber-300">
                <ShieldAlert size={13} /> {a.message}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Phase 3 Automated Orders + Orders List */}
      <div className="grid gap-5 lg:grid-cols-12">
        <form onSubmit={handleCreateOrder} className={`${card} space-y-3 lg:col-span-5`}>
          <div className="flex items-center gap-2 text-[14px] font-medium">
            <Package size={15} /> Place Sample / Customer Order
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className={lbl}>Order Type</label>
              <select className={inp} value={orderType} onChange={(e) => setOrderType(e.target.value as any)}>
                <option value="sample">Sample Order (QC)</option>
                <option value="customer">Customer Order</option>
              </select>
            </div>
            <div>
              <label className={lbl}>Quantity</label>
              <input className={inp} type="number" min={1} value={qty} onChange={(e) => setQty(e.target.value)} />
            </div>
          </div>
          <input className={inp} placeholder="Customer full name" value={custName} onChange={(e) => setCustName(e.target.value)} />
          <input className={inp} placeholder="Street address" value={address} onChange={(e) => setAddress(e.target.value)} />
          <div className="grid grid-cols-3 gap-2">
            <input className={inp} placeholder="City" value={city} onChange={(e) => setCity(e.target.value)} />
            <input className={inp} placeholder="State" value={province} onChange={(e) => setProvince(e.target.value)} />
            <input className={inp} placeholder="ZIP" value={zip} onChange={(e) => setZip(e.target.value)} />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <input className={inp} placeholder="Country (US)" value={country} onChange={(e) => setCountry(e.target.value)} />
            <input className={inp} placeholder="Phone" value={phone} onChange={(e) => setPhone(e.target.value)} />
          </div>
          <button type="submit" disabled={orderBusy} className="btn-blue w-full !text-[12.5px]">
            <CheckCircle2 size={14} /> {orderBusy ? "Submitting..." : "Create Automated Order"}
          </button>
        </form>

        <div className={`${card} lg:col-span-7`}>
          <div className="flex items-center justify-between">
            <h2 className="text-[14px] font-medium">Fulfillment Orders ({orders.length})</h2>
            <button type="button" onClick={loadAll} className="btn-secondary !py-1 !text-[11.5px]">
              <RefreshCw size={12} /> Refresh
            </button>
          </div>
          {orders.length === 0 ? (
            <div className="py-10 text-center text-[12.5px] text-[var(--ink-secondary)]">
              Orders from hosted `/store/*` checkouts, Shopify webhooks, and sample requests appear here.
            </div>
          ) : (
            <div className="mt-3 max-h-80 space-y-2 overflow-auto">
              {orders.map((o: any, i: number) => (
                <div
                  key={o.order_number || i}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-3 text-[12px]"
                >
                  <div>
                    <div className="font-mono-code font-medium text-[#66c2ff]">{o.order_number}</div>
                    <div className="text-[11px] text-[var(--ink-secondary)]">
                      {o.product_name || "Product"} (x{o.quantity || 1}) · {o.platform || "3PL"} · {o.status}
                      {o.tracking_number ? ` · Track: ${o.tracking_number}` : ""}
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    <button
                      type="button"
                      onClick={() => handleSyncOrder(o.order_number)}
                      className="btn-secondary !px-2 !py-1 !text-[11px]"
                    >
                      Sync CJ
                    </button>
                    <a
                      href={`/api/orders/${o.order_number}/export-csv`}
                      className="btn-secondary !px-2 !py-1 !text-[11px]"
                    >
                      CSV
                    </a>
                    <button
                      type="button"
                      onClick={() => handlePushTracking(o.order_number)}
                      className="btn-secondary !px-2 !py-1 !text-[11px]"
                    >
                      Push Shopify
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Bound SKUs */}
      {bindings.length > 0 && (
        <div className={card}>
          <h2 className="text-[14px] font-medium">Product-Supplier SKU Bindings ({bindings.length})</h2>
          <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {bindings.slice(0, 9).map((b: any, i: number) => (
              <div
                key={b.binding_sku || i}
                className="flex items-center justify-between rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-2.5 text-[11.5px]"
              >
                <div className="min-w-0">
                  <div className="truncate font-mono-code text-[#66c2ff]">{b.binding_sku}</div>
                  <div className="truncate text-[var(--ink-secondary)]">{b.product_name || b.channel}</div>
                </div>
                {b.binding_sku && (
                  <a href={`/store/${b.binding_sku}`} target="_blank" rel="noreferrer" className="text-[#66c2ff]">
                    <ExternalLink size={12} />
                  </a>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
