"""
Winning-product score
=====================

``sales velocity (V) + ad longevity (A) + demand trend (T) + margin (M) - saturation (S)``

Every pillar is a deterministic function of recorded data and returns a ``PillarResult`` with
its evidence. Missing data is reported as ``available=False``; nothing is guessed.
Thresholds live in ``config/radar_sources.json`` -> ``scoring``.

The pillars are combined by ``final_score``, filtered by ``gate_reasons`` and ranked by
``rank_candidates``. Weights are assumptions to be calibrated against real sales.

Agent 1 offers a candidate only when it also passes ``quality_reasons`` (margin found,
score above the configured minimum); ``select_candidates`` completes the
data of the best candidates in small batches until enough pass.

CLI (local data and caches only; ``--enrich N`` makes paid/quota calls for the top N)::

    python -m tools.winning_score --category kitchen --explain
    python -m tools.winning_score --category kitchen --select   # Agent 1's pick from cached data
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import re
import statistics
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from tools import (
    brand_blocklist, economics_config, meta_ads_library, product_screen, radar_common, radar_history,
    scoring_data, shopify_store_validator, source_1688,
)
from tools.cargo_3pl import calculate_1688_yunexpress_landed_cost
from tools.product_clusters import CatalogIndex
from tools.unit_economics import net_profit_at

logger = logging.getLogger(__name__)

DEFAULTS: Dict[str, Any] = {
    "velocity": {
        "window_days": 14,
        "baseline_min_days": 3,      # rank/review comparison point: 3-14 days old, closest to 7
        "baseline_target_days": 7,
        "full_list_min_items": 20,   # only such a scan proves an item was *not* on the list
        "absent_rank": 45,
        "top_rank": 30,
        "stale_hours": 72,
        "cross_platform_bonus": 10,
        # TikTok Shop's top list is read once a week (tools/tiktok_shop_tracker.py)
        "tiktok_stale_hours": 192,
        "tiktok_new_days": 60,       # launched this recently: a new product taking off
        # Meta discovery runs weekly, half of a category's queries a run: a query comes round
        # every 14 days (tools/meta_ads_library.py)
        "meta_stale_hours": 360,
        # TikTok/Instagram hashtags are read weekly (tools/hashtag_tracker.py)
        "social_stale_hours": 192,
        "social_full_views": 1000000,   # plays of the most viewed post for full points (log scale from 10k)
        "social_fresh_days": 30,
    },
    "trend": {
        "enabled": True,
        # Apify FREE-tier prices, checked with scripts/apify_price_check.py
        "actor": "apify~google-trends-scraper",
        "start_usd": 0.00005,
        "per_result_usd": 0.006,
        "geo": "US",
        "time_range": "today 3-m",
        "ttl_hours": 72,
        "batch_size": 20,
        "recent_days": 28,
        "min_points": 45,
        "past_peak_ratio": 0.5,
        "past_peak_factor": 0.6,
        "low_volume_zero_share": 0.3,
        "low_volume_cap": 30,
    },
    "margin": {
        "amazon_to_dtc_uplift": 1.5,
        "tiktok_to_dtc_uplift": 1.5,  # TikTok Shop's average selling price -> own-store price
        "min_margin_multiple": 3.0,
        "low_net_profit_usd": 8.0,
        "low_net_factor": 0.7,
        "catalog_price_band": [0.6, 2.5],
        "catalog_min_stores": 2,
        # when Amazon shows no price: more stores, and their prices must agree
        "catalog_anchorless_min_stores": 3,
        "catalog_anchorless_max_spread": 2.5,
        "max_amazon_price_usd": 60.0,  # above this (Amazon or TikTok Shop price) it is not a dropshipping product
        "ttl_hours": 24,
    },
    "source_1688": {                      # the only cost source: the Amazon/Shopify photo searched on 1688
        "enabled": True,
        "actor": "crawleast~1688-image-search-scraper",
        "start_usd": 0.01,                # run base fee
        "per_image_usd": 0.005,           # image search event
        "max_charge_usd": 0.05,
        "timeout_s": 240,
        "max_results": 8,
        "top_matches": 8,                 # matches looked at; the price is the median of those that agree
        "min_matches": 3,                 # ... at least this many, within max_price_spread of each other
        "max_price_spread": 5.0,
        "max_moq": 10,
        "min_cost_share": 0.02,
        "ttl_hours": 168,
        "parallel_runs": 3,               # image searches of one batch run side by side
        # Gemini reads the listings' titles: only those that are the product count (no key: all count)
        "verify": True,
        "verify_model": "gemini-3.5-flash-lite",
        "verify_batch": 15,               # searches per Gemini call
        "min_verified_matches": 2,        # listings that are the product and agree on a price
        # landed cost (3PL agent, China freight, YunExpress line, duty): config/economics.json
    },
    "saturation": {
        "block_score": 80,  # was 85 while CJ listings were a third component
        "block_min_stores": 10,
        "old_age_days": 180,
        "old_age_trend_below": 40,
        "old_age_points": 20,
        # products that went viral years ago; None = the list in agents.product_research
        "known_saturated": None,
    },
    "ads": {
        "enabled": False,
        "weight": 0.0,
        # Meta Ad Library check of the keyword (tools/meta_ads_library.get_ad_checks), counted in
        # the first ~30 ads of the search; full points at
        "long_running_full": 10,     # ads active for 14+ days (someone keeps paying for them)
        "advertisers_full": 10,      # different advertisers
        "active_ads_full": 300,      # active ads in all (log scale)
        "new_ads_full": 8,           # ads started in the last 7 days (still being scaled)
        # saturation component from the active ads (all-words search): [(at least, points)], highest
        # first; cat water fountain had 7,620, interactive dog toys 918, salt pepper grinder 118
        "saturation_steps": [[5000, 60], [2000, 30]],
    },
    "final": {
        "weights": {"velocity": 0.40, "trend": 0.25, "margin": 0.35},  # "ads" weight lives in the ads block
        "saturation_weight": 0.5,
        "stale_confidence_factor": 0.5,  # a stale pillar counts only this much towards confidence
        # licensed or otherwise unsellable products, in every category / only in one category,
        # where a title with a keep term stays (a foundation brush is a tool, not a cosmetic)
        "exclude_terms": [],
        "exclude_terms_by_category": {},
        "keep_terms_by_category": {},
        # quality bar for an offered product, checked after its data is complete: a margin and
        # a score of at least min_score (a data-coverage minimum was dropped: it never rejected
        # anything the margin and score checks had not already rejected)
        "min_score": 30,
        "require_margin": True,
        # Agent 1 completes the data (1688, Trends) of this many candidates at a time, and of
        # at most enrich_max per run, until it has 3 that pass
        "enrich_batch": 3,
        "enrich_max": 9,
        # rank_key bonus for a product also seen on TikTok Shop, in a TikTok/Instagram video or in a
        # Meta ad (closer to what dropship stores sell than an Amazon-only best seller); 0 = off
        "social_proof_bonus": 10.0,
    },
    # Gemini's dropship fit of the candidates before any paid lookup (tools/product_screen.py)
    "screen": {
        "enabled": True,
        "model": "gemini-3.5-flash-lite",
        "batch_size": 30,
        "max_per_run": 60,   # the first candidates of the queue Agent 1 asks about in a run
        "min_fit": 50,       # below it a candidate is dropped without a lookup
        "drop_flags": ["brand_or_licensed", "adult"],  # dropped whatever the fit
        "examples": 12,      # approved / rejected-with-reason titles shown to the model
    },
    # Daily paid enrichment by the webapp scheduler; off until the Apify account is funded
    "scheduler": {
        "enabled": False,
        "categories": ["electronics", "home", "beauty", "fashion", "kitchen",
                       "fitness", "kids", "pet", "automotive", "outdoor"],
        "top_per_category": 10,
    },
}


def load_scoring_config() -> Dict[str, Any]:
    user = radar_common.load_radar_config().get("scoring", {})
    return {key: {**value, **user.get(key, {})} for key, value in DEFAULTS.items()}


@dataclass
class PillarResult:
    score: Optional[float] = None
    available: bool = False
    partial: bool = False
    stale: bool = False
    reject_reason: str = ""
    evidence: List[Dict[str, Any]] = field(default_factory=list)
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _clip(x: float) -> float:
    return max(0.0, min(1.0, x))


def _ev(source: str, value: str, url: str = "", fetched_at: str = "") -> Dict[str, Any]:
    return {"source": source, "value": value, "url": url, "fetched_at": fetched_at}


# ──────────────────────────── A. SALES VELOCITY ──────────────────────────────

def _with_times(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = [{**r, "_at": radar_common.parse_iso(r.get("observed_at"))} for r in rows]
    return sorted((r for r in out if r["_at"]), key=lambda r: r["_at"])


def _baseline(rows: List[Dict[str, Any]], latest_at: datetime, cfg: Dict[str, Any], value: str) -> Optional[Dict[str, Any]]:
    """The earlier row (with ``value``) whose age is closest to the target inside the window."""
    low, high = float(cfg["baseline_min_days"]), float(cfg["window_days"])
    target = float(cfg["baseline_target_days"])
    aged = [((latest_at - r["_at"]).total_seconds() / 86400, r) for r in rows if r.get(value) is not None]
    aged = [(age, r) for age, r in aged if low <= age <= high]
    return min(aged, key=lambda x: abs(x[0] - target))[1] if aged else None


def _was_absent(scans: List[tuple], latest_at: datetime, cfg: Dict[str, Any]) -> bool:
    """True when the list was fully scanned around the baseline time (so a missing item was not on it)."""
    low, high = float(cfg["baseline_min_days"]), float(cfg["window_days"])
    return any(
        count >= int(cfg["full_list_min_items"]) and low <= (latest_at - at).total_seconds() / 86400 <= high
        for at, count in scans
    )


def _amazon_velocity(
    rows: List[Dict[str, Any]], scans: List[tuple], now: datetime, cfg: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    """Velocity of one Amazon item on one list. ``scans`` = [(time, rows in that scan)] of the list."""
    window = timedelta(days=float(cfg["window_days"]))
    rows = [r for r in _with_times(rows) if now - r["_at"] <= window]
    if not rows:
        return None
    latest = rows[-1]
    top = int(cfg["top_rank"])
    parts: Dict[str, float] = {}
    facts: List[str] = []

    rank = latest.get("rank")
    base = _baseline(rows[:-1], latest["_at"], cfg, "rank")
    base_rank = base["rank"] if base else None
    if base_rank is None and rank and _was_absent(scans, latest["_at"], cfg):
        base_rank = int(cfg["absent_rank"])
    if rank and base_rank:
        parts["rank_gain"] = 35 * _clip(math.log2(base_rank / rank) / 2)
        facts.append(f"rank {base_rank}→{rank}")
    elif rank:
        facts.append(f"rank {rank}")

    review_base = _baseline(rows[:-1], latest["_at"], cfg, "reviews")
    if review_base and latest.get("reviews") is not None:
        days = (latest["_at"] - review_base["_at"]).total_seconds() / 86400
        gained = latest["reviews"] - review_base["reviews"]
        rate = gained / days / max(review_base["reviews"], 20)
        parts["review_rate"] = 25 * _clip(rate / 0.05)
        facts.append(f"+{max(gained, 0)} rəy / {days:.0f} gün")

    pct = latest.get("pct_change")
    if pct:
        parts["mover"] = 20 * _clip(pct / 300)
        facts.append(f"Movers +{pct}%")
    elif latest.get("list_type") == "movers-and-shakers":
        # the actor gives no percentage: the place on the list stands in for it, from 16 points
        # at #1 down to 4 at #50 (on average the 10 that being on the list was worth before)
        place = min(max(int(rank or 50), 1), 50)
        parts["mover"] = 20 * (0.8 - 0.6 * (place - 1) / 49)
        facts.append(f"Movers & Shakers #{place}" if rank else "Movers & Shakers siyahısında")

    scan_days = {at.date() for at, _ in scans if timedelta(0) <= now - at <= window}
    seen_top = {r["_at"].date() for r in rows if r.get("rank") and r["rank"] <= top}
    scan_days |= {r["_at"].date() for r in rows}
    partial = "rank_gain" not in parts and "review_rate" not in parts
    if len(scan_days) >= 2:
        parts["persistence"] = 20 * len(seen_top) / len(scan_days)
        facts.append(f"top-{top}: {len(seen_top)}/{len(scan_days)} gün")
    else:
        partial = True
    if partial and "rank_gain" not in parts and rank:
        parts["level"] = 20 * _clip((int(cfg["absent_rank"]) - rank) / (int(cfg["absent_rank"]) - 1))

    return {
        "score": sum(parts.values()), "parts": parts, "partial": partial, "latest_at": latest["_at"],
        "evidence": _ev("amazon", f"{latest.get('list_type')}: " + ", ".join(facts),
                        latest.get("url") or "", latest.get("observed_at") or ""),
    }


def _shopify_velocity(
    items: List[List[Dict[str, Any]]], published_recently: bool, now: datetime, cfg: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    """Velocity over all Shopify members of a cluster (``items`` = observations per product)."""
    window = timedelta(days=float(cfg["window_days"]))
    top = int(cfg["top_rank"])
    series = [[r for r in _with_times(rows) if now - r["_at"] <= window] for rows in items]
    series = [s for s in series if s]
    if not series:
        return None

    best_rank, best_gain, restocks, top_stores = None, 0.0, 0, set()
    for rows in series:
        latest = rows[-1]
        rank = latest.get("best_rank")
        if rank:
            best_rank = rank if best_rank is None else min(best_rank, rank)
            if rank <= top:
                top_stores.add(latest.get("origin"))
            base = _baseline(rows[:-1], latest["_at"], cfg, "best_rank")
            if base:
                best_gain = max(best_gain, math.log2(base["best_rank"] / rank))
        flags = [r.get("available") for r in rows if r.get("available") is not None]
        restocks += sum(1 for a, b in zip(flags, flags[1:]) if not a and b)

    parts = {
        "rank": 30 * _clip(1 - (best_rank - 1) / 50) if best_rank else 0.0,
        "rank_gain": 30 * _clip(best_gain / 2),
        "stores": 20 * _clip((len(top_stores) - 1) / 3),
        "restock": 10 * _clip(restocks / 2),
        "new": 10.0 if published_recently and top_stores else 0.0,
    }
    latest = max((rows[-1] for rows in series), key=lambda r: r["_at"])
    facts = [f"{len(series)} məhsul"]
    facts.append(f"best-seller #{best_rank}" if best_rank else "best-seller sırası yoxdur")
    if restocks:
        facts.append(f"{restocks} restock")
    days = {r["_at"].date() for rows in series for r in rows}
    return {
        "score": sum(parts.values()), "parts": parts, "partial": best_rank is None or len(days) < 2,
        "latest_at": latest["_at"],
        "evidence": _ev("shopify", ", ".join(facts), latest.get("url") or "", latest.get("observed_at") or ""),
    }


def _tiktok_velocity(items: List[List[Dict[str, Any]]], now: datetime, cfg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    Velocity of the TikTok Shop members of a cluster (``items`` = observations per product). The
    weekly top list already measures sales (units sold in 7 days, revenue growth), so one
    observation is a full signal; the best-selling member speaks for the cluster.
    """
    window = timedelta(days=float(cfg["window_days"]))
    series = [[r for r in _with_times(rows) if now - r["_at"] <= window and r.get("sold") is not None] for rows in items]
    series = [s for s in series if s]
    if not series:
        return None
    best = max(series, key=lambda rows: rows[-1]["sold"])
    latest = best[-1]
    sold, pct, rank = int(latest["sold"]), latest.get("pct_change"), latest.get("rank")
    launched = radar_common.parse_iso(latest.get("posted_at"))
    is_new = launched is not None and (latest["_at"] - launched).days <= int(cfg["tiktok_new_days"])
    weeks = {r["_at"].date() for rows in series for r in rows}
    repeated = len(weeks) >= 2 and (max(weeks) - min(weeks)).days >= 5

    parts = {
        "units": 40 * _clip(math.log10(max(sold, 1) / 100) / 2),   # 100 a week -> 0, 1k -> 20, 10k -> 40
        "growth": 25 * _clip((pct or 0) / 200),
        "rank": 15 * _clip(1 - (int(rank) - 1) / 25) if rank else 0.0,
        "new": 10.0 if is_new else 0.0,
        "persistence": 10.0 if repeated else 0.0,
    }
    facts = [f"TikTok Shop #{rank}" if rank else "TikTok Shop", f"7 gündə {sold:,} satış"]
    if pct is not None:
        facts.append(f"gəlir {pct:+d}%")
    if is_new:
        facts.append(f"{launched.date().isoformat()} satışa çıxıb")
    if len(series) > 1:
        facts.append(f"{len(series)} satıcı")
    if repeated:
        facts.append(f"{len(weeks)} həftə siyahıda")
    from tools.tiktok_shop_tracker import product_url  # lazy: the tracker imports the Apify client

    # rebuilt here so rows saved with the actor's link (it opens the TikTok home page) link the product too
    url = product_url(latest["item_key"], latest.get("title") or "") if latest.get("item_key") else latest.get("url") or ""
    return {
        "score": sum(parts.values()), "parts": parts, "partial": False, "latest_at": latest["_at"],
        "stale_hours": float(cfg["tiktok_stale_hours"]),
        "evidence": _ev("tiktok_shop", ", ".join(facts), url, latest.get("observed_at") or ""),
    }


