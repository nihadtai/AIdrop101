"""
Meta Ad Library: products advertised on Facebook and Instagram
==============================================================

``discover(category)`` searches the Meta Ad Library for active ads of a category (Facebook and
Instagram placements) with the Apify actor ``curious_coder/facebook-ads-library-scraper`` and
turns them into two things:

* **products**: an ad that lands on a Shopify product page (``/products/<handle>``) is looked up
  in the store's public catalogue (``/products.json``, at most ``catalogue_pages`` pages, once per
  store and run), or else read from ``/products/<handle>.json`` (title, price, image, free); a
  store that answers 429 is left alone for the rest of the run (``ProductReader``). Ads of one product
  are merged and recorded as a ``meta_ad`` observation: ``views`` = active ads (with their
  variations), ``posted_at`` = start of the oldest active ad, ``origin`` = the store.
* **stores**: every advertiser domain goes to ``shopify_store_validator.consider_candidates``,
  which keeps the dropshipping stores among them (``data/radar/discovered_stores.json``).

Ads landing elsewhere (a /pages/ funnel, a marketplace, an app) still bring their store as a
candidate, but no product: their headline alone is too vague to name one.

A category is searched at most once per ``ttl_hours``, ``queries_per_run`` queries in turn from
``meta.discovery.queries.<category>``; every query costs ``ads_per_query`` dataset items.

``get_ad_checks(keywords, fetch=...)`` is the ad check of a scored candidate (the ads pillar of
``tools.winning_score``): the Ad Library search of its keyword (all words, active ads, US)
gives the number of active ads (the search's ``total``) and, from the first page of ads (about
30, the actor's smallest unit), the advertisers, how many ads have run for ``long_running_days``
and how many started in the last ``new_days``. Cached in ``ads_cache`` for ``ttl_hours``.

    python -m tools.meta_ads_library --discover kitchen [--max 30]
    python -m tools.meta_ads_library --check "vegetable chopper" "slow feeder bowl"
    python -m tools.meta_ads_library --reread all     # products of the last searches again, free
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import statistics
import sys
import threading
import urllib.parse
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from tools import apify_adapter, radar_common, radar_history, shopify_store_validator
from tools.radar_common import PoliteSession

logger = logging.getLogger(__name__)

DEFAULTS: Dict[str, Any] = {
    "enabled": True,
    "actor": "curious_coder~facebook-ads-library-scraper",
    "country": "US",
    "ads_per_query": 30,
    "queries_per_run": 2,
    "ttl_hours": 168,
    "catalogue_pages": 2,  # of 250 products, read once per advertised store and run
    "retry_after_hours": 12,
    "start_usd": 0.00005,
    "per_result_usd": 0.00075,
    "timeout_s": 300,
    "queries": {},
}

_LOCK = threading.Lock()
_PRODUCT_PATH = re.compile(r"/products/([a-z0-9][a-z0-9\-_%.]*)", re.I)


def discovery_config() -> Dict[str, Any]:
    return {**DEFAULTS, **(radar_common.load_radar_config().get("meta", {}).get("discovery") or {})}


def is_available() -> bool:
    return bool(discovery_config().get("enabled")) and bool(apify_adapter.get_token())


def library_url(query: str, country: str = "US", search_type: str = "keyword_unordered") -> str:
    """Ad Library search of active ads, all ad types and media, by keyword."""
    params = {
        "active_status": "active", "ad_type": "all", "country": country, "q": query,
        "search_type": search_type, "media_type": "all",
    }
    return "https://www.facebook.com/ads/library/?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)


# ──────────────────────────── ONE AD ─────────────────────────────────────────

def _iso_from_unix(value: Any) -> Optional[str]:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        return datetime.fromtimestamp(float(value), tz=timezone.utc).replace(microsecond=0).isoformat()
    return None


def _first_image(snapshot: Dict[str, Any]) -> str:
    for img in snapshot.get("images") or []:
        url = img.get("original_image_url") or img.get("resized_image_url")
        if url:
            return str(url)
    for vid in snapshot.get("videos") or []:
        if vid.get("video_preview_image_url"):
            return str(vid["video_preview_image_url"])
    for card in snapshot.get("cards") or []:
        url = card.get("original_image_url") or card.get("resized_image_url") or card.get("video_preview_image_url")
        if url:
            return str(url)
    return ""


def normalise_ad(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """One actor dataset row -> the fields used here; ``None`` for inactive or unusable rows."""
    if not isinstance(row, dict) or row.get("is_active") is False:
        return None
    snap = row.get("snapshot") or {}
    cards = snap.get("cards") or []
    landing = str(snap.get("link_url") or next((c.get("link_url") for c in cards if c.get("link_url")), "") or "")
    domain = shopify_store_validator.normalise_domain(landing) or shopify_store_validator.normalise_domain(
        str(snap.get("caption") or "")
    )
    platforms = sorted({str(p).lower() for p in row.get("publisher_platform") or []} & {"facebook", "instagram"})
    if not domain or not platforms:
        return None
    body = snap.get("body") or {}
    match = _PRODUCT_PATH.search(urllib.parse.urlsplit(landing).path) if landing else None
    return {
        "ad_id": str(row.get("ad_archive_id") or row.get("ad_id") or ""),
        "page_name": str(snap.get("page_name") or row.get("page_name") or ""),
        "domain": domain,
        "landing": landing,
        "handle": urllib.parse.unquote(match.group(1)).lower() if match else "",
        "started": _iso_from_unix(row.get("start_date")),
        "variations": max(1, int(row.get("collation_count") or 1)),
        "platforms": platforms,
        "headline": str(snap.get("title") or next((c.get("title") for c in cards if c.get("title")), "") or ""),
        "body": str(body.get("text") if isinstance(body, dict) else body or "")[:500],
        "image": _first_image(snap),
        "library_url": str(row.get("ad_library_url") or ""),
    }


def _age_days(iso: Optional[str], now: datetime) -> Optional[float]:
    parsed = radar_common.parse_iso(iso)
    return None if parsed is None else max(0.0, (now - parsed).total_seconds() / 86400)


# ──────────────────────────── PRODUCTS ───────────────────────────────────────

def fetch_shopify_product(
    domain: str, handle: str, http: PoliteSession, *, limited: Optional[set] = None
) -> Optional[Dict[str, Any]]:
    """Title, lowest price and first image of ``/products/<handle>.json``; ``None`` when not Shopify.
    A 429 adds the domain to ``limited``, so the caller leaves the store alone."""
    try:
        r = http.get(f"https://{domain}/products/{urllib.parse.quote(handle)}.json")
        if r.status_code == 429 and limited is not None:
            limited.add(domain)
        if r.status_code != 200 or "json" not in r.headers.get("content-type", ""):
            return None
        product = (r.json() or {}).get("product") or {}
    except Exception as err:
        logger.debug(f"Shopify product {domain}/{handle} not read: {err}")
        return None
    return product_fields(product)


def product_fields(product: Any) -> Optional[Dict[str, Any]]:
    """Title, lowest price and first image of one Shopify product (a page or a catalogue entry)."""
    if not isinstance(product, dict):
        return None
    title = str(product.get("title") or "").strip()
    if not title:
        return None
    prices = []
    for v in product.get("variants") or []:
        try:
            prices.append(float(v.get("price") if isinstance(v, dict) else v))
        except (TypeError, ValueError):
            pass
    image = ""
    for img in [product.get("image")] + list(product.get("images") or []):
        image = img.get("src", "") if isinstance(img, dict) else (img if isinstance(img, str) else "")
        if image:
            break
    if image.startswith("//"):
        image = "https:" + image
    return {"title": title, "price": min(prices) if prices else None, "image": image}


class ProductReader:
    """
    The advertised products of one discovery run. Each store's public catalogue is read once (at
    most ``pages`` pages of 250), and a product page only for a handle the catalogue lacks: many
    stores answer 429 to product pages while the catalogue is open. A store that answers 429 to
    either is not asked again in the run.
    """

    def __init__(self, http: PoliteSession, pages: int):
        self.http, self.pages = http, pages
        self.catalogues: Dict[str, Dict[str, Dict[str, Any]]] = {}
        self.limited: set = set()
        self.from_catalogue = 0

    def _catalogue(self, domain: str) -> Dict[str, Dict[str, Any]]:
        if domain not in self.catalogues:
            try:
                status, products = shopify_store_validator.fetch_catalogue(domain, self.http, pages=self.pages)
            except Exception as err:
                logger.debug(f"Catalogue of {domain} not read: {err}")
                status, products = 0, None
            if status == 429:
                self.limited.add(domain)
            self.catalogues[domain] = {
                str(p.get("handle") or "").lower(): p for p in products or [] if p.get("handle")
            }
        return self.catalogues[domain]

    def read(self, domain: str, handle: str) -> Optional[Dict[str, Any]]:
        if domain in self.limited:
            return None
        found = product_fields(self._catalogue(domain).get(handle.lower()))
        if found:
            self.from_catalogue += 1
            return found
        if domain in self.limited:
            return None
        return fetch_shopify_product(domain, handle, self.http, limited=self.limited)


def product_category(title: str, searched: str) -> str:
    """The category the title names (the searched one when it names it too, or names none)."""
    votes = radar_common.category_votes([title])
    if not votes or searched in votes:
        return searched
    return max(votes.items(), key=lambda kv: kv[1])[0]


# ──────────────────────────── AD LINKS ───────────────────────────────────────
# A ``meta_ad`` observation is keyed by the product page it advertises; its card links to the ad
# itself in the Ad Library. A category snapshot keeps only its last search's ads, so the links
# are kept apart (``data/radar/meta_ad_links/all.json``), product page -> oldest ad's page.

_LINKS_NAMESPACE, _LINKS_KEY = "meta_ad_links", "all"
_LINKS_CACHE: Dict[str, Any] = {"stamp": None, "links": {}}
_LINKS_LOCK = threading.Lock()  # not _LOCK: the discovery holds that one while it records


def _ad_page(ad: Dict[str, Any]) -> str:
    return str(ad.get("library_url") or "") or f"https://www.facebook.com/ads/library/?id={ad['ad_id']}"


def remember_ad_links(ads: List[Dict[str, Any]]) -> int:
    """Keep the Ad Library page of every advertised product (its longest-running ad); returns how
    many products are new. Raises nothing."""
    store = radar_common.SnapshotStore(_LINKS_NAMESPACE)
    try:
        with _LINKS_LOCK:
            links = (store.load(_LINKS_KEY) or {}).get("links") or {}
            before = len(links)
            for ad in sorted((a for a in ads if a.get("handle") and a.get("ad_id")), key=lambda a: a.get("started") or "9999"):
                links.setdefault(f"https://{ad['domain']}/products/{ad['handle']}", _ad_page(ad))
            if len(links) != before:
                store.save(_LINKS_KEY, {"links": links})
            return len(links) - before
    except Exception as err:
        logger.warning(f"Ad links not kept: {err}")
        return 0


def ad_link(product_url: str) -> str:
    """The Ad Library page of the ad behind an advertised product page, or ""."""
    path = radar_common.SnapshotStore(_LINKS_NAMESPACE)._path(_LINKS_KEY)
    try:
        stamp = (str(path), path.stat().st_mtime_ns)
    except OSError:
        return ""
    if stamp != _LINKS_CACHE["stamp"]:
        data = radar_common.SnapshotStore(_LINKS_NAMESPACE).load(_LINKS_KEY) or {}
        _LINKS_CACHE.update(stamp=stamp, links=data.get("links") or {})
    return _LINKS_CACHE["links"].get(product_url, "")


def group_products(ads: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Ads landing on a product page, merged per ``https://<domain>/products/<handle>``."""
    groups: Dict[str, Dict[str, Any]] = {}
    for ad in ads:
        if not ad["handle"]:
            continue
        url = f"https://{ad['domain']}/products/{ad['handle']}"
        g = groups.setdefault(url, {
            "url": url, "domain": ad["domain"], "handle": ad["handle"], "ads": 0, "ad_ids": [],
            "oldest_start": None, "platforms": set(), "pages": set(), "headline": ad["headline"], "image": ad["image"],
        })
        if ad["ad_id"] in g["ad_ids"]:
            continue
        g["ad_ids"].append(ad["ad_id"])
        g["ads"] += ad["variations"]
        g["platforms"].update(ad["platforms"])
        g["pages"].add(ad["page_name"])
        if ad["started"] and (g["oldest_start"] is None or ad["started"] < g["oldest_start"]):
            g["oldest_start"] = ad["started"]
    return groups


