"""
Amazon Movers & Shakers via Apify
=================================

Amazon serves an empty Movers & Shakers list to our own anonymous requests, so the list is
fetched with the Apify actor ``santamaria-automations/amazon-bestsellers-scraper``.

The actor returns the *position* on the Movers list but no percentage change or previous
sales rank. Movement is therefore derived from our own snapshots: previous position, new
entries and how long an item has stayed on the list.

Each category is fetched at most once per ``ttl_hours`` (cost control). Snapshots are stored
next to the other Amazon snapshots as ``data/radar/amazon/<slug>__movers-and-shakers.json``.
"""

from __future__ import annotations

import logging
import re
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from tools import apify_adapter, radar_common

logger = logging.getLogger(__name__)

LIST_TYPE = "movers-and-shakers"

DEFAULTS: Dict[str, Any] = {
    "enabled": True,
    "actor": "santamaria-automations~amazon-bestsellers-scraper",
    "marketplace": "https://www.amazon.com",
    "max_results": 30,
    "ttl_hours": 24,
    "retry_after_hours": 6,      # wait this long after a failed run before paying for another one
    "max_stale_hours": 72,       # older cached lists are not served
    "start_usd": 0.001,
    "per_result_usd": 0.001,     # Apify free-tier price; paid plans are cheaper
}

_FETCH_LOCKS: Dict[str, threading.Lock] = {}
_FETCH_LOCKS_GUARD = threading.Lock()


def movers_config() -> Dict[str, Any]:
    return {**DEFAULTS, **radar_common.load_radar_config().get("apify", {}).get("movers", {})}


def is_available() -> bool:
    return bool(movers_config().get("enabled")) and bool(apify_adapter.get_token())


def _lock_for(slug: str) -> threading.Lock:
    with _FETCH_LOCKS_GUARD:
        return _FETCH_LOCKS.setdefault(slug, threading.Lock())


def _age_hours(ts: Optional[str]) -> float:
    parsed = radar_common.parse_iso(ts)
    if parsed is None:
        return float("inf")
    return (datetime.now(timezone.utc) - parsed).total_seconds() / 3600.0


def _num(value: Any) -> Optional[float]:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def normalise_row(row: Dict[str, Any], marketplace: str) -> Optional[Dict[str, Any]]:
    """Convert one actor dataset row to the item shape used by ``amazon_tracker``."""
    if not isinstance(row, dict):
        return None
    asin = str(row.get("asin") or "").strip()
    title = str(row.get("title") or "").strip()
    if not re.fullmatch(r"[A-Z0-9]{10}", asin) or not title:
        return None
    # Guard against the actor silently falling back to the Best Sellers list.
    if row.get("listType") == "bestseller" and str(row.get("categoryName") or "").startswith("Best Sellers"):
        return None
    price = row.get("price")
    rank = _num(row.get("position"))
    reviews = _num(row.get("reviewsCount"))
    return {
        "asin": asin,
        "rank": int(rank) if rank else None,
        "title": title,
        "price": _num(price.get("value")) if isinstance(price, dict) else None,
        "rating": _num(row.get("stars")),
        "reviews": int(reviews) if reviews is not None else None,
        "pct_change": None,  # not provided by the actor
        "image": str(row.get("thumbnailImage") or ""),
        "url": f"{marketplace}/dp/{asin}",
    }


