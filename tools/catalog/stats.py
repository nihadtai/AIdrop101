"""
Catalogue counts
================

    python -m tools.catalog.stats [--json]

Products per source (all, active, public, new in 24 hours) and per category, stores per status
and kind, the size of the history and the last run of every collector.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Dict, List

from tools.catalog import db


def _table(rows: List[Dict[str, Any]], cols: List[str]) -> str:
    if not rows:
        return "  (boşdur)"
    widths = {c: max(len(c), *(len(str(r.get(c) if r.get(c) is not None else "")) for r in rows)) for c in cols}
    line = "  " + " | ".join(c.ljust(widths[c]) for c in cols)
    out = [line, "  " + "-+-".join("-" * widths[c] for c in cols)]
    for r in rows:
        out.append("  " + " | ".join(str(r.get(c) if r.get(c) is not None else "").ljust(widths[c]) for c in cols))
    return "\n".join(out)


def render(s: Dict[str, Any]) -> str:
    parts = [
        f"Məhsul: {s['products']:,} (açıq: {s['public']:,}), tarixçə sətri: {s['metric_rows']:,}",
        "\nMənbələr:", _table(s["sources"], ["source", "total", "active", "public", "new_24h"]),
        "\nKateqoriyalar (aktiv):", _table(s["categories"], ["category", "products"]),
        "\nMağazalar:", _table(s["stores"], ["status", "kind", "stores", "products"]),
        "\nSon işlər:", _table(s["last_runs"], ["source", "started_at", "items", "new_items", "requests", "cost_usd", "errors"]),
    ]
    return "\n".join(parts)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Məhsul kataloqunun sayları")
    parser.add_argument("--json", action="store_true", help="JSON kimi çıxar")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = parser.parse_args(argv)
    s = db.stats()
    print(json.dumps(s, ensure_ascii=False, indent=1) if args.json else render(s))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
