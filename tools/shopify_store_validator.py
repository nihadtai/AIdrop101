"""
Shopify dropship store validator and the auto-discovered store list
===================================================================

``check_store`` reads what the radar reads from a store (the public ``/products.json`` and the
best-selling order) and tells a dropshipping store from a brand's own shop:

- catalogue: a public ``products.json`` with at least 20 products;
- best-selling: the sorted collection answers without 429 (the radar's velocity signal);
- active: a product created or updated in the last 30 days;
- price: at least half of the products priced $10-80 (dropshipping range);
- generic: titles without the store's own name or a ®/™ sign, and at least 4 words on average
  (brand shops name products "The Everyday Tote", dropship stores describe them), and no ®/™ in
  the main vendor names (a registered brand);
- supplier: vendor names of dropshipping apps (CJ, AliExpress, Zendrop, DSers, ...), a hint only.

The verdict is "ok" when catalogue, best-selling, active, price and generic all pass.

Discovered stores
-----------------
``consider_candidates`` takes advertiser domains found in the Meta Ad Library
(``tools.meta_ads_library``), checks the new ones and keeps those with an "ok" verdict in
``data/radar/discovered_stores.json``, at most ``max_discovered_per_category`` per category.
``shopify_tracker`` scans them with the configured stores and treats them as dropship stores.

A kept store is checked again every ``revalidate_days`` and dropped when it fails, or when no
active ad of it was seen for ``drop_after_days_without_ads``. A rejected domain is not checked
again before ``revalidate_days``. Only public pages are read, about one request per store per
second: this costs nothing on Apify.
"""

from __future__ import annotations

import json
import logging
import re
import statistics
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from tools import radar_common
from tools.radar_common import PoliteSession, parse_iso

logger = logging.getLogger(__name__)

MIN_PRODUCTS = 20
PRICE_RANGE = (10.0, 80.0)  # general dropship stores sell many $10-15 items
MIN_PRICE_SHARE = 0.5
MAX_BRANDED_SHARE = 0.2
MIN_TITLE_WORDS = 4.0
ACTIVE_DAYS = 30
SUPPLIER_VENDORS = ("cj", "cjdropshipping", "aliexpress", "zendrop", "dsers", "spocket", "autods", "syncee", "doba")
_TRADEMARK = re.compile("[®™]")
# classify_catalogue: a multi-brand retailer (many vendors, none with half the products) or a
# catalogue this big is no dropship store, unless the products carry a supplier's marks
MULTI_BRAND_VENDORS = 10
MAX_DROPSHIP_PRODUCTS = 2000
MIN_SUPPLIER_EVIDENCE = 0.1
_ALIEXPRESS_SKU = re.compile(r"(?<!\d)\d{1,9}:\d{3,}")  # AliExpress property ids, as DSers imports them
_SHIPS_FROM = re.compile(r"\bship(?:s|ping)?\s*from\b", re.IGNORECASE)

DEFAULTS: Dict[str, Any] = {
    "enabled": True,
    "max_discovered_per_category": 15,
    "max_checks_per_run": 20,
    "revalidate_days": 30,
    "drop_after_days_without_ads": 30,
}

# Advertiser domains that are never a single dropshipping store.
NOT_A_STORE = (
    "amazon.", "amzn.", "walmart.", "target.com", "ebay.", "etsy.", "temu.", "shein.", "aliexpress.",
    "alibaba.", "tiktok.", "facebook.", "fb.", "instagram.", "whatsapp.", "messenger.", "meta.",
    "google.", "youtube.", "youtu.be", "apple.com", "itunes.", "play.google", "bit.ly", "linktr.ee",
    "smartcarting.", "shopmy.", "ltk.", "liketoknow.", "linkin.bio", "beacons.ai", "wa.me", "t.me",
    "pinterest.", "reddit.", "x.com", "twitter.", "spotify.", "microsoft.", "bestbuy.", "costco.",
    "homedepot.", "lowes.", "wayfair.", "kohls.", "macys.", "nordstrom.", "ulta.", "sephora.",
)

_FILE_LOCK = threading.Lock()


def settings() -> Dict[str, Any]:
    return {**DEFAULTS, **(radar_common.load_radar_config().get("shopify", {}).get("discovery") or {})}


# ──────────────────────────── ONE STORE ──────────────────────────────────────