# ──────────────────────────── DISCOVERY ──────────────────────────────────────

def _queries_for(category: str, cfg: Dict[str, Any], start: int) -> List[str]:
    queries = list((cfg.get("queries") or {}).get(category) or [f"{category} gadget"])
    n = max(1, int(cfg["queries_per_run"]))
    return [queries[(start + i) % len(queries)] for i in range(min(n, len(queries)))]


def _fetch_ads(queries: List[str], cfg: Dict[str, Any], max_ads: int) -> List[Dict[str, Any]]:
    total = max_ads * len(queries)
    return apify_adapter.run_actor(
        cfg["actor"],
        {"urls": [{"url": library_url(q, cfg["country"])} for q in queries], "count": total,
         "limitPerSource": max_ads, "scrapeAdDetails": False},
        max_charge_usd=float(cfg["start_usd"]) + total * float(cfg["per_result_usd"]),
        start_usd=float(cfg["start_usd"]),
        per_result_usd=float(cfg["per_result_usd"]),
        timeout_s=int(cfg["timeout_s"]),
        purpose="meta_ads_discovery",
    )


def _hours_since(iso: Optional[str], now: datetime) -> float:
    age = _age_days(iso, now)
    return float("inf") if age is None else age * 24


def discover(
    category: str,
    *,
    force: bool = False,
    max_ads: Optional[int] = None,
    http: Optional[PoliteSession] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Search the category's next queries, record the advertised products and offer the advertiser
    domains as dropship stores. Skipped (``{"ran": False, "reason"}``) while the last search is
    younger than ``ttl_hours`` (or failed less than ``retry_after_hours`` ago) unless ``force``.
    Raises nothing: an Apify failure is returned in ``error``.
    """
    cfg = discovery_config()
    now = now or datetime.now(timezone.utc)
    category = category.strip().lower()
    snapshots = radar_common.SnapshotStore("meta_ads")
    with _LOCK:
        state = snapshots.load(category) or {}
        if not force:
            if _hours_since(state.get("fetched_at"), now) < float(cfg["ttl_hours"]):
                return {"ran": False, "reason": "fresh", "category": category}
            if state.get("last_error") and _hours_since(state.get("last_attempt_at"), now) < float(cfg["retry_after_hours"]):
                return {"ran": False, "reason": "retry_later", "category": category, "error": state["last_error"]}
        if not is_available():
            return {"ran": False, "reason": "not_configured", "category": category}

        start = int(state.get("next_query", 0))
        queries = _queries_for(category, cfg, start)
        now_iso = now.replace(microsecond=0).isoformat()
        try:
            rows = _fetch_ads(queries, cfg, int(max_ads or cfg["ads_per_query"]))
        except apify_adapter.ApifyError as err:
            logger.warning(f"Meta Ad Library search failed ({category}): {err}")
            state.update(last_attempt_at=now_iso, last_error=str(err))
            snapshots.save(category, state)
            return {"ran": False, "reason": "error", "category": category, "error": str(err)}

        ads = [ad for ad in (normalise_ad(r) for r in rows) if ad]
        # paid data first: kept even if reading the stores below fails
        state.update({"fetched_at": now_iso, "last_attempt_at": now_iso, "last_error": None, "last_ads": ads})
        snapshots.save(category, state)
        http = http or PoliteSession(min_delay_s=1.0, global_delay_s=0.6, use_browser_ua=False)
        read = _record_products(ads, category, now_iso, http, int(cfg["catalogue_pages"]))

        candidates = sorted(
            ({"domain": a["domain"], "category": category, "ad_started": a["started"],
              "ad_url": a["landing"], "page_name": a["page_name"]} for a in ads),
            key=lambda c: c["ad_started"] or "9999",
        )
        try:
            stores = shopify_store_validator.consider_candidates(candidates, http=http, now=now)
        except Exception as err:
            logger.warning(f"Store discovery failed ({category}): {err}")
            stores = {"error": f"{type(err).__name__}: {err}"}

        state.update({
            "next_query": (start + len(queries)) % max(1, len((cfg.get("queries") or {}).get(category) or [1])),
            "queries": queries,
            "ads": len(ads), "rows": len(rows),
            **read.pop("state"),
        })
        snapshots.save(category, state)
    return {"ran": True, "category": category, "queries": queries, "rows": len(rows), "ads": len(ads),
            **read, "stores": stores}


def _record_products(
    ads: List[Dict[str, Any]], category: str, observed_at: str, http: PoliteSession, pages: int
) -> Dict[str, Any]:
    """Read the advertised products from their stores and record them as ``meta_ad`` observations
    at ``observed_at`` (the time of the paid search). Raises nothing."""
    products = group_products([a for a in ads if shopify_store_validator.is_candidate_domain(a["domain"])])
    remember_ad_links(ads)
    reader = ProductReader(http, pages)
    observations = []
    for url, g in products.items():
        try:
            product = reader.read(g["domain"], g["handle"])
        except Exception as err:  # one odd store must not lose the paid search
            logger.warning(f"Advertised product {url} not read: {err}")
            product = None
        if not product:
            continue
        g.update(title=product["title"], price=product["price"], image=product["image"] or g["image"])
        observations.append({
            "source": "meta_ad", "item_key": url, "observed_at": observed_at, "origin": g["domain"],
            "category": product_category(product["title"], category), "price": product["price"], "title": product["title"],
            "image": g["image"], "url": url, "views": g["ads"], "posted_at": g["oldest_start"],
        })
    try:
        recorded = radar_history.add_observations(observations)
    except Exception as err:
        logger.warning(f"Meta ad observations not recorded ({category}): {err}")
        recorded = 0
    return {
        "products": len(observations), "from_catalogue": reader.from_catalogue,
        "rate_limited": len(reader.limited), "recorded": recorded,
        "state": {
            "from_catalogue": reader.from_catalogue, "rate_limited": sorted(reader.limited),
            "products": [
                {k: (sorted(v) if isinstance(v, set) else v) for k, v in g.items() if k != "ad_ids"}
                for g in products.values() if g.get("title")
            ],
        },
    }


def reread(category: str, *, http: Optional[PoliteSession] = None) -> Dict[str, Any]:
    """
    Read the products of the category's last paid search again (free: store pages only) and
    record those missing, dated at that search; e.g. ads whose product pages answered 429 before
    the catalogue lookup. Recording twice is harmless (``add_observations`` ignores duplicates).
    """
    category = category.strip().lower()
    snapshots = radar_common.SnapshotStore("meta_ads")
    with _LOCK:
        state = snapshots.load(category) or {}
        if not state.get("last_ads") or not state.get("fetched_at"):
            return {"ran": False, "reason": "no_ads", "category": category}
        http = http or PoliteSession(min_delay_s=1.0, global_delay_s=0.6, use_browser_ua=False)
        read = _record_products(state["last_ads"], category, state["fetched_at"], http,
                                int(discovery_config()["catalogue_pages"]))
        state.update(read.pop("state"))
        snapshots.save(category, state)
    return {"ran": True, "category": category, "ads": len(state["last_ads"]), **read}


# ──────────────────────────── AD CHECK OF A CANDIDATE ────────────────────────

CHECK_DEFAULTS: Dict[str, Any] = {
    "enabled": True,
    "actor": "curious_coder~facebook-ads-library-scraper",
    "country": "US",
    # all words anywhere in the ad: 85-95% of the ads were about the product in a test, while the
    # exact phrase missed most of them (a radar query such as "vacuum insulated mug": 3 ads vs 129)
    "search_type": "keyword_unordered",
    # per-URL limit; the actor reads whole pages and passes it by up to 30 ads (10 -> about 30)
    "ads_per_keyword": 10,
    "batch_size": 10,
    "ttl_hours": 72,
    "long_running_days": 14,
    "new_days": 7,
    "start_usd": 0.00005,
    "per_result_usd": 0.00075,
    "timeout_s": 300,
}


def check_config() -> Dict[str, Any]:
    return {**CHECK_DEFAULTS, **(radar_common.load_radar_config().get("meta", {}).get("check") or {})}


def _check_key(keyword: str, cfg: Dict[str, Any]) -> str:
    return f"{cfg['country']}:{cfg['search_type']}:{keyword.strip().lower()}"


def _query_of(row: Dict[str, Any]) -> str:
    """The keyword of the search a dataset row came from (its ``url`` is the input URL)."""
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(str(row.get("url") or "")).query).get("q") or [""]
    return query[0].strip().lower()


def summarise_ads(rows: List[Dict[str, Any]], now: datetime, cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Facts of one keyword search: ``rows`` = its dataset rows (the first page of its ads)."""
    ads: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("is_active") is False:
            continue
        platforms = {str(p).lower() for p in row.get("publisher_platform") or []} & {"facebook", "instagram"}
        if not platforms:
            continue
        ad_id = str(row.get("ad_archive_id") or row.get("ad_id") or len(ads))
        ads[ad_id] = {**row, "_platforms": platforms}
    ages = [
        age for ad in ads.values()
        if (age := _age_days(_iso_from_unix(ad.get("start_date")), now)) is not None
    ]
    pages = Counter(str((ad.get("snapshot") or {}).get("page_name") or ad.get("page_name") or "") for ad in ads.values())
    pages.pop("", None)
    domains = {
        d for ad in ads.values()
        if (d := shopify_store_validator.normalise_domain(str((ad.get("snapshot") or {}).get("link_url") or "")))
    }
    total = max((int(r.get("total") or 0) for r in rows if isinstance(r, dict)), default=0)
    return {
        "active_ads": max(total, len(ads)),
        "sampled": len(ads),
        "advertisers": len(pages),
        "top_advertisers": [name for name, _ in pages.most_common(3)],
        "long_running": sum(1 for a in ages if a >= float(cfg["long_running_days"])),
        "new_ads": sum(1 for a in ages if a <= float(cfg["new_days"])),
        "median_age_days": round(statistics.median(ages), 1) if ages else None,
        "oldest_days": round(max(ages)) if ages else None,
        "platforms": sorted({p for ad in ads.values() for p in ad["_platforms"]}),
        "domains": sorted(domains)[:20],
    }


def _cached_checks(keywords: List[str], cfg: Dict[str, Any], now: datetime) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    from tools.scoring_data import _cache_get_many  # lazy: scoring_data imports the clustering code

    result: Dict[str, Dict[str, Any]] = {}
    missing: List[str] = []
    wanted = list(dict.fromkeys(k.strip().lower() for k in keywords if k and k.strip()))
    hits = _cache_get_many("ads_cache", [_check_key(kw, cfg) for kw in wanted])
    for kw in wanted:
        hit = hits.get(_check_key(kw, cfg))
        age = _age_days(hit["fetched_at"], now) if hit else None
        if age is not None and age * 24 <= float(cfg["ttl_hours"]):
            result[kw] = {**hit["payload"], "fetched_at": hit["fetched_at"],
                          "url": library_url(kw, cfg["country"], cfg["search_type"])}
        else:
            missing.append(kw)
    return result, missing


def missing_ad_checks(
    keywords: List[str], cfg: Optional[Dict[str, Any]] = None, now: Optional[datetime] = None
) -> List[str]:
    """Keywords never checked (or whose check expired): a fetch could still change them."""
    cfg = cfg or check_config()
    if not cfg.get("enabled"):
        return []
    return _cached_checks(keywords, cfg, now or datetime.now(timezone.utc))[1]


def _fetch_checks(batch: List[str], cfg: Dict[str, Any]) -> Tuple[Dict[str, List[Dict[str, Any]]], bool]:
    """Dataset rows per keyword, and whether the run stopped at its item limit."""
    per_kw = int(cfg["ads_per_keyword"])
    count = (per_kw + 30) * len(batch)  # room for the page the actor reads past each URL's limit
    rows = apify_adapter.run_actor(
        cfg["actor"],
        {"urls": [{"url": library_url(kw, cfg["country"], cfg["search_type"])} for kw in batch],
         "count": count, "limitPerSource": per_kw, "scrapeAdDetails": False},
        max_charge_usd=float(cfg["start_usd"]) + count * float(cfg["per_result_usd"]),
        start_usd=float(cfg["start_usd"]),
        per_result_usd=float(cfg["per_result_usd"]),
        timeout_s=int(cfg["timeout_s"]),
        purpose="meta_ads_check",
    )
    by_kw: Dict[str, List[Dict[str, Any]]] = {}
    for row in rows:
        if isinstance(row, dict):
            by_kw.setdefault(_query_of(row), []).append(row)
    return by_kw, len(rows) >= count


def get_ad_checks(
    keywords: List[str], *, fetch: bool, cfg: Optional[Dict[str, Any]] = None, now: Optional[datetime] = None
) -> Dict[str, Dict[str, Any]]:
    """
    ``{keyword: summary + {"fetched_at", "url"}}`` for every keyword with a check (keywords in
    lower case). With ``fetch`` the missing ones are searched (paid, ``meta_ads_check`` cap).
    A keyword without ads is answered with ``active_ads`` 0, unless the run stopped at its item
    limit before reaching it (then it stays missing). Raises nothing.
    """
    from tools.scoring_data import _cache_put

    cfg = cfg or check_config()
    now = now or datetime.now(timezone.utc)
    if not cfg.get("enabled"):
        return {}
    result, missing = _cached_checks(keywords, cfg, now)
    if not fetch or not missing:
        return result
    size = max(1, int(cfg["batch_size"]))
    for start in range(0, len(missing), size):
        batch = missing[start:start + size]
        try:
            by_kw, cut_short = _fetch_checks(batch, cfg)
        except apify_adapter.ApifyError as err:
            logger.warning(f"Meta ad check not fetched: {err}")
            break
        fetched_at = now.replace(microsecond=0).isoformat()
        for kw in batch:
            if kw not in by_kw and cut_short:
                continue
            summary = summarise_ads(by_kw.get(kw, []), now, cfg)
            _cache_put("ads_cache", _check_key(kw, cfg), summary, fetched_at)
            result[kw] = {**summary, "fetched_at": fetched_at, "url": library_url(kw, cfg["country"], cfg["search_type"])}
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Meta Ad Library: FB/IG reklamlarından məhsul və mağaza kəşfi")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--discover", metavar="KATEQORİYA")
    mode.add_argument("--check", nargs="+", metavar="AÇAR_SÖZ", help="namizədin reklam yoxlaması (keşdə yoxdursa ödənişli)")
    mode.add_argument("--reread", nargs="+", metavar="KATEQORİYA",
                      help="son axtarışın reklamlarından məhsulları yenidən oxu (pulsuz; 'all' = hamısı)")
    parser.add_argument("--max", type=int, help="hər sorğu üçün reklam sayı")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        from dotenv import load_dotenv

        load_dotenv(radar_common.PROJECT_ROOT / ".env")
    except ImportError:
        pass
    if args.check:
        checks = get_ad_checks(args.check, fetch=True)
        print(json.dumps(checks, ensure_ascii=False, indent=1, default=str))
        return 0 if checks else 1
    if args.reread:
        cats = args.reread if args.reread != ["all"] else sorted((discovery_config().get("queries") or {}))
        results = [reread(c) for c in cats]
        if any(r.get("recorded") for r in results):
            from tools.product_clusters import update_clusters  # lazy: the radar worker does it after a scan

            results.append({"clusters": update_clusters()})
        print(json.dumps(results, ensure_ascii=False, indent=1, default=str))
        return 0 if any(r.get("ran") for r in results) else 1
    result = discover(args.discover, force=True, max_ads=args.max)
    print(json.dumps(result, ensure_ascii=False, indent=1, default=str))
    return 0 if result.get("ran") else 1


if __name__ == "__main__":
    raise SystemExit(main())