def _meta_ad_velocity(items: List[List[Dict[str, Any]]], now: datetime, cfg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    Velocity of the products a cluster has in the Meta Ad Library discovery (``items`` =
    observations per advertised product page): how many active ads (with their variations)
    push it, how long the oldest has run, how many stores advertise it, and whether it was
    advertised again in a later search. An advertiser keeps paying only for ads that sell.
    """
    window = timedelta(days=float(cfg["window_days"]))
    series = [[r for r in _with_times(rows) if now - r["_at"] <= window] for rows in items]
    series = [s for s in series if s]
    if not series:
        return None
    latest_rows = [rows[-1] for rows in series]
    ads = sum(max(int(r.get("views") or 1), 1) for r in latest_rows)
    ages = [
        (r["_at"] - started).total_seconds() / 86400
        for r in latest_rows if (started := radar_common.parse_iso(r.get("posted_at")))
    ]
    oldest = max(ages, default=None)
    stores = {r.get("origin") for r in latest_rows if r.get("origin")}
    dates = {r["_at"].date() for rows in series for r in rows}
    repeated = len(dates) >= 2 and (max(dates) - min(dates)).days >= 3

    parts = {
        "ads": 40 * _clip((ads - 1) / 9),                   # 10 active ads -> full
        "longevity": 30 * _clip((oldest or 0) / 30),        # running for a month -> full
        "stores": 15 * _clip((len(stores) - 1) / 2),
        "persistence": 15.0 if repeated else 0.0,
    }
    facts = [f"Meta reklamı: {ads} aktiv reklam"]
    if oldest is not None:
        facts.append(f"ən köhnəsi {oldest:.0f} gündür aktiv")
    if len(stores) > 1:
        facts.append(f"{len(stores)} mağaza reklam verir")
    if repeated:
        facts.append(f"{len(dates)} axtarışda görünüb")
    best = max(latest_rows, key=lambda r: int(r.get("views") or 0))
    latest = max(latest_rows, key=lambda r: r["_at"])
    return {
        "score": sum(parts.values()), "parts": parts, "partial": not repeated, "latest_at": latest["_at"],
        "stale_hours": float(cfg["meta_stale_hours"]),
        "evidence": _ev("meta_ad", ", ".join(facts), _ad_url(best), best.get("observed_at") or ""),
    }


def _ad_url(row: Dict[str, Any]) -> str:
    """A ``meta_ad`` observation's ad in the Ad Library; its product page when the ad is not known."""
    return meta_ads_library.ad_link(row.get("item_key") or "") or row.get("url") or ""


SOCIAL_SOURCES = ("tiktok_video", "instagram_post")
# where dropship stores sell and advertise: a product seen there earns final.social_proof_bonus
SOCIAL_PROOF_SOURCES = {"tiktok_shop", *SOCIAL_SOURCES, "meta_ad"}
_SOCIAL_LABELS = {"tiktok_video": ("TikTok", "video"), "instagram_post": ("Instagram", "post")}
# a platform counts once towards the cross-platform bonus (a TikTok Shop best seller and a
# viral TikTok video are both TikTok)
PLATFORM_OF = {
    "amazon": "amazon", "shopify": "shopify", "tiktok_shop": "tiktok", "tiktok_video": "tiktok",
    "instagram_post": "instagram", "meta_ad": "meta",
}


SOURCE_LABELS = {
    "amazon": "Amazon", "shopify": "Shopify", "tiktok_shop": "TikTok Shop", "tiktok_video": "TikTok",
    "instagram_post": "Instagram", "meta_ad": "Meta", "meta_ads": "Meta",
}


def source_badges(pillars: Dict[str, Any]) -> List[Dict[str, str]]:
    """
    One badge per place a product was seen, for the cards: ``{"source", "label", "value", "url"}``
    of every velocity side (ranking list, best sellers, viral posts, advertised store pages), then
    Meta when the Ad Library check found active ads. ``pillars`` holds ``PillarResult``s or their dicts.
    """
    def part(name: str) -> Dict[str, Any]:
        p = pillars.get(name) or {}
        return p.to_dict() if isinstance(p, PillarResult) else p

    out: List[Dict[str, str]] = []
    for e in part("velocity").get("evidence") or []:
        if e.get("source") in SOURCE_LABELS and all(b["source"] != e["source"] for b in out):
            out.append({"source": e["source"], "label": SOURCE_LABELS[e["source"]],
                        "value": e.get("value") or "", "url": e.get("url") or ""})
    ads = part("ads")
    if ads.get("available") and (ads.get("details") or {}).get("active_ads") and not any(b["label"] == "Meta" for b in out):
        e = (ads.get("evidence") or [{}])[0]
        out.append({"source": e.get("source") or "meta_ads", "label": "Meta",
                    "value": e.get("value") or "", "url": e.get("url") or ""})
    return out


def _views_text(n: int) -> str:
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.0f}k" if n >= 1e3 else str(n)


