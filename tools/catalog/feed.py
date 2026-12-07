"""
Radar scans into the catalogue
==============================

The radar's own scans write what they read into the catalogue as well, so no store or list is
read twice:

* ``record_shopify_store`` - after a Shopify store scan (``shopify_tracker.run_scan``): every product
  of the store, with its best-selling place when that order was read;
* ``record_amazon_list``   - after an Amazon Best Sellers / New Releases list (``amazon_tracker``);
* ``record_tiktok_shop``   - after the weekly TikTok Shop top lists (``tiktok_shop_tracker``).

Amazon and TikTok rows are internal signals (``public = 0``). Recording never raises into a scan:
a failure is logged and returned in ``error``. The ``save_*`` functions behind them raise, for the
importer of the radar's history.

A product that leaves a best-seller list loses its place (``rank``; on TikTok also ``sold_7d``),
so the catalogue's places are always those of the latest readings.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Iterable, List, Optional

from tools import radar_common, shopify_store_validator
from tools.catalog import db, settings

logger = logging.getLogger(__name__)

FULL_LIST_MIN_ITEMS = 20  # only such a list proves that a product left it


def enabled() -> bool:
    return bool(settings.section("feed").get("enabled", True))


def store_domain(domain: str) -> str:
    """A store's name in the catalogue (``https://www.Shop.com`` -> ``shop.com``), the same for the
    radar's stores, however the config writes them, and for the stores the crawler finds."""
    return shopify_store_validator.normalise_domain(domain) or str(domain or "").strip().lower()


def guess_category(title: str) -> Optional[str]:
    """The radar category whose keywords the title names most (``None`` when it names none)."""
    votes = radar_common.category_votes([title])
    if not votes:
        return None
    order = list(radar_common.CATEGORY_KEYWORDS)
    return max(votes.items(), key=lambda kv: (kv[1], -order.index(kv[0])))[0]


# ──────────────────────────── RECORDS ────────────────────────────────────────

def shopify_records(
    domain: str,
    products: Iterable[Dict[str, Any]],
    *,
    category: Optional[str] = None,
    currency: Optional[str] = None,
    ranks: Optional[Dict[str, int]] = None,
) -> List[Dict[str, Any]]:
    """
    Catalogue records of a store's products as ``shopify_tracker._normalise_product`` gives them.
    ``ranks`` (product id -> best-selling place) is passed only when that order was read: then
    every product gets its place, or ``None`` when it is not on the list.
    """
    domain = store_domain(domain)
    out = []
    for p in products:
        pid, title = str(p.get("id") or "").strip(), str(p.get("title") or "").strip()
        if not pid or not title:
            continue
        rec = {
            "source": "shopify", "item_key": f"{domain}/{pid}", "store": domain, "title": title,
            "category": category or guess_category(title), "price": p.get("price"),
            "compare_at": p.get("compare_at_price"), "currency": currency, "image": p.get("image"),
            "url": p.get("url"), "vendor": p.get("vendor"), "product_type": p.get("product_type"),
            "published_at": p.get("published_at") or p.get("created_at"),
        }
        if ranks is not None:
            rec["metrics"] = {"rank": ranks.get(pid)}
        out.append(rec)
    return out