def _price(product: Dict[str, Any]) -> Optional[float]:
    prices = []
    for v in product.get("variants") or []:
        try:
            prices.append(float(v.get("price")))
        except (TypeError, ValueError):
            pass
    return min(prices) if prices else None


def _store_name(domain: str) -> str:
    """"drop-shop.com" -> "drop shop"; "" when too short to search titles for."""
    stem = domain.lower().removeprefix("www.").split(".")[0].replace("-", " ").strip()
    return stem if len(stem) >= 4 else ""


def _most_common(items: List[str], n: int) -> List[Tuple[str, int]]:
    counts: Dict[str, int] = {}
    for x in items:
        if x:
            counts[x] = counts.get(x, 0) + 1
    return sorted(counts.items(), key=lambda kv: -kv[1])[:n]


def fetch_catalogue(
    domain: str, http: PoliteSession, *, pages: int = 1, limit: int = 250
) -> Tuple[int, Optional[List[Dict[str, Any]]]]:
    """
    The store's public ``/products.json``, up to ``pages`` pages of ``limit`` products: the HTTP
    status of the last page asked and the products (``None`` when the first page is not a JSON
    200). A 429 or any other answer ends the reading: nothing more is asked of the store.
    Network errors raise.
    """
    products: List[Dict[str, Any]] = []
    status = 0
    for page in range(1, max(1, pages) + 1):
        r = http.get(f"https://{domain}/products.json?limit={limit}" + (f"&page={page}" if page > 1 else ""))
        status = r.status_code
        if status != 200 or "json" not in r.headers.get("content-type", ""):
            return status, (products if page > 1 else None)
        batch = (r.json() or {}).get("products") or []
        products += [p for p in batch if isinstance(p, dict)]
        if len(batch) < limit:
            break
    return status, products