def _social_velocity(
    source: str, items: List[List[Dict[str, Any]]], now: datetime, cfg: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    """
    Velocity of a cluster's viral posts on one platform (``items`` = observations per post):
    plays of the most viewed post, how many creators show the product, how fresh the newest
    post is, and whether it keeps showing up in later runs. Attention, not sales: at most 85,
    and partial while a single creator shows it.
    """
    window = timedelta(days=float(cfg["window_days"]))
    series = [[r for r in _with_times(rows) if now - r["_at"] <= window] for rows in items]
    series = [s for s in series if s]
    if not series:
        return None
    latest_rows = [rows[-1] for rows in series]
    best = max(latest_rows, key=lambda r: int(r.get("views") or 0))
    views = int(best.get("views") or 0)
    creators = {r.get("origin") or r["item_key"] for r in latest_rows}
    ages = [(now - posted).total_seconds() / 86400 for r in latest_rows if (posted := radar_common.parse_iso(r.get("posted_at")))]
    newest = min(ages, default=None)
    dates = {r["_at"].date() for rows in series for r in rows}
    repeated = len(dates) >= 2 and (max(dates) - min(dates)).days >= 3
    full = max(float(cfg["social_full_views"]), 100000.0)

    parts = {
        "views": 35 * _clip(math.log10(max(views, 1) / 10000) / math.log10(full / 10000)),
        "creators": 25 * _clip((len(creators) - 1) / 4),     # 5 creators -> full
        "fresh": 15 * _clip(1 - (newest if newest is not None else 1e9) / float(cfg["social_fresh_days"])),
        "persistence": 10.0 if repeated else 0.0,
    }
    platform, noun = _SOCIAL_LABELS[source]
    facts = [f"{platform}: {len(series)} {noun}", f"ən çoxu {_views_text(views)} baxış"]
    if len(creators) > 1:
        facts.append(f"{len(creators)} yaradıcı")
    if newest is not None:
        facts.append(f"ən yenisi {newest:.0f} gün əvvəl")
    if repeated:
        facts.append(f"{len(dates)} skanda görünüb")
    latest = max(latest_rows, key=lambda r: r["_at"])
    return {
        "score": sum(parts.values()), "parts": parts, "partial": len(creators) < 2, "latest_at": latest["_at"],
        "stale_hours": float(cfg["social_stale_hours"]), "platform": PLATFORM_OF[source],
        "evidence": _ev(source, ", ".join(facts), best.get("url") or "", best.get("observed_at") or ""),
    }


def velocity_pillar(
    observations: List[Dict[str, Any]],
    scans_by_origin: Dict[str, List[tuple]],
    published_recently: bool,
    cfg: Dict[str, Any],
    now: Optional[datetime] = None,
) -> PillarResult:
    now = now or datetime.now(timezone.utc)
    amazon: Dict[tuple, List[Dict[str, Any]]] = {}
    by_source: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        "tiktok_shop": {}, "meta_ad": {}, "shopify": {}, **{s: {} for s in SOCIAL_SOURCES},
    }
    for row in observations:
        if row["source"] == "amazon":
            amazon.setdefault((row["item_key"], row.get("origin") or ""), []).append(row)
        elif row["source"] in by_source:
            by_source[row["source"]].setdefault(row["item_key"], []).append(row)

    a_results = [
        r for (_, origin), rows in amazon.items()
        if (r := _amazon_velocity(rows, scans_by_origin.get(origin, []), now, cfg))
    ]
    a = max(a_results, key=lambda r: r["score"], default=None)
    t = _tiktok_velocity(list(by_source["tiktok_shop"].values()), now, cfg)
    social = [_social_velocity(s, list(by_source[s].values()), now, cfg) for s in SOCIAL_SOURCES]
    m = _meta_ad_velocity(list(by_source["meta_ad"].values()), now, cfg)
    s = _shopify_velocity(list(by_source["shopify"].values()), published_recently, now, cfg)
    for result, platform in ((a, "amazon"), (t, "tiktok"), (m, "meta"), (s, "shopify")):
        if result:
            result["platform"] = platform
    sides = [x for x in (a, t, *social, m, s) if x]
    if not sides:
        return PillarResult()

    lead = max(sides, key=lambda r: r["score"])
    cross = len({r["platform"] for r in sides}) >= 2
    score = lead["score"] + (float(cfg["cross_platform_bonus"]) if cross else 0.0)
    # stale only when no platform has a recent enough reading (TikTok is read weekly)
    fresh = any(
        now - r["latest_at"] <= timedelta(hours=float(r.get("stale_hours") or cfg["stale_hours"])) for r in sides
    )
    return PillarResult(
        score=round(min(100.0, score), 1),
        available=True,
        partial=lead["partial"],
        stale=not fresh,
        evidence=[r["evidence"] for r in sides],
        details={"parts": {k: round(v, 1) for k, v in lead["parts"].items()}, "cross_platform": cross},
    )


# ──────────────────────────── B. AD LONGEVITY ────────────────────────────────

def _ads_score(long_running: int, advertisers: int, active: int, new: int, cfg: Dict[str, Any]) -> Dict[str, float]:
    return {
        "long_running": 35 * _clip(long_running / float(cfg["long_running_full"])),
        "advertisers": 25 * _clip((advertisers - 1) / max(float(cfg["advertisers_full"]) - 1, 1)),
        "volume": 20 * _clip(math.log10(max(active, 1)) / math.log10(max(float(cfg["active_ads_full"]), 10))),
        "new": 20 * _clip(new / float(cfg["new_ads_full"])),
    }


