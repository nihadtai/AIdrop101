"""
1688 cost source through image search (Apify actor ``crawleast/1688-image-search-scraper``)
==========================================================================================

The only cost source of the winning score. The Amazon (or Shopify) product photo is searched on 1688.

Visual similarity does not prove it is the same product (the actor says so itself) and the
titles are Chinese, so the result is always an *estimate*: the median price of the closest
matches, rejected when their prices disagree too much, plus the landed cost of the shared
3PL -> YunExpress model (``tools.cargo_3pl``, values in ``config/economics.json``).

One image per run: the output does not document which block belongs to which input image,
and a mixed-up supplier would invent a margin.
"""

from __future__ import annotations

import logging
import statistics
from typing import Any, Dict, List, Optional

from tools import apify_adapter, economics_config, radar_common
from tools.cargo_3pl import calculate_1688_yunexpress_landed_cost
from tools.scoring_data import _cache_get, _cache_get_many, _cache_put, _fresh

logger = logging.getLogger(__name__)


def _number(value: Any) -> Optional[float]:
    try:
        number = float(str(value).replace(",", "").replace("¥", "").replace("￥", "").strip())
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _candidate(match: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    consign = _number(match.get("consignPriceYuan"))  # single-unit dropship price
    wholesale = _number(match.get("priceYuan"))
    offer = str(match.get("offerId") or "")
    if not offer or not (consign or wholesale):
        return None
    return {
        "offer_id": offer,
        "price_cny": consign or wholesale,
        "dropship_price": consign is not None,
        "moq": int(_number(match.get("moq")) or 1),
        "booked": int(_number(match.get("bookedCount")) or 0),
        "title": str(match.get("title") or match.get("titleCn") or ""),
        "url": match.get("detailUrl") or f"https://detail.1688.com/offer/{offer}.html",
    }


def cached_searches(image_urls: List[str], cfg: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """``{image_url: {"fetched_at", "candidates"}}`` for the images with a fresh cached search (one read)."""
    urls = [u for u in dict.fromkeys(image_urls) if u and u.startswith("http")]
    hits = _cache_get_many("cj_cache", [f"1688:{u}" for u in urls])
    ttl = float(cfg.get("ttl_hours", 168))
    return {
        u: {"fetched_at": hit["fetched_at"], "candidates": hit["payload"]}
        for u in urls if (hit := hits.get(f"1688:{u}")) and _fresh(hit["fetched_at"], ttl)
    }


def search_by_image(image_url: str, cfg: Dict[str, Any], *, fetch: bool) -> Optional[Dict[str, Any]]:
    """
    ``{"fetched_at", "candidates": [...]}`` ordered by visual similarity, or ``None`` when
    unknown (nothing cached and fetching is not allowed or failed).
    """
    if not image_url or not image_url.startswith("http"):
        return None
    key = f"1688:{image_url}"
    hit = _cache_get("cj_cache", key)
    if hit and _fresh(hit["fetched_at"], float(cfg.get("ttl_hours", 168))):
        return {"fetched_at": hit["fetched_at"], "candidates": hit["payload"]}
    if not fetch or not cfg.get("enabled", True):
        return None

    # the actor refuses a charge limit below $0.04
    max_charge = max(0.04, float(cfg.get("max_charge_usd", 0.05)))
    try:
        items = apify_adapter.run_actor(
            cfg.get("actor", "crawleast~1688-image-search-scraper"),
            {"imageUrls": [image_url], "maxImages": 1, "maxResultsPerImage": int(cfg.get("max_results", 8)),
             "enrichDetails": False, "targetMarket": "US", "maxTotalChargeUsd": max_charge},
            max_charge_usd=max_charge,
            # $0.01 base + $0.005 per matched image; run_actor adds per_result for the single row
            start_usd=float(cfg.get("start_usd", 0.01)),
            per_result_usd=float(cfg.get("per_image_usd", 0.005)),
            timeout_s=int(cfg.get("timeout_s", 240)),
            purpose="1688",
        )
    except apify_adapter.ApifyError as e:
        logger.warning(f"1688 image search not run: {e}")
        return None

    blocks = [i for i in items if isinstance(i, dict) and i.get("type") == "imageResult"]
    if not blocks:
        keys = sorted(items[0])[:12] if items and isinstance(items[0], dict) else []
        logger.warning(f"1688 image search output not understood, keys: {keys}")
        return None
    block = blocks[-1]  # snapshots are appended progressively
    if str(block.get("status") or "OK") != "OK":
        logger.warning(f"1688 image search refused: {block.get('status')}")
        return None

    candidates = [c for m in block.get("results") or [] if isinstance(m, dict) and (c := _candidate(m))]
    now = radar_common.utc_now_iso()
    _cache_put("cj_cache", key, candidates, now)
    return {"fetched_at": now, "candidates": candidates}


def _fx_cny_per_usd() -> float:
    try:
        from tools.sourcing_tools import get_live_fx_rates  # lazy: heavy module

        return float(get_live_fx_rates()["CNY"])
    except Exception as e:  # the FX helper has its own fallback; this guards the import
        logger.debug(f"FX rate fallback: {e}")
        return economics_config.fx_fallback()


def price_consensus(matches: List[Dict[str, Any]], max_spread: float, min_matches: int) -> List[Dict[str, Any]]:
    """
    The largest group of matches whose prices lie within ``max_spread`` of each other, or ``[]``
    below ``min_matches``. An image search also returns look-alike parts and accessories at a
    fraction of the price (or bundles at a multiple): they fall outside the group instead of
    voiding the whole search. Between equal groups the one with the visually closer matches
    (earlier in the result order) wins.
    """
    ranked = sorted(range(len(matches)), key=lambda i: matches[i]["price_cny"])
    best: List[int] = []
    for start, low in enumerate(ranked):
        group = [i for i in ranked[start:] if matches[i]["price_cny"] <= matches[low]["price_cny"] * max_spread]
        if (len(group), -sum(group)) > (len(best), -sum(best)):
            best = group
    return [matches[i] for i in sorted(best)] if len(best) >= min_matches else []


def estimate_supplier(
    quote: Dict[str, Any], retail: Optional[float], cfg: Dict[str, Any], country: str = "US"
) -> Optional[Dict[str, Any]]:
    """
    Landed-cost estimate from the visual matches that agree on a price (``price_consensus``), or
    ``None`` when too few do. ``country`` picks the YunExpress line; the product weight is
    unknown, so the configured default weight is used.
    """
    if not retail:
        return None
    max_moq = int(cfg.get("max_moq", 10))
    pool = [
        c for c in quote.get("candidates", []) if c["dropship_price"] or c["moq"] <= max_moq
    ][: int(cfg.get("top_matches", 8))]
    usable = price_consensus(pool, float(cfg.get("max_price_spread", 5.0)), int(cfg.get("min_matches", 3)))
    if not usable:
        return None
    prices = [c["price_cny"] for c in usable]

    cny = statistics.median(prices)
    fx = _fx_cny_per_usd()
    cost = cny / fx
    if not retail * float(cfg.get("min_cost_share", 0.02)) <= cost < retail:
        return None
    landed = calculate_1688_yunexpress_landed_cost(cny, fx_cny_per_usd=fx, target_country=country)
    breakdown = landed["cost_breakdown"]
    closest = min(usable, key=lambda c: abs(c["price_cny"] - cny))
    return {
        "source": "1688",
        "pid": closest["offer_id"],
        "url": closest["url"],
        "cost": breakdown["factory_usd"],
        # China freight, 3PL agent fee, YunExpress line and duty (assumed, see config/economics.json)
        "extras_usd": round(breakdown["total_landed_cost_usd"] - breakdown["factory_usd"], 2),
        "shipping_usd": landed["shipping_cost"],
        "line": landed["logistic_line"],
        "country": economics_config.iso_country(country),
        "price_cny": round(cny, 2),
        "matches": len(usable),
        "results": len(pool),
    }