def check_store(domain: str, http: PoliteSession, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Verdict and measurements of one store; network errors are a result, never raised."""
    now = now or datetime.now(timezone.utc)
    out: Dict[str, Any] = {"domain": domain, "checks": {}, "verdict": "fail"}
    try:
        status, products = fetch_catalogue(domain, http)
    except Exception as err:
        out["error"] = f"{type(err).__name__}: {err}"
        return out
    ok, products = products is not None, products or []
    out["status"] = status
    out["products"] = len(products)
    out["checks"]["catalogue"] = ok and len(products) >= MIN_PRODUCTS
    if not ok:
        return out

    try:
        b = http.get(f"https://{domain}/collections/all/products.json?limit=50&sort_by=best-selling")
        out["best_selling_status"] = b.status_code
        out["checks"]["best_selling"] = b.status_code == 200 and "json" in b.headers.get("content-type", "")
    except Exception as err:
        out["best_selling_status"] = f"error: {type(err).__name__}"
        out["checks"]["best_selling"] = False

    measured = classify_catalogue(products, domain, now)
    out["checks"].update(measured.pop("checks"))
    out.update(measured)
    out["verdict"] = "ok" if all(out["checks"].values()) else "fail"
    return out


def _supplier_marks(product: Dict[str, Any]) -> bool:
    """A supplier app's vendor name, AliExpress variant ids in a SKU, or a "Ships From" option."""
    vendor = str(product.get("vendor") or "").strip().lower()
    if any(s in vendor for s in SUPPLIER_VENDORS):
        return True
    if any(_ALIEXPRESS_SKU.search(str(v.get("sku") or "")) for v in product.get("variants") or [] if isinstance(v, dict)):
        return True
    return any(_SHIPS_FROM.search(str(o.get("name") or "")) for o in product.get("options") or [] if isinstance(o, dict))


def classify_catalogue(
    products: List[Dict[str, Any]], domain: str, now: Optional[datetime] = None, *, total: Optional[int] = None,
) -> Dict[str, Any]:
    """
    What a store's raw ``products.json`` products tell without another request: the ``active``,
    ``price`` and ``generic`` checks and their measurements, and ``kind``:

    * ``dropship`` - all three checks pass on at least ``MIN_PRODUCTS`` products, the catalogue
      (``total``, the store's own count, else the products read) has at most
      ``MAX_DROPSHIP_PRODUCTS``, and it is no multi-brand retailer (``MULTI_BRAND_VENDORS`` vendors
      or more, none with half the products) unless ``MIN_SUPPLIER_EVIDENCE`` of the products carry a
      supplier's marks (``dropship_evidence``);
    * ``brand`` - the titles carry the store's own name or a trademark (``generic`` fails);
    * ``unknown`` - the rest (retailers, inactive stores, other price ranges).
    """
    now = now or datetime.now(timezone.utc)
    out: Dict[str, Any] = {"checks": {}}
    cutoff = now - timedelta(days=ACTIVE_DAYS)
    recent = 0
    for p in products:
        times = [parse_iso(p.get(k)) for k in ("created_at", "updated_at", "published_at")]
        if any(t and t >= cutoff for t in times):
            recent += 1
    out["recent_30d"] = recent
    out["checks"]["active"] = recent > 0

    prices = [x for x in (_price(p) for p in products) if x is not None]
    in_range = sum(1 for x in prices if PRICE_RANGE[0] <= x <= PRICE_RANGE[1])
    out["median_price"] = round(statistics.median(prices), 2) if prices else None
    out["price_share"] = round(in_range / len(prices), 2) if prices else 0.0
    out["checks"]["price"] = out["price_share"] >= MIN_PRICE_SHARE

    name = _store_name(domain)
    titles = [str(p.get("title") or "") for p in products]
    branded = sum(1 for t in titles if _TRADEMARK.search(t) or (name and name in t.lower()))
    out["branded_share"] = round(branded / len(titles), 2) if titles else 0.0
    out["title_words"] = round(statistics.mean(len(t.split()) for t in titles), 1) if titles else 0.0
    vendors = [str(p.get("vendor") or "").strip().lower() for p in products]
    out["top_vendors"] = [v for v, _ in _most_common(vendors, 3)]
    out["checks"]["generic"] = (
        out["branded_share"] <= MAX_BRANDED_SHARE and out["title_words"] >= MIN_TITLE_WORDS
        and not any(_TRADEMARK.search(v) for v in out["top_vendors"])
    )
    out["supplier_share"] = round(
        sum(1 for v in vendors if any(s in v for s in SUPPLIER_VENDORS)) / len(vendors), 2
    ) if vendors else 0.0
    out["sample_titles"] = titles[:3]
    out["all_titles"] = titles

    out["dropship_evidence"] = round(sum(1 for p in products if _supplier_marks(p)) / len(products), 2) \
        if products else 0.0
    top = _most_common(vendors, 1)
    out["vendors"] = len({v for v in vendors if v})
    out["multi_brand"] = out["vendors"] >= MULTI_BRAND_VENDORS and (top[0][1] if top else 0) < 0.5 * len(products)
    size = total if isinstance(total, int) and total >= 0 else len(products)
    if (
        len(products) >= MIN_PRODUCTS and all(out["checks"].values()) and size <= MAX_DROPSHIP_PRODUCTS
        and (not out["multi_brand"] or out["dropship_evidence"] >= MIN_SUPPLIER_EVIDENCE)
    ):
        out["kind"] = "dropship"
    elif titles and not out["checks"]["generic"]:
        out["kind"] = "brand"
    else:
        out["kind"] = "unknown"
    return out


def guess_category(titles: List[str], hint: str = "") -> str:
    """
    The store's category from its product titles: the category it was found for (``hint``) when
    at least 10% of the titles fit it, else the clear leader (20%+ of titles), else "" (no
    category: a bakery found by a kitchen search is not a kitchen store).
    """
    votes = radar_common.category_votes(titles)
    total = max(len(titles), 1)
    if hint and votes.get(hint, 0) / total >= 0.1:
        return hint
    if votes:
        best, n = max(votes.items(), key=lambda kv: kv[1])
        if n / total >= 0.2:
            return best
    return ""


# ──────────────────────────── DISCOVERED STORES ──────────────────────────────

def normalise_domain(value: str) -> str:
    """"https://www.Shop.com/products/x?y" -> "shop.com"; "" when it is not a host name."""
    host = re.sub(r"^[a-z]+://", "", str(value or "").strip().lower()).split("/")[0].split("?")[0].split(":")[0]
    host = host.removeprefix("www.").removeprefix("m.")
    return host if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", host) else ""


def is_candidate_domain(domain: str) -> bool:
    return bool(domain) and not any(domain.startswith(p) or f".{p}" in f".{domain}" for p in NOT_A_STORE)


def _path():
    return radar_common.RADAR_DATA_DIR / "discovered_stores.json"


def load_discovered() -> Dict[str, Any]:
    """``{"stores": {domain: record}, "rejected": {domain: {checked_at, failed}}}``."""
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"stores": {}, "rejected": {}}
    except Exception as e:
        logger.warning(f"discovered_stores.json unreadable, starting over: {e}")
        return {"stores": {}, "rejected": {}}
    data.setdefault("stores", {})
    data.setdefault("rejected", {})
    return data