def ads_pillar(
    check: Optional[Dict[str, Any]],
    observations: List[Dict[str, Any]],
    cfg: Dict[str, Any],
    now: Optional[datetime] = None,
    long_running_days: float = 14,
    new_days: float = 7,
) -> PillarResult:
    """
    Ads on Facebook and Instagram. ``check`` = the Meta Ad Library check of the keyword
    (``meta_ads_library.get_ad_checks``): ads that run for weeks are ads that pay, several
    advertisers mean a market, new ads mean it is still being scaled. Without a check the
    cluster's own ``meta_ad`` observations (Meta discovery) stand in, as a partial result; so do
    they when the keyword check found no ad, since the product's own ad was seen.
    """
    now = now or datetime.now(timezone.utc)
    latest = [
        r for r in _latest_value(observations, "meta_ad", "observed_at").values()
        if (at := radar_common.parse_iso(r["observed_at"])) and now - at <= timedelta(days=14)
    ]
    if check is not None and (int(check.get("active_ads") or 0) or not latest):
        active, advertisers = int(check.get("active_ads") or 0), int(check.get("advertisers") or 0)
        long_running, new = int(check.get("long_running") or 0), int(check.get("new_ads") or 0)
        parts = _ads_score(long_running, advertisers, active, new, cfg) if active else {}
        if active:
            sampled = int(check.get("sampled") or 0)
            facts = [f"{active:,} aktiv reklam (FB/IG)"]
            if sampled:
                facts.append(f"ilk {sampled} reklamda {advertisers} reklamçı, {long_running} reklam "
                             f"{long_running_days:g}+ gündür, {new} reklam son {new_days:g} gündə başlayıb")
            if check.get("oldest_days") is not None:
                facts.append(f"ən uzunu {check['oldest_days']} gün")
            text = ", ".join(facts)
        else:
            text = "Meta Ad Library-də bu açar sözlə aktiv reklam yoxdur"
        return PillarResult(
            score=round(sum(parts.values()), 1), available=True,
            evidence=[_ev("meta_ads", text, check.get("url") or "", check.get("fetched_at") or "")],
            details={"parts": {k: round(v, 1) for k, v in parts.items()}, "active_ads": active,
                     "advertisers": advertisers, "long_running": long_running, "new_ads": new,
                     "median_age_days": check.get("median_age_days"),
                     "top_advertisers": check.get("top_advertisers") or []},
        )

    if not latest:
        return PillarResult(details={"note": "Reklam yoxlanılmayıb"})
    ages = {
        r["item_key"]: (now - started).total_seconds() / 86400
        for r in latest if (started := radar_common.parse_iso(r.get("posted_at")))
    }
    ads = {r["item_key"]: max(int(r.get("views") or 1), 1) for r in latest}
    long_running = sum(n for key, n in ads.items() if ages.get(key, 0) >= long_running_days)
    new = sum(n for key, n in ads.items() if key in ages and ages[key] <= new_days)
    stores = {r.get("origin") for r in latest if r.get("origin")}
    parts = _ads_score(long_running, len(stores), sum(ads.values()), new, cfg)
    text = f"Meta kəşfində {sum(ads.values())} aktiv reklam, {len(stores)} mağaza"
    if ages:
        text += f", ən uzunu {max(ages.values()):.0f} gün"
    best = max(latest, key=lambda r: int(r.get("views") or 0))
    return PillarResult(
        score=round(sum(parts.values()), 1), available=True, partial=True,
        evidence=[_ev("meta_ad", text, _ad_url(best), best.get("observed_at") or "")],
        details={"parts": {k: round(v, 1) for k, v in parts.items()}, "active_ads": sum(ads.values()),
                 "advertisers": len(stores), "long_running": long_running, "new_ads": new},
    )


# ──────────────────────────── C. DEMAND TREND ────────────────────────────────

def trend_pillar(trend: Optional[Dict[str, Any]], keyword: str, cfg: Dict[str, Any]) -> PillarResult:
    """
    ``ratio`` = mean of the last 28 days / mean of the days before; 0.8x -> 0, 2.0x -> 100.

    Google normalises every query to a 0-100 scale, so absolute volume is unknown. Many zero
    days are the only visible sign of a low-volume query.
    """
    series = (trend or {}).get("series") or []
    recent_days = int(cfg["recent_days"])
    if len(series) < int(cfg["min_points"]) or max(series) <= 0:
        return PillarResult(details={"keyword": keyword})

    recent = statistics.mean(series[-recent_days:])
    prior = statistics.mean(series[:-recent_days])
    ratio = recent / prior if prior > 0 else (2.0 if recent > 0 else 0.0)
    score = 100 * _clip((ratio - 0.8) / 1.2)

    flags: List[str] = []
    weekly = [statistics.mean(series[i:i + 7]) for i in range(len(series) - 6)]  # one-day spikes smoothed
    if recent / max(weekly) < float(cfg["past_peak_ratio"]):
        score *= float(cfg["past_peak_factor"])
        flags.append("pik keçib")
    zero_share = sum(1 for v in series if v == 0) / len(series)
    if zero_share >= float(cfg["low_volume_zero_share"]):
        score = min(score, float(cfg["low_volume_cap"]))
        flags.append("aşağı axtarış həcmi")

    text = f"'{keyword}': son {recent_days} gün əvvəlkinə nisbətən {ratio:.2f}x"
    if flags:
        text += " (" + ", ".join(flags) + ")"
    return PillarResult(
        score=round(score, 1), available=True,
        evidence=[_ev("google_trends", text, trend.get("url", ""), trend.get("fetched_at", ""))],
        details={"keyword": keyword, "ratio": round(ratio, 2), "flags": flags},
    )


# ──────────────────────────── D. MARGIN ──────────────────────────────────────

def _market_price(retail: Optional[Dict[str, Any]]) -> tuple:
    """The marketplace price behind a retail price (Amazon first, else TikTok Shop) and its name."""
    retail = retail or {}
    if retail.get("amazon_price"):
        return float(retail["amazon_price"]), "Amazon"
    if retail.get("tiktok_price"):
        return float(retail["tiktok_price"]), "TikTok Shop"
    return None, ""


def _matches_text(supplier: Dict[str, Any]) -> str:
    """"5 oxşar şəklin" or, when some matches disagreed on the price, "8 nəticədən qiyməti uyğun 5 şəklin";
    for checked listings "8 nəticədən eyni məhsul olan 3 elanın"."""
    matches, results = supplier.get("matches"), supplier.get("results")
    if supplier.get("verified"):
        return f"{results} nəticədən eyni məhsul olan {matches} elanın"
    if results and results > matches:
        return f"{results} nəticədən qiyməti uyğun {matches} şəklin"
    return f"{matches} oxşar şəklin"


def retail_floor_usd(cfg: Dict[str, Any], country: str = "US") -> float:
    """
    The lowest retail price at which a 1688 product can still reach ``min_margin_multiple``: the
    landed cost of a ¥1 product (China freight, 3PL fee, YunExpress line) times the multiple.
    Below it no supplier can give a margin, so no 1688 search is bought for it. The fallback FX
    rate is used (no network), 2 % lower to stay on the safe side of the live rate.
    """
    landed = calculate_1688_yunexpress_landed_cost(
        1.0, fx_cny_per_usd=economics_config.fx_fallback(), target_country=country
    )["cost_breakdown"]["total_landed_cost_usd"]
    return round(float(cfg["min_margin_multiple"]) * float(landed) * 0.98, 2)


def margin_pillar(
    retail: Optional[Dict[str, Any]],
    supplier: Optional[Dict[str, Any]],
    cfg: Dict[str, Any],
    fetched_at: str = "",
    *,
    min_retail: Optional[float] = None,
) -> PillarResult:
    """
    ``retail`` = {"price", "source", "url"}; ``supplier`` = a 1688 estimate
    (``source_1688.estimate_supplier``). A 1688 cost is always an estimate, never verified.
    Without a margin ``details["missing"]`` says what was missing: "retail" or "supplier".
    ``min_retail`` (``retail_floor_usd``): without a supplier, a retail price below it is
    rejected, since no supplier could give it a margin.
    """
    details: Dict[str, Any] = {
        "retail_price_usd": (retail or {}).get("price"),
        "retail_source": (retail or {}).get("source"),
        "margin_verified": False,
    }
    market_price, market = _market_price(retail)
    cap = float(cfg["max_amazon_price_usd"])
    too_expensive = (
        f"{market} qiyməti dropship aralığından yuxarıdır (${market_price:.2f} > ${cap:g})"
        if market_price and market_price > cap else ""
    )
    if not retail or not supplier:
        details["missing"] = "retail" if not retail else "supplier"
        reject = too_expensive
        if retail and min_retail and float(retail["price"]) < min_retail:
            details["retail_floor_usd"] = min_retail
            reject = reject or (
                f"satış qiyməti marja üçün aşağıdır (${float(retail['price']):.2f} < ${min_retail:.2f})"
            )
        return PillarResult(reject_reason=reject, details=details)

    shipping = float(supplier["extras_usd"])  # China freight, 3PL fee, YunExpress line, duty
    price, cost = float(retail["price"]), float(supplier["cost"])
    landed = round(cost + shipping, 2)
    multiple = round(price / landed, 2)
    net = net_profit_at(price, landed)
    score = 100 * _clip((multiple - 2.0) / 3.0)
    if net < float(cfg["low_net_profit_usd"]):
        score *= float(cfg["low_net_factor"])

    minimum = float(cfg["min_margin_multiple"])
    details.update(
        landed_cost_usd=landed, margin_multiple=multiple, net_profit_usd=net,
        cost_source="1688",
        supplier_hint={"offer_id": supplier.get("pid"), "url": supplier.get("url"), "cost": cost},
    )
    cost_text = (
        f"1688 təxmini: {_matches_text(supplier)} medianı ¥{supplier['price_cny']:g} = ${cost:.2f}, "
        f"üstəgəl Çin daxili çatdırılma, 3PL agent haqqı və YunExpress ${shipping:.2f} = {multiple}x"
    )
    return PillarResult(
        score=round(score, 1), available=True,
        partial=retail.get("source") in ("amazon_estimate", "tiktok_estimate"),
        reject_reason=too_expensive or (f"marja aşağıdır ({multiple}x < {minimum:g}x)" if multiple < minimum else ""),
        evidence=[
            _ev(retail["source"], f"satış ${price:.2f}", retail.get("url", ""), fetched_at),
            _ev("1688", cost_text, supplier.get("url") or "", fetched_at),
        ],
        details=details,
    )


# ──────────────────────────── E. SATURATION (PENALTY) ────────────────────────

