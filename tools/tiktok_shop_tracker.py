"""
TikTok Shop: the week's best sellers per category
=================================================

``run()`` reads TikTok Shop's top products of the last 7 days, sorted by units sold, for every
radar category at once (``tiktok.shop.categories`` maps a radar category to TikTok Shop category
names) with the Apify actor ``lergassy/tiktok-shop-top-products-scraper``. One run serves all
categories, so the start fee is paid once a week; ``ttl_hours`` (168) keeps the next run a week
away, which also makes the "last 7 days" windows follow each other.

Every product row becomes a ``tiktok_shop`` observation (``list_type`` ``top_7d``):

* ``sold`` = units sold in the 7 days, ``pct_change`` = revenue growth against the 7 days before,
  ``rank`` = place on the category's list,
* ``price`` = the average price paid in the 7 days, ``compare_at`` = the price before discount,
* ``posted_at`` = the product's launch date, ``origin`` = the TikTok shop,
* ``reviews``/``rating``/``available``/``image`` from the product page (``productPageFields``, no
  extra charge); the picture is asked for as JPEG (TikTok sends WebP), which the 1688 search reads.

A title that starts with its shop's name (``Yipetor Slow Feeder Dog Bowl``) is stored without it,
so the product clusters with the same product of other sellers and the 1688 search is not led by
a brand.

    python -m tools.tiktok_shop_tracker [--force] [--categories kitchen,pet] [--max 25]
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from tools import apify_adapter, radar_common, radar_history
from tools.catalog import feed as catalog_feed

logger = logging.getLogger(__name__)

DEFAULTS: Dict[str, Any] = {
    "enabled": True,
    "actor": "lergassy~tiktok-shop-top-products-scraper",
    "country": "US",
    "period": "last7Day",
    "sort_by": "unitsSold",
    "per_category": 25,          # the actor bills at least 25 rows for each category that answers
    "min_price": 0,
    "max_price": 0,
    "ttl_hours": 168,
    "retry_after_hours": 12,
    "start_usd": 0.025,          # per GB of memory, at least one
    "per_result_usd": 0.0027,    # BRONZE tier "product" row
    "timeout_s": 600,
    "categories": {},
}

SOURCE = "tiktok_shop"
LIST_TYPE = "top_7d"
_STATE_KEY = "all"
_LOCK = threading.Lock()


def shop_config() -> Dict[str, Any]:
    return {**DEFAULTS, **((radar_common.load_radar_config().get("tiktok") or {}).get("shop") or {})}


def is_available() -> bool:
    return bool(shop_config().get("enabled")) and bool(apify_adapter.get_token())


# ──────────────────────────── ONE ROW ────────────────────────────────────────

def _num(value: Any) -> Optional[float]:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _int(value: Any) -> Optional[int]:
    n = _num(value)
    return None if n is None else int(round(n))


_WORD = re.compile(r"[a-z0-9]+")


def strip_shop_name(title: str, shop: str) -> str:
    """``title`` without a leading shop name ("Yipetor Slow Feeder" of the shop "Yipetor")."""
    title = (title or "").strip()
    words = [w for w in _WORD.findall((shop or "").lower()) if w not in {"us", "usa", "shop", "store", "official"}]
    if not words or len(words[0]) < 3:
        return title
    for n in range(len(words), 0, -1):  # the whole name first, then its leading words
        prefix = r"\W*".join(re.escape(w) for w in words[:n])
        stripped = re.sub(rf"^\W*{prefix}\b[\W_]*", "", title, flags=re.I)
        if stripped != title:
            # keep the title when the shop name was all of it, or it left too little
            return stripped if len(_WORD.findall(stripped.lower())) >= 2 else title
    return title


_WEBP_TEMPLATE = re.compile(r"-webp((?::\d+)*)\.webp\b")


def jpeg_image(url: str) -> str:
    """TikTok's CDN serves a picture in the format its template names: ask for JPEG, not WebP."""
    return _WEBP_TEMPLATE.sub(r"-jpeg\1.jpeg", url or "")


