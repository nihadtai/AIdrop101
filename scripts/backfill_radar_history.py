"""
One-off backfill of the radar history from files already on disk:

* timestamped reports in ``data/radar/reports/`` (top-N signals only),
* current Amazon snapshots (full category lists),
* current Shopify snapshots (catalogue index for store counts),

then builds the product clusters. Safe to run again: duplicates are ignored.

Usage:  python scripts/backfill_radar_history.py
"""

from __future__ import annotations

import json
import logging
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterator

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import radar_common, radar_history  # noqa: E402
from tools.product_clusters import update_clusters  # noqa: E402

logger = logging.getLogger("backfill")

_ASIN_RE = re.compile(r"/dp/([A-Z0-9]{10})")


def _read(path: Path) -> Dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        logger.warning(f"Skipping unreadable file {path.name}: {e}")
        return {}


def _report_rows(source: str) -> Iterator[Dict[str, Any]]:
    reports = radar_common.RADAR_DATA_DIR / "reports"
    for path in sorted(reports.glob(f"{source}_2*.json")):
        report = _read(path)
        for s in report.get("signals", []):
            m = s.get("metrics") or {}
            # carried-over signals keep their own detected_at, so repeats collapse into one row
            observed_at = s.get("detected_at") or report.get("finished_at")
            row = {
                "source": source, "observed_at": observed_at, "title": s.get("title"),
                "price": s.get("price"), "image": s.get("image"), "url": s.get("url"),
                "origin": s.get("origin"),
            }
            if source == "amazon":
                parts = str(s.get("origin") or "").split(":")
                match = _ASIN_RE.search(str(s.get("url") or ""))
                row.update(
                    item_key=m.get("asin") or (match.group(1) if match else None),
                    list_type=m.get("list_type") or (parts[2] if len(parts) == 3 else ""),
                    category=m.get("category") or (parts[1] if len(parts) == 3 else None),
                    rank=m.get("rank"), reviews=m.get("reviews"), rating=m.get("rating"),
                    pct_change=m.get("pct_change"),
                )
            else:
                row.update(item_key=s.get("url"), category=m.get("category"),
                           best_rank=m.get("best_seller_rank"))
            yield row


def _amazon_snapshot_rows() -> Iterator[Dict[str, Any]]:
    for path in sorted((radar_common.RADAR_DATA_DIR / "amazon").glob("*__*.json")):
        slug, list_type = path.stem.split("__", 1)
        snap = _read(path)
        for asin, it in (snap.get("items") or {}).items():
            yield {
                "source": "amazon", "item_key": asin, "list_type": list_type,
                "observed_at": snap.get("fetched_at"), "origin": f"amazon:{slug}:{list_type}",
                "category": slug, "rank": it.get("rank"), "price": it.get("price"),
                "reviews": it.get("reviews"), "title": it.get("title"),
                "url": f"https://www.amazon.com/dp/{asin}",
            }


def _shopify_catalog_rows() -> Iterator[Dict[str, Any]]:
    cfg = radar_common.load_radar_config().get("shopify", {})
    categories = {
        store.lower().strip(): cat
        for cat, stores in cfg.get("categories", {}).items() for store in stores
    }
    exclude = cfg.get("exclude_terms", [])
    for path in sorted((radar_common.RADAR_DATA_DIR / "shopify").glob("*.json")):
        domain = path.stem
        snap = _read(path)
        for pid, p in (snap.get("products") or {}).items():
            if not snap.get("fetched_at") or radar_common.contains_any(p.get("title", ""), exclude):
                continue
            yield {
                "store": domain, "product_id": pid, "title": p.get("title"), "price": p.get("price"),
                "category": categories.get(domain.lower()), "seen_at": snap["fetched_at"],
            }


def backfill() -> Dict[str, Any]:
    result: Dict[str, Any] = {
        "amazon_report_rows": radar_history.add_observations(_report_rows("amazon")),
        "shopify_report_rows": radar_history.add_observations(_report_rows("shopify")),
        "amazon_snapshot_rows": radar_history.add_observations(_amazon_snapshot_rows()),
        "catalog_products": radar_history.upsert_catalog(_shopify_catalog_rows()),
    }
    result["clusters"] = update_clusters()
    return result


if __name__ == "__main__":
    if sys.platform.startswith("win"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s — %(message)s")
    print(json.dumps(backfill(), indent=2))
