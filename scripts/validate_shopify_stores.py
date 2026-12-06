"""
Check candidate dropshipping stores before they go into ``shopify.dropship_stores``.

    python scripts/validate_shopify_stores.py store-a.com store-b.com [--json out.json]
    python scripts/validate_shopify_stores.py --file candidates.txt [--json out.json]

A line of the file is "domain [category]"; "#" starts a comment. The checks and the verdict are
those of ``tools.shopify_store_validator.check_store`` (the radar adds stores found in the Meta
Ad Library with the same checks, see ``data/radar/discovered_stores.json``). The script only reads
public pages and writes nothing to the config: to add a store by hand, put it in its category
list and in ``dropship_stores``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.radar_common import PoliteSession  # noqa: E402
from tools.shopify_store_validator import check_store  # noqa: E402,F401  (re-exported for tests)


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
        res.pop("all_titles", None)
        results.append(res)
        failed = [k for k, v in res["checks"].items() if not v]
        print(
            f"{res['verdict']:>4} | {category:<11} | {domain:<32} | məhsul {res.get('products', '-'):>4} | "
            f"30 gün {res.get('recent_30d', '-'):>4} | ${res.get('median_price') or '-':>6} "
            f"({res.get('price_share', 0):.0%} $10-80) | söz {res.get('title_words', 0):>4} | "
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
