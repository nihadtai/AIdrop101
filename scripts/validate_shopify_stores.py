"""
Check candidate dropshipping stores before they go into ``shopify.dropship_stores``.

    python scripts/validate_shopify_stores.py store-a.com store-b.com [--json out.json]
    python scripts/validate_shopify_stores.py --file candidates.txt [--json out.json]

A line of the file is "domain [category]"; "#" starts a comment. For each store the script
reads what the radar reads (the public ``/products.json`` and the best-selling order) and reports:

- catalogue: a public ``products.json`` with at least 20 products;
- best-selling: the sorted collection answers without 429 (the radar's velocity signal);
- active: a product created or updated in the last 30 days;
- price: share of products priced $15-60, the dropshipping range of the scorer;
- generic: titles without the store's own name or a ®/™ sign, and at least 4 words on average
  (brand shops name products "The Everyday Tote", dropship stores describe them);
- supplier: vendor names of dropshipping apps (CJ, AliExpress, Zendrop, DSers, ...), a hint only.

The verdict is "ok" when all of catalogue, best-selling, active, price and generic pass. The
script only reads public pages, about one request per store per second, and writes nothing to
the config: a store is added by hand, to its category list and to ``dropship_stores``.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.radar_common import PoliteSession, parse_iso  # noqa: E402

MIN_PRODUCTS = 20
PRICE_RANGE = (15.0, 60.0)
MIN_PRICE_SHARE = 0.5
MAX_BRANDED_SHARE = 0.2
MIN_TITLE_WORDS = 4.0
ACTIVE_DAYS = 30
SUPPLIER_VENDORS = ("cj", "cjdropshipping", "aliexpress", "zendrop", "dsers", "spocket", "autods", "syncee", "doba")
_TRADEMARK = re.compile("[®™]")


def _price(product: Dict[str, Any]) -> Optional[float]:
    prices = []
    for v in product.get("variants") or []:
        try:
            prices.append(float(v.get("price")))
        except (TypeError, ValueError):
            pass
    return min(prices) if prices else None


def _store_name(domain: str) -> str:
    """"drop-shop.com" -> "drop shop"; "" when too short to search titles for."""
    stem = domain.lower().removeprefix("www.").split(".")[0].replace("-", " ").strip()
    return stem if len(stem) >= 4 else ""


def check_store(domain: str, http: PoliteSession, now: Optional[datetime] = None) -> Dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    out: Dict[str, Any] = {"domain": domain, "checks": {}, "verdict": "fail"}
    try:
        r = http.get(f"https://{domain}/products.json?limit=250")
        ok = r.status_code == 200 and "json" in r.headers.get("content-type", "")
        products = r.json().get("products", []) if ok else []
    except Exception as err:  # network errors are a result, not a crash
        out["error"] = f"{type(err).__name__}: {err}"
        return out
    out["status"] = r.status_code
    out["products"] = len(products)
    out["checks"]["catalogue"] = ok and len(products) >= MIN_PRODUCTS
    if not ok:
        return out

    try:
        b = http.get(f"https://{domain}/collections/all/products.json?limit=50&sort_by=best-selling")
        out["best_selling_status"] = b.status_code
        out["checks"]["best_selling"] = b.status_code == 200 and "json" in b.headers.get("content-type", "")
    except Exception as err:
        out["best_selling_status"] = f"error: {type(err).__name__}"
        out["checks"]["best_selling"] = False

    cutoff = now - timedelta(days=ACTIVE_DAYS)
    recent = 0
    for p in products:
        times = [parse_iso(p.get(k)) for k in ("created_at", "updated_at", "published_at")]
        if any(t and t >= cutoff for t in times):
            recent += 1
    out["recent_30d"] = recent
    out["checks"]["active"] = recent > 0

    prices = [x for x in (_price(p) for p in products) if x is not None]
    in_range = sum(1 for x in prices if PRICE_RANGE[0] <= x <= PRICE_RANGE[1])
    out["median_price"] = round(statistics.median(prices), 2) if prices else None
    out["price_share"] = round(in_range / len(prices), 2) if prices else 0.0
    out["checks"]["price"] = out["price_share"] >= MIN_PRICE_SHARE

    name = _store_name(domain)
    titles = [str(p.get("title") or "") for p in products]
    branded = sum(1 for t in titles if _TRADEMARK.search(t) or (name and name in t.lower()))
    out["branded_share"] = round(branded / len(titles), 2) if titles else 0.0
    out["title_words"] = round(statistics.mean(len(t.split()) for t in titles), 1) if titles else 0.0
    out["checks"]["generic"] = out["branded_share"] <= MAX_BRANDED_SHARE and out["title_words"] >= MIN_TITLE_WORDS

    vendors = [str(p.get("vendor") or "").strip().lower() for p in products]
    out["top_vendors"] = [v for v, _ in _most_common(vendors, 3)]
    out["supplier_share"] = round(
        sum(1 for v in vendors if any(s in v for s in SUPPLIER_VENDORS)) / len(vendors), 2
    ) if vendors else 0.0
    out["sample_titles"] = titles[:3]
    out["verdict"] = "ok" if all(out["checks"].values()) else "fail"
    return out


def _most_common(items: List[str], n: int) -> List[Tuple[str, int]]:
    counts: Dict[str, int] = {}
    for x in items:
        if x:
            counts[x] = counts.get(x, 0) + 1
    return sorted(counts.items(), key=lambda kv: -kv[1])[:n]


def _read_file(path: str) -> List[Tuple[str, str]]:
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            parts = line.split()
            rows.append((parts[0].lower(), parts[1] if len(parts) > 1 else ""))
    return rows


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Dropshipping mağaza namizədlərini yoxlayır")
    parser.add_argument("domains", nargs="*")
    parser.add_argument("--file")
    parser.add_argument("--json", dest="json_path")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # before argparse: Azerbaijani help on a legacy code page
    args = parser.parse_args(argv)

    stores = [(d.lower(), "") for d in args.domains] + (_read_file(args.file) if args.file else [])
    if not stores:
        parser.error("domain və ya --file verin")
    http = PoliteSession(min_delay_s=1.0, global_delay_s=0.6, use_browser_ua=False)
    results = []
    for domain, category in stores:
        res = check_store(domain, http)
        res["category"] = category
        results.append(res)
        failed = [k for k, v in res["checks"].items() if not v]
        print(
            f"{res['verdict']:>4} | {category:<11} | {domain:<32} | məhsul {res.get('products', '-'):>4} | "
            f"30 gün {res.get('recent_30d', '-'):>4} | ${res.get('median_price') or '-':>6} "
            f"({res.get('price_share', 0):.0%} $15-60) | söz {res.get('title_words', 0):>4} | "
            f"best-selling {res.get('best_selling_status', '-')}"
            + (f" | keçmədi: {', '.join(failed)}" if failed else "")
            + (f" | xəta: {res['error']}" if res.get("error") else "")
        )
    if args.json_path:
        Path(args.json_path).write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{sum(r['verdict'] == 'ok' for r in results)}/{len(results)} mağaza bütün yoxlamalardan keçdi.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