def _step(value: Optional[int], steps: List[tuple]) -> Optional[int]:
    """``steps`` = [(threshold, points)] descending; ``None`` input stays unknown."""
    if value is None:
        return None
    return next((points for threshold, points in steps if value >= threshold), 0)


def saturation_pillar(
    *,
    store_count: Optional[int],
    amazon_reviews: Optional[int],
    age_days: Optional[float],
    trend_score: Optional[float],
    internal_users: Optional[int],
    known_saturated: bool,
    cfg: Dict[str, Any],
    meta_ads: Optional[int] = None,
    meta_ads_steps: Optional[List[List[int]]] = None,
) -> PillarResult:
    components = {
        "stores": _step(store_count, [(10, 90), (5, 60), (3, 30)]),
        "amazon_reviews": _step(amazon_reviews, [(25000, 90), (5000, 60), (500, 25)]),
        "internal_users": _step(internal_users, [(20, 60), (5, 30)]),
        # many advertisers already fight over the product (Meta Ad Library check)
        "meta_ads": _step(meta_ads, [tuple(s) for s in meta_ads_steps or []]) if meta_ads_steps else None,
    }
    present = [v for v in components.values() if v is not None]
    score = 0.6 * max(present) + 0.4 * statistics.mean(present) if present else 0.0

    old = (
        age_days is not None and age_days > float(cfg["old_age_days"])
        and trend_score is not None and trend_score < float(cfg["old_age_trend_below"])
    )
    if old:
        components["age"] = int(cfg["old_age_points"])
        score = min(100.0, score + components["age"])
    if not present and not old:
        return PillarResult(reject_reason="doymuş məhsul siyahısındadır" if known_saturated else "")

    reject = ""
    if known_saturated:
        reject = "doymuş məhsul siyahısındadır"
    elif store_count is not None and store_count >= int(cfg["block_min_stores"]):
        reject = f"artıq çox mağaza satır ({store_count} mağaza)"
    elif score >= float(cfg["block_score"]):
        reject = f"doyma balı yüksəkdir ({score:.0f})"

    facts = []
    if store_count is not None:
        facts.append(f"{store_count} izlənən mağaza satır")
    if amazon_reviews is not None:
        facts.append(f"Amazon {amazon_reviews} rəy")
    if components.get("meta_ads"):
        facts.append(f"Meta-da {meta_ads:,} aktiv reklam")
    if internal_users:
        facts.append(f"{internal_users} istifadəçiyə göstərilib")
    return PillarResult(
        score=round(score, 1), available=True, reject_reason=reject,
        evidence=[_ev("radar", ", ".join(facts))],
        details={"components": {k: v for k, v in components.items() if v is not None}},
    )


# ──────────────────────────── COLLECTING THE INPUTS ──────────────────────────

def _load_cluster(conn, cluster_id: str) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM clusters WHERE cluster_id = ?", (cluster_id,)).fetchone()
    if row is None:
        return None
    cluster = dict(row)
    cluster["observations"] = [dict(r) for r in conn.execute(
        """
        SELECT o.* FROM cluster_members m
        JOIN observations o ON o.source = m.source AND o.item_key = m.item_key
        WHERE m.cluster_id = ? ORDER BY o.observed_at
        """,
        (cluster_id,),
    )]
    return cluster


def _load_scans(conn, origins: List[str]) -> Dict[str, List[tuple]]:
    scans: Dict[str, List[tuple]] = {}
    for origin in origins:
        rows = conn.execute(
            "SELECT observed_at, COUNT(*) AS n FROM observations WHERE origin = ? GROUP BY observed_at", (origin,)
        )
        scans[origin] = [(at, r["n"]) for r in rows if (at := radar_common.parse_iso(r["observed_at"]))]
    return scans


def _published_recently(conn, observations: List[Dict[str, Any]], now: datetime, days: float) -> bool:
    for origin, title in {(r.get("origin"), r.get("title")) for r in observations if r["source"] == "shopify"}:
        row = conn.execute(
            "SELECT MAX(published_at) AS p FROM catalog_index WHERE store = ? AND title = ?", (origin, title)
        ).fetchone()
        published = radar_common.parse_iso(row["p"]) if row else None
        if published and now - published <= timedelta(days=days):
            return True
    return False


def _latest_value(observations: List[Dict[str, Any]], source: str, name: str) -> Dict[str, Dict[str, Any]]:
    """Latest row that has ``name``, per item (observations are oldest first)."""
    latest: Dict[str, Dict[str, Any]] = {}
    for row in observations:
        if row["source"] == source and row.get(name) is not None:
            latest[row["item_key"]] = row
    return latest


