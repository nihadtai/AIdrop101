"""
The radar's history into the catalogue
======================================

    python -m tools.catalog.importer

Run once when the catalogue is created (running it again adds nothing new):

* stores: the stores the radar scans (``shopify.stores``, ``shopify.categories`` and the discovered
  dropship stores) as radar stores, which the crawler leaves to the radar; a configured dropship
  store the radar does not scan as a new store for the crawler;
* Shopify: every product of ``catalog_index`` (the tracked stores' whole catalogues) with the link,
  picture and compare-at price of its latest observation when it has one. The radar keeps no
  links of the other products, nor best-selling places: they come with the store's next radar
  scan, through ``tools.catalog.feed``;
* Amazon and TikTok Shop: every list reading in time order, as the feed would have recorded it, so
  the catalogue's history of places, reviews and prices starts where the radar's does.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import defaultdict
from typing import Any, Dict, List

from tools import radar_common, radar_history
from tools.catalog import db, feed

logger = logging.getLogger(__name__)


def import_stores() -> Dict[str, int]:
    """The stores the radar scans become radar stores (the crawler leaves them to the radar). A
    configured dropship store the radar does not scan is added as a new store for the crawler."""
    from tools import shopify_store_validator as ssv

    cfg = radar_common.load_radar_config().get("shopify", {})
    dropship = {feed.store_domain(d) for d in cfg.get("dropship_stores") or []}
    scanned: Dict[str, Dict[str, Any]] = {}
    for category, domains in (cfg.get("categories") or {}).items():
        for d in domains or []:
            scanned[feed.store_domain(d)] = {"category": category}
    for d in cfg.get("stores") or []:  # a store of no category list is scanned as well
        scanned.setdefault(feed.store_domain(d), {"category": None})
    for d, rec in ssv.load_discovered()["stores"].items():
        scanned[feed.store_domain(d)] = {"category": rec.get("category")}
        dropship.add(feed.store_domain(d))
    scanned.pop("", None)
    rows = [
        {"domain": d, "category": s["category"], "kind": "dropship" if d in dropship else "brand",
         "status": "radar", "discovered_via": "radar"}
        for d, s in scanned.items()
    ]
    rows += [
        {"domain": d, "kind": "dropship", "status": "new", "discovered_via": "radar"}
        for d in sorted(dropship - set(scanned)) if d
    ]
    added = db.add_stores(rows)
    for r in rows[:len(scanned)]:  # a radar store the catalogue knew already becomes the radar's
        db.update_store(r["domain"], status="radar", kind=r["kind"])
    return {"radar": len(scanned), "for_crawler": len(rows) - len(scanned), "new": added}


def import_shopify() -> Dict[str, int]:
    with radar_history.connect() as conn:
        rows = conn.execute(
            "SELECT store, product_id, title, price, category, published_at, first_seen, last_seen FROM catalog_index"
        ).fetchall()
        # the latest observation's link and picture (SQLite takes the bare columns from the MAX row)
        latest = conn.execute(
            "SELECT origin, title, url, image, compare_at, MAX(observed_at) AS at FROM observations "
            "WHERE source = 'shopify' AND url IS NOT NULL GROUP BY origin, title"
        ).fetchall()
    links: Dict[tuple, Any] = {}
    for o in latest:  # "www.shop.com" and "shop.com" are one store: the later observation wins
        key = (feed.store_domain(o["origin"]), o["title"])
        if key not in links or o["at"] > links[key]["at"]:
            links[key] = o
    records: List[Dict[str, Any]] = []
    for r in rows:
        store = feed.store_domain(r["store"])
        link = links.get((store, r["title"]))
        category = r["category"] if r["category"] not in (None, "", "general") else feed.guess_category(r["title"])
        records.append({
            "source": "shopify", "item_key": f"{store}/{r['product_id']}", "store": store, "title": r["title"],
            "category": category, "price": r["price"],
            "published_at": r["published_at"], "first_seen": r["first_seen"], "last_seen": r["last_seen"],
            "url": link["url"] if link else None, "image": link["image"] if link else None,
            "compare_at": link["compare_at"] if link else None,
        })
    res = db.upsert_products(records)
    res["with_link"] = sum(1 for r in records if r["url"])
    # a store the radar scanned once and no longer does is left to the crawler
    known = db.store_domains()
    res["stores_for_crawler"] = db.add_stores(
        {"domain": s, "status": "new", "discovered_via": "radar"} for s in {r["store"] for r in records} - known
    )
    db.fill_store_counts()
    return res


def _observations(source: str, after: str) -> Dict[tuple, List[Dict[str, Any]]]:
    """``(observed_at, list_type) -> rows`` of one radar source read after ``after``, oldest first."""
    with radar_history.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM observations WHERE source = ? AND observed_at > ? ORDER BY observed_at, list_type",
            (source, after or ""),
        ).fetchall()
    groups: Dict[tuple, List[Dict[str, Any]]] = defaultdict(list)
    for r in rows:
        groups[(r["observed_at"], r["list_type"] or "")].append(dict(r))
    return groups


def _add(out: Dict[str, int], res: Dict[str, Any]) -> None:
    for k in ("items", "new", "metric_rows", "left_list"):
        out[k] = out.get(k, 0) + int(res.get(k) or 0)


def _replay(source: str, save_group) -> Dict[str, int]:
    """Feed a radar source's readings in time order, those after the last import only (a second
    run replays nothing twice, so the history gets no row from an old reading again)."""
    out = {"readings": 0, "items": 0, "new": 0, "metric_rows": 0, "left_list": 0}
    done = db.get_state("importer", f"{source}_until", "")
    groups = _observations(source, done)
    for (observed_at, list_type), rows in groups.items():
        out["readings"] += save_group(observed_at, list_type, rows, out)
    if groups:
        db.set_state("importer", f"{source}_until", max(at for at, _ in groups))
    return out


def import_amazon() -> Dict[str, int]:
    """Every list reading, as ``amazon_tracker`` would have fed it (``category`` of a radar
    observation is the list's Amazon slug)."""
    def save(observed_at, list_type, rows, out) -> int:
        by_slug: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for r in rows:
            by_slug[r["category"] or ""].append({**r, "asin": r["item_key"]})
        for slug, items in by_slug.items():
            _add(out, feed.save_amazon_list(slug, list_type, items, observed_at))
        return len(by_slug)

    return _replay("amazon", save)


def import_tiktok() -> Dict[str, int]:
    """Every weekly run of the TikTok Shop top lists."""
    def save(observed_at, _list_type, rows, out) -> int:
        _add(out, feed.save_tiktok_shop(rows, observed_at))
        return 1

    return _replay("tiktok_shop", save)


def import_radar() -> Dict[str, Any]:
    run = db.start_run("radar_import")
    out: Dict[str, Any] = {}
    try:
        out = {
            "stores": import_stores(),
            "shopify": import_shopify(),
            "amazon": import_amazon(),
            "tiktok": import_tiktok(),
        }
    finally:
        parts = [v for k, v in out.items() if k != "stores"]
        db.finish_run(
            run, items=sum(p["items"] for p in parts), new=sum(p["new"] for p in parts),
            updated=sum(p.get("updated", p["items"] - p["new"]) for p in parts),
            errors=None if out else "the import stopped: see the log",
        )
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Radarın tarixçəsini məhsul kataloquna köçürür")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    print(json.dumps(import_radar(), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