def _save(data: Dict[str, Any]) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def discovered_domains(category: Optional[str] = None) -> List[str]:
    """Kept stores, all or of one category."""
    if not settings().get("enabled", True):
        return []
    stores = load_discovered()["stores"]
    return sorted(d for d, rec in stores.items() if category is None or rec.get("category") == category)


def discovered_categories() -> Dict[str, str]:
    """domain -> category of every kept store."""
    if not settings().get("enabled", True):
        return {}
    return {d: str(rec.get("category") or "") for d, rec in load_discovered()["stores"].items()}


def dropship_domains(shopify_cfg: Optional[Dict[str, Any]] = None) -> set:
    """``shopify.dropship_stores`` plus the kept discovered stores, lower-case domains."""
    if shopify_cfg is None:
        shopify_cfg = radar_common.load_radar_config().get("shopify", {})
    configured = {normalise_domain(d) for d in shopify_cfg.get("dropship_stores") or []}
    return {d for d in configured if d} | set(discovered_categories())


def _days_since(ts: Optional[str], now: datetime) -> float:
    parsed = parse_iso(ts)
    return float("inf") if parsed is None else (now - parsed).total_seconds() / 86400


def _configured_domains() -> set:
    shopify = radar_common.load_radar_config().get("shopify", {})
    domains = {normalise_domain(d) for d in shopify.get("stores") or []}
    for stores in (shopify.get("categories") or {}).values():
        domains |= {normalise_domain(d) for d in stores}
    return domains


def _summary(res: Dict[str, Any]) -> Dict[str, Any]:
    keys = ("products", "recent_30d", "median_price", "price_share", "title_words", "supplier_share", "top_vendors")
    return {k: res.get(k) for k in keys}