def _retail_price(
    observations: List[Dict[str, Any]], query: str, catalog: scoring_data.CatalogPrices, cfg: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    """
    Own Shopify price, else matching catalogue products, else the Amazon price with an uplift.
    Without an Amazon price the TikTok Shop price (the week's average selling price) is the
    anchor in its place (``tiktok_estimate``). Without either, the catalogue still counts if
    enough stores agree on one price.
    The supplier cost is never used: a retail price derived from it would make every margin look good.
    """
    own = [r for r in _latest_value(observations, "shopify", "price").values() if r["price"] > 0]
    amazon = [r for r in _latest_value(observations, "amazon", "price").values() if r["price"] > 0]
    tiktok = [r for r in _latest_value(observations, "tiktok_shop", "price").values() if r["price"] > 0]
    # the store page an ad (Meta discovery) or a post's link (TikTok, Instagram) leads to
    landing = [
        r for source in ("meta_ad", *SOCIAL_SOURCES)
        for r in _latest_value(observations, source, "price").values() if r["price"] > 0
    ]
    anchor = statistics.median(r["price"] for r in amazon) if amazon else None
    tiktok_price = round(statistics.median(r["price"] for r in tiktok), 2) if tiktok else None
    if own:
        return {"price": round(statistics.median(r["price"] for r in own), 2), "source": "shopify",
                "url": own[0].get("url") or "", "amazon_price": anchor, "tiktok_price": tiktok_price}
    if landing:
        return {"price": round(statistics.median(r["price"] for r in landing), 2), "source": "store_landing",
                "url": landing[0].get("url") or "", "amazon_price": anchor, "tiktok_price": tiktok_price}
    if anchor is None and tiktok_price:
        found = catalog.retail_price(query, tiktok_price, cfg["catalog_price_band"], int(cfg["catalog_min_stores"]))
        if found:
            return {"price": found["price"], "source": "shopify_catalog", "url": f"https://{found['stores'][0]}",
                    "stores": found["stores"], "amazon_price": None, "tiktok_price": tiktok_price}
        return {"price": round(tiktok_price * float(cfg["tiktok_to_dtc_uplift"]), 2), "source": "tiktok_estimate",
                "url": tiktok[0].get("url") or "", "amazon_price": None, "tiktok_price": tiktok_price}
    if anchor is None:
        found = catalog.retail_price(
            query, None, cfg["catalog_price_band"], int(cfg["catalog_anchorless_min_stores"]),
            max_spread=float(cfg["catalog_anchorless_max_spread"]),
        )
        if not found:
            return None
        return {"price": found["price"], "source": "shopify_catalog",
                "url": f"https://{found['stores'][0]}", "stores": found["stores"], "amazon_price": None}
    found = catalog.retail_price(query, anchor, cfg["catalog_price_band"], int(cfg["catalog_min_stores"]))
    if found:
        return {"price": found["price"], "source": "shopify_catalog",
                "url": f"https://{found['stores'][0]}", "stores": found["stores"], "amazon_price": anchor}
    return {"price": round(anchor * float(cfg["amazon_to_dtc_uplift"]), 2), "source": "amazon_estimate",
            "url": amazon[0].get("url") or "", "amazon_price": anchor}


def _search_image(observations: List[Dict[str, Any]]) -> str:
    """
    Photo for the 1688 image search: Amazon, TikTok Shop, an advertised product page, then
    Shopify, then a store product page linked by a post (a video cover is never searched).
    """
    for source in ("amazon", "tiktok_shop", "meta_ad", "shopify", *SOCIAL_SOURCES):
        images = [
            r["image"] for r in _latest_value(observations, source, "image").values()
            if str(r["image"]).startswith("http") and (source not in SOCIAL_SOURCES or r.get("price"))
        ]
        if images:
            return images[-1]
    return ""


def _search_1688(images: Dict[str, str], cfg: Dict[str, Any], fetch: bool) -> Dict[str, Optional[Dict[str, Any]]]:
    """1688 image search per cluster (``{cluster_id: image}``); paid runs of one call run side by side."""
    found: Dict[str, Optional[Dict[str, Any]]] = dict(source_1688.cached_searches(list(images.values()), cfg))
    urls = [url for url in dict.fromkeys(images.values()) if url not in found]
    workers = max(1, min(len(urls), int(cfg.get("parallel_runs", 3)))) if fetch else 1
    if not fetch or not cfg.get("enabled", True):
        found.update({url: None for url in urls})  # nothing cached, nothing to buy
    elif workers == 1:
        found.update({url: source_1688.search_by_image(url, cfg, fetch=fetch) for url in urls})
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {url: pool.submit(source_1688.search_by_image, url, cfg, fetch=fetch) for url in urls}
            found.update({url: future.result() for url, future in futures.items()})
    return {cid: found[url] for cid, url in images.items()}


def evaluate_clusters(
    cluster_ids: List[str],
    *,
    fetch_trends: bool = False,
    fetch_1688: bool = False,
    fetch_ads: bool = False,
    now: Optional[datetime] = None,
    country: str = "US",
) -> Dict[str, Dict[str, Any]]:
    """
    Compute all pillars for the clusters. Without the ``fetch_*`` flags only local data and
    caches are used (no network, no cost).

    ``country`` is the market the products are sold to (UK = GB): the search trend and the
    YunExpress line of a 1688 estimate are for it. Sales signals and retail
    prices stay those of the US radar (Amazon.com, USD).

    The margin comes first: the only cost source is a paid 1688 image search of the product photo
    (never for items without a retail price, above the price cap or below ``retail_floor_usd``).
    Google Trends and the Meta Ad Library check (when the ads pillar is enabled) are then fetched
    only for clusters that have a margin (when the margin is required), so no money goes to
    candidates that cannot be offered anyway. ``select_candidates`` asks for the trend first and
    for the ad check only where it can still lift the candidate over ``min_score``.
    ``unfetched`` lists the lookups that still have no answer and that a fetch could change.
    """
    cfg = load_scoring_config()
    now = now or datetime.now(timezone.utc)
    with radar_history.connect() as conn:
        clusters = [c for cid in cluster_ids if (c := _load_cluster(conn, cid))]
        origins = sorted({r.get("origin") or "" for c in clusters for r in c["observations"]})
        scans = _load_scans(conn, origins)
        window = float(cfg["velocity"]["window_days"])
        recent = {c["cluster_id"]: _published_recently(conn, c["observations"], now, window) for c in clusters}
    if not clusters:
        return {}

    queries = {c["cluster_id"]: scoring_data.sourcing_query(c["title"]) for c in clusters}
    # the trend and the ad check search Gemini's keyword when the candidate was screened (the
    # catalogue retail price keeps the title's words: a generic keyword would match other products)
    screened = product_screen.cached([(c["cluster_id"], c["title"]) for c in clusters])
    terms = {cid: (screened.get(cid) or {}).get("keyword") or q for cid, q in queries.items()}
    catalog_prices = scoring_data.CatalogPrices()
    catalog_stores = CatalogIndex()
    users = scoring_data.count_users_shown([c["title"] for c in clusters])
    margin_cfg, cfg_1688 = cfg["margin"], cfg["source_1688"]
    market = economics_config.iso_country(country)
    trend_cfg = {**cfg["trend"], "geo": market}

    from agents.product_research import SATURATED_PRODUCTS, _is_saturated  # lazy: agents import the LLM client

    saturated = list(cfg["saturation"].get("known_saturated") or SATURATED_PRODUCTS)
    # Shopify stores that sell sourced products; every other tracked store is a brand's own shop
    dropship = shopify_store_validator.dropship_domains()  # configured + found in the Meta Ad Library

    # 1. margin: retail price, then the 1688 image search for the cost
    floor = retail_floor_usd(margin_cfg, market)
    costs: Dict[str, Dict[str, Any]] = {}
    for c in clusters:
        cid, obs, query = c["cluster_id"], c["observations"], queries[c["cluster_id"]]
        retail = _retail_price(obs, query, catalog_prices, margin_cfg)
        # paid, so never for items outside the dropshipping price range, nor priced too low for any margin
        too_expensive = retail is not None and (_market_price(retail)[0] or 0) > float(margin_cfg["max_amazon_price_usd"])
        too_cheap = retail is not None and float(retail["price"]) < floor
        image = _search_image(obs) if retail and not too_expensive and not too_cheap else ""
        costs[cid] = {
            "retail": retail, "supplier": None, "fetched_at": "",
            "image_1688": image if cfg_1688.get("enabled", True) else "",
        }

    found_1688 = _search_1688(
        {cid: d["image_1688"] for cid, d in costs.items() if d["image_1688"]}, cfg_1688, fetch_1688
    )
    # only the listings Gemini reads as the product count; checked with the paid lookups, else cached
    titles = {c["cluster_id"]: c["title"] for c in clusters}
    keys = {cid: (costs[cid]["image_1688"], f["fetched_at"], titles[cid]) for cid, f in found_1688.items() if f}
    verify = bool(keys) and source_1688.can_verify(cfg_1688)
    verdicts: Dict[tuple, List[int]] = {}
    if verify and fetch_1688:
        verdicts = source_1688.verify_matches(
            [{"image": k[0], "fetched_at": k[1], "title": k[2], "candidates": found_1688[cid]["candidates"]}
             for cid, k in keys.items()], cfg_1688,
        )
    elif verify:
        verdicts = source_1688.cached_verdicts(list(keys.values()))
    unchecked = {cid for cid, k in keys.items() if verify and k not in verdicts}
    for cid, found in found_1688.items():
        if found and cid not in unchecked:
            d = costs[cid]
            matches = verdicts.get(keys[cid]) if verify else None
            d["supplier"] = source_1688.estimate_supplier(found, d["retail"]["price"], cfg_1688, market, matches)
            d["fetched_at"] = found["fetched_at"] if d["supplier"] else d["fetched_at"]
    margins = {
        cid: margin_pillar(d["retail"], d["supplier"], margin_cfg, d["fetched_at"], min_retail=floor)
        for cid, d in costs.items()
    }

    # 2. demand trend and ads: from the caches for all, fetched only where they can still matter
    trends = scoring_data.get_trends(list(terms.values()), trend_cfg, fetch=False)
    margin_first = bool(cfg["final"].get("require_margin", True))
    wanted = [terms[cid] for cid in costs if margins[cid].available or not margin_first]
    ads_on = bool(cfg["ads"].get("enabled"))
    check_cfg = meta_ads_library.check_config()
    checks = meta_ads_library.get_ad_checks(list(terms.values()), fetch=False, cfg=check_cfg, now=now) if ads_on else {}
    jobs: Dict[str, Callable[[], Dict[str, Dict[str, Any]]]] = {}
    if fetch_trends and wanted:
        jobs["trends"] = lambda: scoring_data.get_trends(wanted, trend_cfg, fetch=True)
    if ads_on and fetch_ads and wanted:
        jobs["ads"] = lambda: meta_ads_library.get_ad_checks(wanted, fetch=True, cfg=check_cfg, now=now)
    if jobs:
        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            futures = {name: pool.submit(job) for name, job in jobs.items()}
            fetched = {name: future.result() for name, future in futures.items()}
        trends.update(fetched.get("trends", {}))
        checks.update(fetched.get("ads", {}))
    trend_unknown = set(scoring_data.missing_trends(wanted, trend_cfg))
    ads_unknown = set(meta_ads_library.missing_ad_checks(wanted, check_cfg, now)) if ads_on else set()

    # 3. saturation and the result
    result: Dict[str, Dict[str, Any]] = {}
    for c in clusters:
        cid, obs, query, term = c["cluster_id"], c["observations"], queries[c["cluster_id"]], terms[c["cluster_id"]]
        d = costs[cid]
        trend = trend_pillar(trends.get(term), term, trend_cfg)
        check = checks.get(term.strip().lower())
        reviews = [r["reviews"] for r in _latest_value(obs, "amazon", "reviews").values()]
        first_seen = min((t for r in obs if (t := radar_common.parse_iso(r["observed_at"]))), default=None)
        own_stores = {r.get("origin") for r in obs if r["source"] == "shopify"}
        shop_domains = {shopify_store_validator.normalise_domain(s) for s in own_stores if s}
        # seen only in brand shops: no dropship store and no other source (Amazon, Meta ads, TikTok, ...)
        brand_store_only = (
            bool(shop_domains) and not (shop_domains & dropship) and all(r["source"] == "shopify" for r in obs)
        )
        saturation = saturation_pillar(
            store_count=len(own_stores | set(catalog_stores.stores_selling(c["title"]))),
            amazon_reviews=max(reviews) if reviews else None,
            age_days=(now - first_seen).total_seconds() / 86400 if first_seen else None,
            trend_score=trend.score,
            internal_users=users.get(c["title"]),
            known_saturated=_is_saturated({"english_name": c["title"]}, saturated),
            cfg=cfg["saturation"],
            meta_ads=(check or {}).get("active_ads"),
            meta_ads_steps=cfg["ads"].get("saturation_steps"),
        )

        unfetched: List[str] = []
        if d["image_1688"] and (found_1688.get(cid) is None or cid in unchecked):
            unfetched.append("1688")  # not searched, or its listings not checked yet
        if term in trend_unknown:
            unfetched.append("trend")
        if term.strip().lower() in ads_unknown:
            unfetched.append("ads")

        image_rows = [r for r in obs if r.get("image")]  # oldest first
        url_rows = [r for r in obs if r.get("url")]
        result[cid] = {
            "cluster_id": cid, "title": c["title"], "category": c["category"], "query": query,
            "keyword": term, "screen": screened.get(cid),
            "image": image_rows[-1]["image"] if image_rows else "",
            "url": url_rows[-1]["url"] if url_rows else "",
            "unfetched": unfetched,
            "brand_store_only": brand_store_only,
            "market": market,
            "pillars": {
                "velocity": velocity_pillar(obs, scans, recent[cid], cfg["velocity"], now),
                "ads": ads_pillar(check, obs, cfg["ads"], now, check_cfg["long_running_days"], check_cfg["new_days"]),
                "trend": trend,
                "margin": margins[cid],
                "saturation": saturation,
            },
        }
    return result


# ──────────────────────────── FINAL SCORE AND GATES ──────────────────────────

def final_score(pillars: Dict[str, PillarResult], cfg: Dict[str, Any]) -> Dict[str, float]:
    """
    ``cfg`` is the whole scoring config. Missing pillars are left out of the weighted mean
    (and lower ``confidence``); the saturation penalty is applied only when it is known.
    """
    weights = dict(cfg["final"]["weights"])
    weights["ads"] = float(cfg["ads"]["weight"]) if cfg["ads"]["enabled"] else 0.0
    active = sum(weights.values())
    present = {k: w for k, w in weights.items() if w > 0 and pillars[k].available}
    total = sum(present.values())
    if not total:
        return {"final": 0.0, "confidence": 0.0, "rank_key": 0.0}

    positive = sum(w * pillars[k].score for k, w in present.items()) / total
    saturation = pillars["saturation"]
    penalty = float(cfg["final"]["saturation_weight"]) * saturation.score if saturation.available else 0.0
    final = max(0.0, min(100.0, positive - penalty))

    stale = float(cfg["final"]["stale_confidence_factor"])
    confidence = sum(w * (stale if pillars[k].stale else 1.0) for k, w in present.items()) / active
    return {
        "final": round(final, 1),
        "confidence": round(confidence, 2),
        "rank_key": round(final * (0.6 + 0.4 * confidence), 1),
    }


_TRADEMARK = re.compile("[®™]")  # ® and ™


def gate_reasons(
    title: str,
    pillars: Dict[str, PillarResult],
    blocked_brands: List[str],
    *,
    blocked_terms: Optional[List[str]] = None,
    brand_store_only: bool = False,
) -> List[str]:
    """Why a candidate must not be offered; empty when it passes."""
    reasons: List[str] = []
    brand = radar_common.contains_any(title, blocked_brands)
    if brand:
        reasons.append(f"brendli məhsuldur ({brand})")
    term = radar_common.contains_any(title, blocked_terms or [])
    if term:
        reasons.append(f"satışa uyğun olmayan məhsuldur ({term})")
    if _TRADEMARK.search(title or ""):
        reasons.append("brendli məhsuldur (®/™ işarəsi)")
    if brand_store_only:
        reasons.append("yalnız brend mağazasında satılır")
    if not pillars["velocity"].available:
        reasons.append("satış sürəti datası yoxdur")
    reasons += [p.reject_reason for p in (pillars["margin"], pillars["saturation"]) if p.reject_reason]
    return reasons


def _missing_margin_reason(margin: PillarResult, unfetched: List[str]) -> str:
    if margin.details.get("missing") == "retail":
        return "satış qiyməti tapılmadı"
    if "1688" in unfetched:
        return "tədarükçü yoxlanılmayıb (1688 datası yoxdur)"
    return "tədarükçü tapılmadı (1688)"


def quality_reasons(r: Dict[str, Any], cfg: Dict[str, Any]) -> List[str]:
    """
    Why a candidate that passed the gates is still not good enough to offer: no margin or a low
    score. Meant for a candidate whose data is complete; empty when it passes.
    """
    final = cfg["final"]
    reasons: List[str] = []
    margin = r["pillars"]["margin"]
    if final.get("require_margin", True) and not margin.available:
        reasons.append(_missing_margin_reason(margin, r.get("unfetched", [])))
    min_score = float(final.get("min_score", 0))
    if r["final"] < min_score:
        reasons.append(f"bal aşağıdır ({r['final']:g} < {min_score:g})")
    return reasons


def _blocked_brands(cfg: Dict[str, Any]) -> List[str]:
    amazon = radar_common.load_radar_config().get("amazon", {})
    return list(amazon.get("exclude_brands", [])) + brand_blocklist.load_terms()


def _blocked_terms(cfg: Dict[str, Any], category: str, title: str) -> List[str]:
    final = cfg["final"]
    terms = list(final.get("exclude_terms") or [])
    in_category = (final.get("exclude_terms_by_category") or {}).get(category or "") or []
    keep = (final.get("keep_terms_by_category") or {}).get(category or "") or []
    if in_category and not radar_common.contains_any(title, keep):
        terms += in_category
    return terms


def score_clusters(
    cluster_ids: List[str],
    *,
    enrich: bool = False,
    now: Optional[datetime] = None,
    country: str = "US",
    fetch_ads: Optional[bool] = None,
) -> Dict[str, Dict[str, Any]]:
    """
    Pillars, final score, hard-gate ``reject_reasons`` and ``quality_reasons`` per cluster.
    With ``enrich`` missing 1688, trend and ad check data is fetched (paid Apify runs);
    otherwise local data and caches only. ``fetch_ads`` overrides ``enrich`` for the ad check.
    """
    cfg = load_scoring_config()
    brands = _blocked_brands(cfg)
    results = evaluate_clusters(
        cluster_ids, fetch_trends=enrich, fetch_1688=enrich,
        fetch_ads=enrich if fetch_ads is None else fetch_ads, now=now, country=country,
    )
    bonus = float(cfg["final"].get("social_proof_bonus", 0) or 0)
    for r in results.values():
        r.update(final_score(r["pillars"], cfg))
        # only the order changes: the score shown and the quality bar stay the pillars' own
        r["social_proof"] = bool({e.get("source") for e in r["pillars"]["velocity"].evidence} & SOCIAL_PROOF_SOURCES)
        if r["social_proof"] and bonus:
            r["rank_key"] = round(r["rank_key"] + bonus, 1)
        r["reject_reasons"] = gate_reasons(
            r["title"], r["pillars"], brands,
            blocked_terms=_blocked_terms(cfg, r["category"], r["title"]),
            brand_store_only=bool(r.get("brand_store_only")),
        )
        r["quality_reasons"] = quality_reasons(r, cfg)
    return results


def best_case_score(r: Dict[str, Any], cfg: Dict[str, Any]) -> float:
    """
    The final score if every pillar still missing (margin, trend, ads) came back at full points:
    an upper bound no paid lookup can pass. Saturation stays as known, since a lookup can only add
    to its penalty (a low trend, many advertisers).
    """
    pillars = dict(r["pillars"])
    for key in ("margin", "trend", "ads"):
        if not pillars[key].available:
            pillars[key] = PillarResult(score=100.0, available=True)
    return final_score(pillars, cfg)["final"]


def enrich_clusters(
    cluster_ids: List[str], *, now: Optional[datetime] = None, country: str = "US"
) -> Dict[str, Dict[str, Any]]:
    """
    Paid lookups of the clusters, cheapest first: the 1688 search and then the trend (for those
    with a margin); the Meta ad check last, only for candidates it can still lift over
    ``min_score``.
    """
    cfg = load_scoring_config()
    fresh = score_clusters(cluster_ids, enrich=True, fetch_ads=False, now=now, country=country)
    min_score = float(cfg["final"].get("min_score", 0))
    ads_ids = [
        cid for cid, r in fresh.items()
        if "ads" in r["unfetched"] and not r["reject_reasons"] and best_case_score(r, cfg) >= min_score
    ]
    if ads_ids:
        fresh.update(score_clusters(ads_ids, fetch_ads=True, now=now, country=country))
    return fresh


def _order(r: Dict[str, Any]) -> tuple:
    """Passing candidates first, then the best ``rank_key``."""
    return (bool(r["reject_reasons"]), -r["rank_key"], r["cluster_id"])


def rank_candidates(
    category: str,
    *,
    enrich: int = 0,
    skip: Optional[Callable[[Dict[str, Any]], bool]] = None,
    now: Optional[datetime] = None,
    country: str = "US",
) -> List[Dict[str, Any]]:
    """
    Every cluster of ``category`` ("all" = every category), best first: passing ones before
    rejected ones, then by ``rank_key``. With ``enrich`` > 0 the best ``enrich`` passing
    candidates (not matched by ``skip``) get their missing data fetched.
    """
    cfg = load_scoring_config()
    now = now or datetime.now(timezone.utc)
    window = (now - timedelta(days=float(cfg["velocity"]["window_days"]))).isoformat()
    sql, params = "SELECT cluster_id FROM clusters WHERE last_seen >= ?", [window]
    if category and category != "all":
        sql += " AND category = ?"
        params.append(category)
    with radar_history.connect() as conn:
        ids = [r["cluster_id"] for r in conn.execute(sql, params)]

    results = score_clusters(ids, now=now, country=country)
    if enrich > 0:
        top = [
            r["cluster_id"] for r in sorted(results.values(), key=_order)
            if not r["reject_reasons"] and not (skip and skip(r))
        ][:enrich]
        results.update(enrich_clusters(top, now=now, country=country))
    return sorted(results.values(), key=_order)


@dataclass
class Selection:
    """What ``select_candidates`` picked, and why the others were not offered."""

    picked: List[Dict[str, Any]] = field(default_factory=list)
    judged: int = 0       # candidates that passed the gates and were judged on their data
    fetched: int = 0      # of those, how many had missing data fetched (paid Apify runs)
    dropped: List[Dict[str, Any]] = field(default_factory=list)  # {"cluster_id", "title", "reasons"}
    gated: int = 0        # rejected by the hard gates before any lookup (brand, no velocity, ...)
    seen: int = 0         # already shown to or rejected by this user
    unchecked: int = 0    # left out because ``enrich_max`` candidates were already fetched

    def reason_counts(self) -> Dict[str, int]:
        """Main reason of every dropped candidate, without its numbers in brackets."""
        counts = Counter(d["reasons"][0].split(" (")[0] for d in self.dropped if d["reasons"])
        return dict(counts.most_common())

    def summary(self) -> str:
        parts = [
            f"{self.judged} namizəd yoxlandı, {self.fetched} namizəd üçün yeni data çəkildi, "
            f"{len(self.picked)} namizəd keçdi"
        ]
        if self.dropped:
            parts.append("düşənlər: " + ", ".join(f"{n} namizəddə {reason}" for reason, n in self.reason_counts().items()))
        if self.unchecked:
            parts.append(f"{self.unchecked} namizəd limitə görə yoxlanılmadı")
        if self.gated:
            parts.append(f"{self.gated} namizəd sərt süzgəcdən keçmədi")
        if self.seen:
            parts.append(f"{self.seen} namizəd artıq göstərilib")
        return "; ".join(parts)


def _screen_queue(queue: List[Dict[str, Any]], cfg: Dict[str, Any], sel: Selection) -> List[Dict[str, Any]]:
    """
    Gemini's dropship fit of the first ``max_per_run`` candidates of the queue (cached ones are
    free): an unfit one leaves the queue before any paid lookup. Unscreened candidates (no key,
    a failed batch, further down the queue) stay.
    """
    if not cfg.get("enabled", True) or not queue:
        return queue
    answers = product_screen.screen(queue[: int(cfg.get("max_per_run", 60))], cfg)
    min_fit, drop_flags = float(cfg.get("min_fit", 0)), list(cfg.get("drop_flags") or [])
    kept: List[Dict[str, Any]] = []
    for r in queue:
        answer = answers.get(r["cluster_id"])
        if answer:
            r["screen"] = answer
            r["keyword"] = answer.get("keyword") or r.get("keyword") or r["query"]
        why = product_screen.reject_reason(answer, min_fit, drop_flags)
        if why:
            sel.judged += 1
            sel.dropped.append({"cluster_id": r["cluster_id"], "title": r["title"], "reasons": [why]})
        else:
            kept.append(r)
    return kept


def _head(r: Dict[str, Any]) -> str:
    return ((r.get("keyword") or r["query"]).split() or [r["cluster_id"]])[-1].rstrip("s")


def select_candidates(
    category: str,
    limit: int = 3,
    *,
    excluded: Optional[List[Dict[str, str]]] = None,
    first: Optional[List[str]] = None,
    enrich: bool = True,
    now: Optional[datetime] = None,
    country: str = "US",
) -> Selection:
    """
    Up to ``limit`` candidates with different head nouns that pass the gates and the quality bar.

    Candidates are ranked for free on local data; ``first`` (cluster ids, e.g. pool products)
    go before the ranked radar. Gated and ``excluded`` (already seen or rejected) ones are left
    out. The rest are judged in order: a candidate whose lookups are all cached is judged as it
    is; the others get their missing data fetched ``enrich_batch`` at a time, for at most
    ``enrich_max`` candidates. Returns fewer rather than filling the gap.
    """
    from tools.discovery_pool import is_fuzzy_duplicate  # lazy: opens the pool database

    cfg = load_scoring_config()
    batch_size = max(1, int(cfg["final"]["enrich_batch"]))
    fetch_limit = int(cfg["final"]["enrich_max"]) if enrich else 0
    min_score = float(cfg["final"].get("min_score", 0))
    sel = Selection()

    ranked = rank_candidates(category, now=now, country=country)
    by_id = {r["cluster_id"]: r for r in ranked}
    first_ids = [cid for cid in dict.fromkeys(first or [])]
    outside = [cid for cid in first_ids if cid not in by_id]  # older or from another category
    if outside:
        by_id.update(score_clusters(outside, now=now, country=country))
    front = sorted((by_id[cid] for cid in first_ids if cid in by_id), key=_order)
    queue: List[Dict[str, Any]] = []
    for r in front + [r for r in ranked if r["cluster_id"] not in set(first_ids)]:
        if r["reject_reasons"]:
            sel.gated += 1
        elif excluded and is_fuzzy_duplicate(r["title"], r["title"], excluded):
            sel.seen += 1
        else:
            queue.append(r)

    queue = _screen_queue(queue, cfg["screen"], sel)

    heads: set = set()
    while len(sel.picked) < limit and queue:
        group: List[tuple] = []
        deferred: List[Dict[str, Any]] = []
        group_heads: set = set()
        to_fetch = 0
        while queue and to_fetch < batch_size:
            r = queue.pop(0)
            head = _head(r)
            if head in heads:
                continue  # the same kind of product is already picked
            if head in group_heads:
                deferred.append(r)  # judged after this group, if still needed
                continue
            fetch = bool(r.get("unfetched"))
            best = best_case_score(r, cfg) if fetch else None
            if best is not None and best < min_score:
                # even full points from every lookup would leave it under the bar: nothing to buy
                sel.judged += 1
                sel.dropped.append({"cluster_id": r["cluster_id"], "title": r["title"],
                                    "reasons": [f"bal aşağıdır (ən yaxşı halda {best:g} < {min_score:g})"]})
                continue
            if fetch and sel.fetched + to_fetch >= fetch_limit:
                if enrich:
                    sel.unchecked += 1
                    continue
                fetch = False  # cache-only mode: judged on what is known
            to_fetch += fetch
            group.append((r, fetch))
            group_heads.add(head)
        queue = deferred + queue

        ids = [r["cluster_id"] for r, fetch in group if fetch]
        fresh = enrich_clusters(ids, now=now, country=country) if ids else {}
        sel.fetched += len(ids)
        for r, _ in group:
            r = fresh.get(r["cluster_id"], r)
            sel.judged += 1
            reasons = list(r["reject_reasons"]) + quality_reasons(r, cfg)
            if reasons:
                sel.dropped.append({"cluster_id": r["cluster_id"], "title": r["title"], "reasons": reasons})
            elif len(sel.picked) < limit and _head(r) not in heads:
                heads.add(_head(r))
                sel.picked.append(r)
    return sel


# ──────────────────────────── DAILY ENRICHMENT ───────────────────────────────

def _enrich_state_path() -> Path:
    return radar_common.RADAR_DATA_DIR / "enrich_state.json"


def enrich_category_if_due(category: str, now: Optional[datetime] = None) -> Optional[int]:
    """
    Fetch missing trend/1688 data for the top candidates of ``category``, at most once per
    UTC day. Returns how many of those top candidates now have a margin, or ``None`` when
    nothing was run (disabled, category not configured, already done today).
    """
    cfg = load_scoring_config()["scheduler"]
    if not cfg["enabled"] or category not in cfg["categories"]:
        return None
    now = now or datetime.now(timezone.utc)
    today = now.date().isoformat()
    path = _enrich_state_path()
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    if state.get(category) == today:
        return None
    state[category] = today  # recorded first: a failing run must not be paid for again every hour
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2), encoding="utf-8")

    top = int(cfg["top_per_category"])
    ranked = rank_candidates(category, enrich=top, now=now)
    return sum(1 for r in ranked[:top] if r["pillars"]["margin"].available)