def _fetch_from_actor(slug: str, cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    marketplace = str(cfg["marketplace"]).rstrip("/")
    max_results = int(cfg["max_results"])
    rows = apify_adapter.run_actor(
        cfg["actor"],
        {
            "startUrls": [{"url": f"{marketplace}/gp/{LIST_TYPE}/{slug}"}],
            "maxResultsPerCategory": max_results,
            "maxResults": max_results,
        },
        max_charge_usd=float(cfg["start_usd"]) + max_results * float(cfg["per_result_usd"]),
        start_usd=float(cfg["start_usd"]),
        per_result_usd=float(cfg["per_result_usd"]),
        purpose="movers",
    )
    items = [item for item in (normalise_row(r, marketplace) for r in rows) if item]
    if not items:
        raise apify_adapter.ApifyError(f"Actor istifadə oluna bilən Movers sətri qaytarmadı ({len(rows)} sətir)")
    return items


def _result(snap: Dict[str, Any], *, fresh: bool, error: Optional[str], max_stale_hours: float) -> Dict[str, Any]:
    usable = bool(snap.get("raw_items")) and _age_hours(snap.get("fetched_at")) <= max_stale_hours
    return {
        "ok": usable,
        "items": [dict(i) for i in snap.get("raw_items", [])] if usable else [],
        "previous_items": snap.get("previous_items"),  # None = first fetch (baseline)
        "first_seen": snap.get("first_seen", {}),
        "fetched_at": snap.get("fetched_at"),
        "fresh_fetch": fresh,
        "error": error if error else (None if usable else "movers_data_unavailable"),
    }


def get_movers(slug: str) -> Dict[str, Any]:
    """
    Movers & Shakers for an Amazon category slug. Calls the actor only when the cached list is older
    than ``ttl_hours``; on failure serves the cached list (up to ``max_stale_hours``) with ``error`` set.
    Never raises.
    """
    cfg = movers_config()
    ttl, stale = float(cfg["ttl_hours"]), float(cfg["max_stale_hours"])
    snapshots = radar_common.SnapshotStore("amazon")
    key = f"{slug}__{LIST_TYPE}"

    with _lock_for(slug):
        snap = snapshots.load(key) or {}
        if _age_hours(snap.get("fetched_at")) < ttl:
            return _result(snap, fresh=False, error=None, max_stale_hours=stale)
        if snap.get("last_error") and _age_hours(snap.get("last_attempt_at")) < float(cfg["retry_after_hours"]):
            return _result(snap, fresh=False, error=snap["last_error"], max_stale_hours=stale)
        if not is_available():
            return _result(snap, fresh=False, error="apify_not_configured", max_stale_hours=stale)

        now = radar_common.utc_now_iso()
        try:
            items = _fetch_from_actor(slug, cfg)
        except Exception as e:
            logger.warning(f"Movers & Shakers fetch failed for '{slug}': {e}")
            snap.update({"last_attempt_at": now, "last_error": str(e)})
            snapshots.save(key, snap)
            return _result(snap, fresh=False, error=str(e), max_stale_hours=stale)

        previous = snap.get("items") if snap.get("fetched_at") else None
        old_first_seen = snap.get("first_seen", {})
        new_snap = {
            "fetched_at": now,
            "items": {
                i["asin"]: {"rank": i["rank"], "price": i["price"], "reviews": i["reviews"], "title": i["title"][:120]}
                for i in items
            },
            "previous_items": previous,
            "first_seen": {
                i["asin"]: old_first_seen.get(i["asin"], now) if previous and i["asin"] in previous else now
                for i in items
            },
            "raw_items": items,
            "last_attempt_at": now,
            "last_error": None,
        }
        snapshots.save(key, new_snap)
        return _result(new_snap, fresh=True, error=None, max_stale_hours=stale)


def cached_movers(slug: str) -> Dict[str, Any]:
    """Same shape as ``get_movers`` but never calls the actor."""
    snap = radar_common.SnapshotStore("amazon").load(f"{slug}__{LIST_TYPE}") or {}
    return _result(snap, fresh=False, error=None, max_stale_hours=float(movers_config()["max_stale_hours"]))


def analyze(movers: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Per-item movement analysis of a ``get_movers`` result, most interesting first:
    new entries, then biggest position gains, then current position.
    """
    previous = movers.get("previous_items")
    out: List[Dict[str, Any]] = []
    for item in movers.get("items", []):
        asin, rank = item["asin"], item.get("rank")
        prev_rank = ((previous or {}).get(asin) or {}).get("rank")
        first_seen = movers.get("first_seen", {}).get(asin)
        hours = _age_hours(first_seen)
        out.append({
            "asin": asin,
            "title": item["title"],
            "movers_rank": rank,
            "previous_movers_rank": prev_rank,
            "rank_change": (prev_rank - rank) if prev_rank and rank else None,
            "is_new_entry": previous is not None and asin not in previous,
            "days_on_list": None if hours == float("inf") else int(hours // 24),
            "price": item.get("price"),
            "rating": item.get("rating"),
            "reviews": item.get("reviews"),
            "url": item.get("url"),
            "image": item.get("image"),
            "fetched_at": movers.get("fetched_at"),
        })
    out.sort(key=lambda m: (not m["is_new_entry"], -(m["rank_change"] or 0), m["movers_rank"] or 999))
    return out
