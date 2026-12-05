"""
1688 cost source through image search (Apify actor ``crawleast/1688-image-search-scraper``)
==========================================================================================

Used only when CJ has no supplier. The Amazon product photo is searched on 1688.

Visual similarity does not prove it is the same product (the actor says so itself) and the
titles are Chinese, so the result is always an *estimate*: the median price of the closest
matches, rejected when their prices disagree too much, plus an assumed landed-cost markup.

One image per run: the output does not document which block belongs to which input image,
and a mixed-up supplier would invent a margin.
"""

from __future__ import annotations

import logging
import statistics
from typing import Any, Dict, List, Optional

from tools import apify_adapter, radar_common
from tools.scoring_data import _cache_get, _cache_put, _fresh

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
    from tools.sourcing_tools import get_live_fx_rates  # lazy: heavy module

    return float(get_live_fx_rates()["CNY"])


def estimate_supplier(quote: Dict[str, Any], retail: Optional[float], cfg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    Landed-cost estimate from the closest visual matches, or ``None`` when there are too few
    or their prices are too far apart to be the same product.
    """
    if not retail:
        return None
    max_moq = int(cfg.get("max_moq", 10))
    usable = [
        c for c in quote.get("candidates", []) if c["dropship_price"] or c["moq"] <= max_moq
    ][: int(cfg.get("top_matches", 5))]
    if len(usable) < int(cfg.get("min_matches", 3)):
        return None
    prices = [c["price_cny"] for c in usable]
    if max(prices) / min(prices) > float(cfg.get("max_price_spread", 5.0)):
        return None

    cny = statistics.median(prices)
    cost = cny / _fx_cny_per_usd()
    if not retail * float(cfg.get("min_cost_share", 0.02)) <= cost < retail:
        return None
    markup = cost * (float(cfg.get("agent_fee_pct", 0.08)) + float(cfg.get("import_duty_pct", 0.30)))
    extras = markup + float(cfg.get("domestic_shipping_usd", 0.5)) + float(cfg.get("intl_shipping_usd", 5.0))
    closest = min(usable, key=lambda c: abs(c["price_cny"] - cny))
    return {
        "source": "1688",
        "pid": closest["offer_id"],
        "url": closest["url"],
        "cost": round(cost, 2),
        "extras_usd": round(extras, 2),  # shipping, agent fee and duty (assumed)
        "price_cny": round(cny, 2),
        "matches": len(usable),
    }