# ──────────────────────────── CLI ────────────────────────────────────────────

_PILLAR_NAMES = (
    ("velocity", "Satış sürəti"), ("trend", "Tələb trendi"), ("margin", "Marja"),
    ("saturation", "Doyma (cərimə)"), ("ads", "Reklam"),
)


def format_candidate(position: int, r: Dict[str, Any], explain: bool) -> str:
    lines = [
        f"{position:>2}. bal {r['final']:5.1f} | data əhatəsi {r['confidence']:4.0%} | sıra {r['rank_key']:5.1f} | "
        f"{r['title'][:70]}"
    ]
    if r["reject_reasons"]:
        lines.append("    RƏDD: " + "; ".join(r["reject_reasons"]))
    elif r.get("quality_reasons"):
        lines.append("    KEYFİYYƏT: " + "; ".join(r["quality_reasons"]))
    if not explain:
        return "\n".join(lines)
    lines.append(f"    sorğu: '{r['query']}'  ({r['cluster_id']})")
    for key, name in _PILLAR_NAMES:
        p = r["pillars"][key]
        if not p.available:
            lines.append(f"    {name}: data yoxdur")
            continue
        flags = [text for on, text in ((p.partial, "natamam"), (p.stale, "köhnə")) if on]
        lines.append(f"    {name}: {p.score:.1f}" + (f" ({', '.join(flags)})" if flags else ""))
        for e in p.evidence:
            lines.append(f"        - [{e['source']}] {e['value']}" + (f"  {e['url']}" if e["url"] else ""))
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Radar namizədlərini qalib məhsul balı ilə sıralayır")
    parser.add_argument("--category", required=True)
    parser.add_argument("--top", type=int, default=10)
    parser.add_argument("--explain", action="store_true", help="hər bölməni sübut linkləri ilə göstər")
    parser.add_argument("--enrich", type=int, default=0, metavar="N",
                        help="top N namizəd üçün trend/1688 datasını çək (ödənişli Apify)")
    parser.add_argument("--select", action="store_true",
                        help="Agent 1-in seçimini yalnız keşdəki datayla göstər (pulsuz)")
    parser.add_argument("--country", default="US",
                        help="satış bazarı: trend və çatdırılma bu ölkə üçündür (UK = GB); siqnal və qiymət ABŞ-dandır")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # before argparse: Azerbaijani help on a legacy code page
    args = parser.parse_args(argv)

    if args.select:
        sel = select_candidates(args.category, enrich=False, country=args.country)
        print(f"{args.category}: {sel.summary()}\n")
        for position, r in enumerate(sel.picked, 1):
            print(format_candidate(position, r, args.explain))
        for d in sel.dropped[:args.top]:
            print(f"  düşdü: {d['title'][:70]} | {'; '.join(d['reasons'])}")
        return 0 if sel.picked else 1

    ranked = rank_candidates(args.category, enrich=args.enrich, country=args.country)
    if not ranked:
        print(f"'{args.category}' üçün radarda təzə namizəd yoxdur: radar skanı lazımdır.")
        return 1
    passing = sum(1 for r in ranked if not r["reject_reasons"])
    offered = sum(1 for r in ranked if not r["reject_reasons"] and not r["quality_reasons"])
    print(f"{args.category}: {len(ranked)} namizəd, {passing} gate-lərdən keçir, "
          f"{offered} keyfiyyət həddindən də keçir\n")
    for position, r in enumerate(ranked[:args.top], 1):
        print(format_candidate(position, r, args.explain))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