def consider_candidates(
    candidates: Iterable[Dict[str, Any]],
    *,
    http: Optional[PoliteSession] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    ``candidates``: ``{"domain", "category", "ad_started", "ad_url", "page_name"}`` from the Meta
    Ad Library, longest-running ads first. Refreshes ``last_ad_seen`` of kept stores, checks up to
    ``max_checks_per_run`` new domains and keeps the "ok" ones. Returns counts and the added domains.
    """
    cfg = settings()
    now = now or datetime.now(timezone.utc)
    now_iso = now.replace(microsecond=0).isoformat()
    configured = _configured_domains()
    by_domain: Dict[str, Dict[str, Any]] = {}
    for c in candidates:
        domain = normalise_domain(c.get("domain") or c.get("ad_url") or "")
        if domain and is_candidate_domain(domain) and domain not in configured:
            by_domain.setdefault(domain, c)

    summary: Dict[str, Any] = {"candidates": len(by_domain), "checked": 0, "added": [], "rejected": 0, "skipped_full": 0}
    if not cfg.get("enabled", True) or not by_domain:
        return summary

    with _FILE_LOCK:
        data = load_discovered()
    stores, rejected = data["stores"], data["rejected"]
    for domain in by_domain:
        if domain in stores:
            stores[domain]["last_ad_seen"] = now_iso

    to_check = [
        d for d in by_domain
        if d not in stores and _days_since((rejected.get(d) or {}).get("checked_at"), now) >= float(cfg["revalidate_days"])
    ][: int(cfg["max_checks_per_run"])]
    http = http or PoliteSession(min_delay_s=1.0, global_delay_s=0.6, use_browser_ua=False)
    per_category = int(cfg["max_discovered_per_category"])

    for domain in to_check:
        cand = by_domain[domain]
        res = check_store(domain, http, now=now)
        summary["checked"] += 1
        if res["verdict"] != "ok":
            rejected[domain] = {
                "checked_at": now_iso,
                "failed": [k for k, v in res["checks"].items() if not v] or [res.get("error") or "no catalogue"],
            }
            summary["rejected"] += 1
            continue
        category = guess_category(res.get("all_titles") or [], str(cand.get("category") or ""))
        if not category:
            rejected[domain] = {"checked_at": now_iso, "failed": ["category"]}
            summary["rejected"] += 1
            continue
        if sum(1 for rec in stores.values() if rec.get("category") == category) >= per_category:
            summary["skipped_full"] += 1
            continue
        rejected.pop(domain, None)
        stores[domain] = {
            "category": category, "added_at": now_iso, "last_checked": now_iso, "last_ad_seen": now_iso,
            "ad_started": cand.get("ad_started"), "ad_url": cand.get("ad_url"),
            "page_name": cand.get("page_name"), "found_for": cand.get("category"),
            "validator": _summary(res),
        }
        summary["added"].append(domain)

    with _FILE_LOCK:
        latest = load_discovered()
        latest["stores"].update({d: stores[d] for d in summary["added"]})
        for d in by_domain:
            if d in latest["stores"]:
                latest["stores"][d]["last_ad_seen"] = now_iso
        latest["rejected"].update({d: rejected[d] for d in to_check if d in rejected})
        _save(latest)
    if summary["added"]:
        logger.info(f"Dropship stores discovered: {', '.join(summary['added'])}")
    return summary


def refresh(*, http: Optional[PoliteSession] = None, now: Optional[datetime] = None) -> Dict[str, Any]:
    """
    Drop kept stores whose ads were not seen for ``drop_after_days_without_ads``; check again the
    ones last checked ``revalidate_days`` ago (at most ``max_checks_per_run``) and drop those that fail.
    """
    cfg = settings()
    now = now or datetime.now(timezone.utc)
    now_iso = now.replace(microsecond=0).isoformat()
    out: Dict[str, Any] = {"removed": [], "rechecked": 0}
    with _FILE_LOCK:
        data = load_discovered()
    stores = data["stores"]

    for domain, rec in list(stores.items()):
        if not rec.get("pinned") and _days_since(rec.get("last_ad_seen"), now) > float(cfg["drop_after_days_without_ads"]):
            stores.pop(domain)
            data["rejected"][domain] = {"checked_at": now_iso, "failed": ["no_ads"]}
            out["removed"].append(domain)

    due = [
        d for d, rec in sorted(stores.items(), key=lambda kv: str(kv[1].get("last_checked") or ""))
        if _days_since(rec.get("last_checked"), now) >= float(cfg["revalidate_days"])
    ][: int(cfg["max_checks_per_run"])]
    if due:
        http = http or PoliteSession(min_delay_s=1.0, global_delay_s=0.6, use_browser_ua=False)
    for domain in due:
        res = check_store(domain, http, now=now)
        out["rechecked"] += 1
        if res["verdict"] == "ok":
            stores[domain].update(last_checked=now_iso, validator=_summary(res))
        else:
            stores.pop(domain)
            data["rejected"][domain] = {
                "checked_at": now_iso, "failed": [k for k, v in res["checks"].items() if not v] or ["no catalogue"],
            }
            out["removed"].append(domain)

    if out["removed"] or due:
        with _FILE_LOCK:
            latest = load_discovered()
            for d in out["removed"]:
                latest["stores"].pop(d, None)
                latest["rejected"][d] = data["rejected"][d]
            for d in due:
                if d in stores and d in latest["stores"]:
                    latest["stores"][d] = stores[d]
            _save(latest)
    return out


def remove(domain: str) -> bool:
    """Drop a kept store by hand (dashboard); it is not checked again for ``revalidate_days``."""
    domain = normalise_domain(domain)
    with _FILE_LOCK:
        data = load_discovered()
        if domain not in data["stores"]:
            return False
        data["stores"].pop(domain)
        data["rejected"][domain] = {"checked_at": radar_common.utc_now_iso(), "failed": ["removed_by_user"]}
        _save(data)
    return True


def set_pinned(domain: str, pinned: bool) -> bool:
    """Keep a store (dashboard) even when its ads stop: only a failed re-check drops it."""
    domain = normalise_domain(domain)
    with _FILE_LOCK:
        data = load_discovered()
        if domain not in data["stores"]:
            return False
        if pinned:
            data["stores"][domain]["pinned"] = True
        else:
            data["stores"][domain].pop("pinned", None)
        _save(data)
    return True