def amazon_records(category: str, list_type: str, items: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Records of one Amazon list; the list place counts as ``rank`` only on Best Sellers."""
    out = []
    for i in items:
        asin = str(i.get("asin") or "").strip()
        if not asin or not i.get("title"):
            continue
        metrics: Dict[str, Any] = {"reviews": i.get("reviews"), "rating": i.get("rating")}
        if list_type == "bestsellers":
            metrics["rank"] = i.get("rank")
        out.append({
            "source": "amazon", "item_key": asin, "title": i.get("title"), "category": category,
            "price": i.get("price"), "image": i.get("image"), "url": i.get("url"), "public": 0,
            "metrics": metrics,
        })
    return out


def tiktok_records(observations: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Records of TikTok Shop top-list observations (``tiktok_shop_tracker.normalise_row``)."""
    out = []
    for o in observations:
        if not o or o.get("source") != "tiktok_shop" or not o.get("item_key"):
            continue
        out.append({
            "source": "tiktok", "item_key": o["item_key"], "store": o.get("origin"), "title": o.get("title"),
            "category": o.get("category"), "price": o.get("price"), "compare_at": o.get("compare_at"),
            "image": o.get("image"), "url": o.get("url"), "published_at": o.get("posted_at"), "public": 0,
            "metrics": {"rank": o.get("rank"), "sold_7d": o.get("sold"), "reviews": o.get("reviews"),
                        "rating": o.get("rating")},
        })
    return out


def _left_list(
    source: str, list_id: str, keys: Iterable[str], fields: Dict[str, Any], seen_at: str, *, full: bool = True,
) -> int:
    """
    A best-seller list of ``source`` was read. The products that were on it at its last reading and
    are not now lose ``fields`` (their place), unless another list of the source still holds them.
    A list read only in part (``full=False``) adds its products and removes none. Each list's
    products are kept in ``source_state`` (``list:<list_id>``), so two lists of one category (two
    Amazon sub-categories) never clear each other's places.
    """
    name = f"list:{list_id}"
    lists = db.get_states(source, "list:")
    previous, current = set(lists.get(name) or []), set(keys)
    db.set_state(source, name, sorted(current if full else previous | current))
    if not full:
        return 0
    held: set = set()
    for other, members in lists.items():
        if other != name:
            held.update(members or [])
    gone = previous - current - held
    return db.update_metrics(source, {k: dict(fields) for k in gone}, seen_at=seen_at) if gone else 0


# ──────────────────────────── FROM THE RADAR ─────────────────────────────────

def save_store_products(
    domain: str,
    products: List[Dict[str, Any]],
    ranks: Optional[Dict[str, int]],
    seen_at: str,
    *,
    category: Optional[str] = None,
    currency: Optional[str] = None,
) -> Dict[str, Any]:
    """A Shopify store's products as read (``shopify_tracker._normalise_product``), for the radar's
    scans and the crawler alike. With ``ranks`` (the best-selling order was read) a stored product
    the reading did not reach (beyond its pages) takes its new place or loses its old one."""
    domain = store_domain(domain)
    recs = shopify_records(domain, products, category=category, currency=currency, ranks=ranks)
    res = db.upsert_products(recs, seen_at=seen_at)
    if ranks is not None:
        read = {r["item_key"] for r in recs}
        values: Dict[str, Dict[str, Any]] = {k: {"rank": None} for k in db.keys_with("shopify", "rank", store=domain)}
        values.update({f"{domain}/{pid}": {"rank": place} for pid, place in ranks.items()})
        res["ranks_outside"] = db.update_metrics(
            "shopify", {k: v for k, v in values.items() if k not in read}, seen_at=seen_at)
    return res


def save_shopify_store(
    domain: str,
    category: Optional[str],
    products: List[Dict[str, Any]],
    ranks: Optional[Dict[str, int]],
    observed_at: str,
    *,
    dropship: bool,
) -> Dict[str, Any]:
    """A radar store's scan: its products, and the store as a radar store (the crawler skips it)."""
    domain = store_domain(domain)
    cat = category if category and category != "general" else None
    res = save_store_products(domain, products, ranks, observed_at, category=cat)
    db.add_stores([{"domain": domain, "category": cat, "status": "radar", "discovered_via": "radar"}], now=observed_at)
    db.update_store(
        domain, status="radar", kind="dropship" if dropship else "brand", products=len(products),
        last_crawl=observed_at, fail_count=0,
    )
    return res


def save_amazon_list(slug: str, list_type: str, items: List[Dict[str, Any]], observed_at: str) -> Dict[str, Any]:
    """One Amazon list of one sub-category (``slug``); a Best Sellers list of fewer than
    ``FULL_LIST_MIN_ITEMS`` products was read in part and takes no place away."""
    from tools.amazon_tracker import amazon_category_for_slug  # lazy: the tracker imports this module

    recs = amazon_records(amazon_category_for_slug(slug), list_type, items)
    res = db.upsert_products(recs, seen_at=observed_at)
    if list_type == "bestsellers" and recs:
        res["left_list"] = _left_list(
            "amazon", f"{slug}:{list_type}", [r["item_key"] for r in recs], {"rank": None}, observed_at,
            full=len(recs) >= FULL_LIST_MIN_ITEMS,
        )
    return res


def save_tiktok_shop(observations: List[Dict[str, Any]], observed_at: str) -> Dict[str, Any]:
    """One weekly TikTok Shop run: every radar category's list was read whole."""
    recs = tiktok_records(observations)
    res = db.upsert_products(recs, seen_at=observed_at)
    by_category: Dict[str, List[str]] = {}
    for r in recs:
        if r.get("category"):
            by_category.setdefault(str(r["category"]), []).append(r["item_key"])
    res["left_list"] = sum(
        _left_list("tiktok", f"top_7d:{cat}", keys, {"rank": None, "sold_7d": None}, observed_at)
        for cat, keys in by_category.items()
    )
    return res


def _guarded(what: str, save, *args, **kwargs) -> Dict[str, Any]:
    """Run ``save`` for a radar scan: nothing when the feed is off, a failure only logged."""
    if not enabled():
        return {}
    try:
        return save(*args, **kwargs)
    except Exception as err:
        logger.warning(f"Catalogue ({what}) not recorded: {err}")
        return {"error": f"{type(err).__name__}: {err}"}


def record_shopify_store(
    domain: str,
    category: Optional[str],
    products: List[Dict[str, Any]],
    ranks: Optional[Dict[str, int]],
    observed_at: str,
    *,
    dropship: bool,
) -> Dict[str, Any]:
    return _guarded(f"shopify {domain}", save_shopify_store, domain, category, products, ranks, observed_at,
                    dropship=dropship)


def record_amazon_list(slug: str, list_type: str, items: List[Dict[str, Any]], observed_at: str) -> Dict[str, Any]:
    return _guarded(f"amazon {slug}/{list_type}", save_amazon_list, slug, list_type, items, observed_at)


def record_tiktok_shop(observations: List[Dict[str, Any]], observed_at: str) -> Dict[str, Any]:
    return _guarded("tiktok shop", save_tiktok_shop, observations, observed_at)