def product_url(product_id: str, title: str = "") -> str:
    """
    The product page in TikTok's own link format (``www.tiktok.com/shop/pdp/<slug>/<id>``). The
    actor's ``shop.tiktok.com/us/pdp/<id>`` sends a browser to the TikTok home page instead.
    """
    slug = "-".join(re.findall(r"[a-z0-9]+", (title or "").lower())[:12]) or "product"
    return f"https://www.tiktok.com/shop/pdp/{slug}/{product_id}"


def normalise_row(row: Dict[str, Any], category: str, observed_at: str) -> Optional[Dict[str, Any]]:
    """One actor row -> one observation; ``None`` for notices and rows without an id or title."""
    if not isinstance(row, dict) or row.get("type", "product") != "product":
        return None
    product_id = str(row.get("productId") or "").strip()
    shop = str(row.get("shopName") or "").strip()
    title = strip_shop_name(str(row.get("title") or ""), shop)
    if not product_id or not title:
        return None
    stock = _num(row.get("stock"))
    launch = str(row.get("launchDate") or "")[:10]
    return {
        "source": SOURCE, "item_key": product_id, "list_type": LIST_TYPE, "observed_at": observed_at,
        "origin": shop or None, "category": category, "rank": _int(row.get("rank")),
        "price": _num(row.get("avgSellingPrice")) or _num(row.get("price")),
        "compare_at": _num(row.get("originalPrice")),
        "available": None if stock is None else int(stock > 0),
        "reviews": _int(row.get("ratingCount")), "rating": _num(row.get("rating")),
        "pct_change": _int(row.get("revenueGrowthPercent")),
        "title": title, "image": jpeg_image(str(row.get("imageUrl") or "")) or None,
        "url": product_url(product_id, title),
        "sold": _int(row.get("unitsSold")),
        "posted_at": f"{launch}T00:00:00+00:00" if re.fullmatch(r"\d{4}-\d{2}-\d{2}", launch) else None,
    }


# ──────────────────────────── RUN ────────────────────────────────────────────

def category_map(cfg: Dict[str, Any], only: Optional[List[str]] = None) -> Dict[str, str]:
    """TikTok Shop category name -> radar category (the first radar category that names it)."""
    out: Dict[str, str] = {}
    for radar_cat, names in (cfg.get("categories") or {}).items():
        if str(radar_cat).startswith("_") or (only and radar_cat not in only):
            continue
        for name in names or []:
            out.setdefault(str(name), radar_cat)
    return out


def _fetch(names: List[str], cfg: Dict[str, Any], per_category: int) -> List[Dict[str, Any]]:
    run_input: Dict[str, Any] = {
        "categories": names, "country": cfg["country"], "period": cfg["period"], "sortBy": cfg["sort_by"],
        "maxResultsPerSource": per_category, "productPageFields": True,
    }
    if cfg.get("min_price"):
        run_input["minPrice"] = int(cfg["min_price"])
    if cfg.get("max_price"):
        run_input["maxPrice"] = int(cfg["max_price"])
    rows = len(names) * per_category
    return apify_adapter.run_actor(
        cfg["actor"], run_input,
        max_charge_usd=float(cfg["start_usd"]) * 2 + rows * float(cfg["per_result_usd"]),  # start: 1-2 GB
        start_usd=float(cfg["start_usd"]),
        per_result_usd=float(cfg["per_result_usd"]),
        timeout_s=int(cfg["timeout_s"]),
        purpose=SOURCE,
    )


def _hours_since(iso: Optional[str], now: datetime) -> float:
    at = radar_common.parse_iso(iso)
    return float("inf") if at is None else max(0.0, (now - at).total_seconds() / 3600)


