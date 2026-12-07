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

The image search often returns no listing of the product at all (a TikTok scrolling remote
brings an aroma diffuser and laser pointers; a night-light projector brings lamp sockets and
masks), yet some of those look-alikes still agree on a price. So before an estimate Gemini reads
the listings' titles against the product's title (``verify_matches``, cached in ``screen_cache``
per search and title) and only the listings that are the product count; with too few of them
there is no supplier. Without a Gemini key the listings are taken as they are.
"""

from __future__ import annotations

import hashlib
import json
import logging
import statistics
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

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


# ──────────────────────────── MATCH CHECK (Gemini) ───────────────────────────

VERIFY_AGENT = "Supplier1688Check"
VERIFY_VERSION = "v1"  # part of the cache key: a new prompt checks every search again

VERIFY_SYSTEM = (
    "You check supplier matches for a dropshipping store. For each product you get its English shop title "
    "and the Chinese titles of the 1688 listings an image search returned for its photo. Image search "
    "often returns look-alikes, so judge each listing by its title: it matches when it is the same kind "
    "of product doing the same job, so that the store could buy it to fulfil an order of this product. "
    "Brand, design details, colour, size, material finish and pack count may differ. It does NOT match "
    "when it is a different product (one that only shares a shape, colour, material or use place), a "
    "part, an accessory or a mount for it, or a bundle sold for something else. "
    "Return for every product id the indices of the matching listings (an empty list when none match)."
)
VERIFY_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "products": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"id": {"type": "string"}, "matches": {"type": "array", "items": {"type": "integer"}}},
                "required": ["id", "matches"],
            },
        },
    },
    "required": ["products"],
}

# (prompt, system instruction, JSON schema) -> the model's JSON text
LLM = Callable[[str, str, Dict[str, Any]], str]


def _default_llm(model: str) -> LLM:
    from tools.social_product_extract import gemini_llm  # lazy: imports the Gemini client

    return lambda prompt, system, schema: gemini_llm(prompt, system, schema, agent=VERIFY_AGENT, model=model)


def verify_key(image_url: str, fetched_at: str, title: str) -> str:
    """One answer per search (a refreshed search has other listings) and product title."""
    digest = hashlib.sha1(f"{image_url}|{fetched_at}|{(title or '').strip().lower()}".encode("utf-8")).hexdigest()[:16]
    return f"1688:{VERIFY_VERSION}:{digest}"


def can_verify(cfg: Dict[str, Any]) -> bool:
    """Whether listings are checked at all: on in the config and a Gemini key is set."""
    if not cfg.get("verify", True):
        return False
    from tools.social_product_extract import is_available  # lazy: imports the Gemini client

    return is_available()


def cached_verdicts(items: Sequence[Tuple[str, str, str]]) -> Dict[Tuple[str, str, str], List[int]]:
    """``{(image_url, fetched_at, title): [indices of matching listings]}`` already checked (one read)."""
    keys = {verify_key(*item): item for item in items}
    hits = _cache_get_many("screen_cache", list(keys))
    return {keys[k]: list(hit["payload"].get("matches") or []) for k, hit in hits.items()}


def _listing_line(index: int, c: Dict[str, Any]) -> str:
    return f"{index}: ¥{c['price_cny']:g} {str(c.get('title') or '')[:70]}"


def verify_matches(
    items: List[Dict[str, Any]], cfg: Dict[str, Any], *, llm: Optional[LLM] = None
) -> Dict[Tuple[str, str, str], List[int]]:
    """
    Which listings of each search are the product: ``items`` = ``{"image", "fetched_at", "title",
    "candidates"}``; returns ``{(image, fetched_at, title): [indices]}`` from the cache and, for the
    others, from Gemini in batches of ``verify_batch``. A search whose batch fails is left out
    (unchecked, asked again next time). Raises nothing.
    """
    keyed = {(i["image"], i["fetched_at"], i["title"]): i for i in items}
    verdicts = cached_verdicts(list(keyed))
    missing = [(key, i) for key, i in keyed.items() if key not in verdicts and i["candidates"]]
    verdicts.update({key: [] for key, i in keyed.items() if not i["candidates"]})
    if not missing:
        return verdicts
    llm = llm or _default_llm(str(cfg.get("verify_model") or "gemini-3.5-flash-lite"))
    size = max(1, int(cfg.get("verify_batch", 15)))
    for start in range(0, len(missing), size):
        batch = missing[start:start + size]
        lines = [
            json.dumps({"id": str(n), "title": str(item["title"])[:160],
                        "listings": [_listing_line(k, c) for k, c in enumerate(item["candidates"])]}, ensure_ascii=False)
            for n, (_, item) in enumerate(batch)
        ]
        try:
            data = json.loads(llm("Products (one JSON object per line):\n" + "\n".join(lines), VERIFY_SYSTEM, VERIFY_SCHEMA))
        except Exception as err:
            logger.warning(f"1688 listings not checked ({len(batch)} searches): {str(err)[:200]}")
            continue
        rows = data.get("products") if isinstance(data, dict) else data
        answers = {str(r.get("id")): r.get("matches") for r in rows or [] if isinstance(r, dict)}
        now = radar_common.utc_now_iso()
        for n, (key, item) in enumerate(batch):
            got = answers.get(str(n))
            if not isinstance(got, list):
                continue  # not answered: unchecked
            matches = sorted({int(k) for k in got if isinstance(k, int) and 0 <= k < len(item["candidates"])})
            _cache_put("screen_cache", verify_key(*key), {"matches": matches}, now)
            verdicts[key] = matches
    return verdicts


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
    quote: Dict[str, Any],
    retail: Optional[float],
    cfg: Dict[str, Any],
    country: str = "US",
    matches: Optional[List[int]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Landed-cost estimate from the visual matches that agree on a price (``price_consensus``), or
    ``None`` when too few do. ``matches`` (``verify_matches``) keeps only the listings that are the
    product, of which ``min_verified_matches`` must agree; ``None`` = not checked. ``country`` picks
    the YunExpress line; the product weight is unknown, so the configured default weight is used.
    The link is the visually closest listing of the agreeing group.
    """
    if not retail:
        return None
    max_moq = int(cfg.get("max_moq", 10))
    candidates = list(quote.get("candidates", []))
    checked = matches is not None
    if checked:
        candidates = [candidates[i] for i in sorted(set(matches)) if 0 <= i < len(candidates)]
    pool = [c for c in candidates if c["dropship_price"] or c["moq"] <= max_moq][: int(cfg.get("top_matches", 8))]
    least = int(cfg.get("min_verified_matches", 2)) if checked else int(cfg.get("min_matches", 3))
    usable = price_consensus(pool, float(cfg.get("max_price_spread", 5.0)), least)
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
    closest = usable[0]  # the group keeps the search's order: the first is the closest look
    return {
        "source": "1688",
        "pid": closest["offer_id"],
        "url": closest["url"],
        "verified": checked,
        "cost": breakdown["factory_usd"],
        # China freight, 3PL agent fee, YunExpress line and duty (assumed, see config/economics.json)
        "extras_usd": round(breakdown["total_landed_cost_usd"] - breakdown["factory_usd"], 2),
        "shipping_usd": landed["shipping_cost"],
        "line": landed["logistic_line"],
        "country": economics_config.iso_country(country),
        "price_cny": round(cny, 2),
        "matches": len(usable),
        "results": len(quote.get("candidates", [])) if checked else len(pool),
    }