def run(
    category: Optional[str] = None,
    *,
    force: bool = False,
    only: Optional[List[str]] = None,
    max_per_category: Optional[int] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Read the top lists of all mapped categories (``only`` limits them) when the last run is older
    than ``ttl_hours`` (or ``force``). ``category`` is the radar cycle's category: it does not
    narrow the run, which serves every category. Raises nothing: a failure is returned in ``error``.
    """
    cfg = shop_config()
    now = now or datetime.now(timezone.utc)
    snapshots = radar_common.SnapshotStore(SOURCE)
    with _LOCK:
        state = snapshots.load(_STATE_KEY) or {}
        if not force:
            if _hours_since(state.get("fetched_at"), now) < float(cfg["ttl_hours"]):
                return {"ran": False, "reason": "fresh", "category": category}
            if state.get("last_error") and _hours_since(state.get("last_attempt_at"), now) < float(cfg["retry_after_hours"]):
                return {"ran": False, "reason": "retry_later", "category": category, "error": state["last_error"]}
        if not is_available():
            return {"ran": False, "reason": "not_configured", "category": category}
        names = category_map(cfg, only)
        if not names:
            return {"ran": False, "reason": "no_categories", "category": category}

        now_iso = now.replace(microsecond=0).isoformat()
        try:
            rows = _fetch(list(names), cfg, int(max_per_category or cfg["per_category"]))
        except apify_adapter.ApifyError as err:
            logger.warning(f"TikTok Shop top products failed: {err}")
            state.update(last_attempt_at=now_iso, last_error=str(err))
            snapshots.save(_STATE_KEY, state)
            return {"ran": False, "reason": "error", "category": category, "error": str(err)}

        observations: List[Dict[str, Any]] = []
        per_category: Dict[str, int] = {}
        for row in rows:
            radar_cat = names.get(str(row.get("sourceInput") or "")) if isinstance(row, dict) else None
            obs = normalise_row(row, radar_cat or "", now_iso) if radar_cat else None
            if obs:
                observations.append(obs)
                per_category[radar_cat] = per_category.get(radar_cat, 0) + 1
        notices = [str(r.get("notice") or "") for r in rows if isinstance(r, dict) and r.get("type") == "notice"]
        unmatched = sorted(n for n, cat in names.items() if not any(
            r.get("sourceInput") == n for r in rows if isinstance(r, dict) and r.get("type") == "product"
        ))
        try:
            recorded = radar_history.add_observations(observations)
        except Exception as err:
            logger.warning(f"TikTok Shop observations not recorded: {err}")
            recorded = 0
        catalog_feed.record_tiktok_shop(observations, now_iso)  # internal rows (public = 0); never raises
        state.update({
            "fetched_at": now_iso, "last_attempt_at": now_iso, "last_error": None,
            "rows": len(rows), "products": per_category, "unmatched": unmatched, "notices": notices,
            "top": {cat: [{k: o[k] for k in ("rank", "title", "sold", "pct_change", "price", "url")}
                          for o in observations if o["category"] == cat][:10] for cat in per_category},
        })
        snapshots.save(_STATE_KEY, state)
    if unmatched:
        logger.warning(f"TikTok Shop categories without products: {', '.join(unmatched)}")
    return {
        "ran": True, "category": category, "rows": len(rows), "products": per_category,
        "recorded": recorded, "unmatched": unmatched,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="TikTok Shop: kateqoriyaların son 7 gündə ən çox satılan məhsulları")
    parser.add_argument("--force", action="store_true", help="ttl_hours gözləmədən işə sal")
    parser.add_argument("--categories", help="vergüllə radar kateqoriyaları (default: hamısı)")
    parser.add_argument("--max", type=int, help="kateqoriya başına məhsul (ən az 25 ödənilir)")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        from dotenv import load_dotenv

        load_dotenv(radar_common.PROJECT_ROOT / ".env")
    except ImportError:
        pass
    only = [c.strip() for c in args.categories.split(",") if c.strip()] if args.categories else None
    result = run(force=args.force, only=only, max_per_category=args.max)
    print(json.dumps(result, ensure_ascii=False, indent=1, default=str))
    return 0 if result.get("ran") else 1


if __name__ == "__main__":
    raise SystemExit(main())
