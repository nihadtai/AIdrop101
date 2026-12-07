"""
Source yield: what each radar source costs and what it brings Agent 1
=====================================================================

For the current Apify billing cycle (the last 30 days when the cycle is unknown), per source:

* ``spent_usd``: the cycle's Apify spend of the source's purpose (``apify_adapter.budget_status``;
  Amazon and the Shopify stores are read for free);
* ``observations``, ``items``: rows and distinct products the source recorded;
* ``clusters``: the products they joined (one product seen by two sources counts for both);
* ``passing``: of those, the ones that pass Agent 1's hard gates (brand, blocked terms, a selling
  signal, a retail price high enough for the margin); scored on local data and caches only,
  nothing is bought;
* ``with_margin``: passing ones whose margin is known (a 1688 supplier was found);
* ``offered``, ``approved``: shown to the user by Agent 1, and approved (``score_decisions``);
* ``usd_per_passing``: the spend per passing product.

Agent 1's own lookups (1688, Google Trends, the Meta ad check) are listed apart: they are paid per
candidate, not per source.

    python -m tools.source_yield
"""

from __future__ import annotations

import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set

from tools import apify_adapter, radar_common, radar_history

# (observation source, label, Apify purpose or None when free)
SOURCES = (
    ("tiktok_shop", "TikTok Shop", "tiktok_shop"),
    ("tiktok_video", "TikTok heşteqləri", "tiktok_hashtag"),
    ("instagram_post", "Instagram heşteqləri", "instagram_hashtag"),
    ("meta_ad", "Meta reklam kəşfi", "meta_ads_discovery"),
    ("amazon", "Amazon", None),
    ("shopify", "Shopify mağazaları", None),
)
LOOKUPS = (("1688", "1688 şəkil axtarışı"), ("trends", "Google Trends"), ("meta_ads_check", "Meta reklam yoxlaması"))
WINDOW_DAYS = 30


def _since(status: Dict[str, Any], now: datetime) -> datetime:
    start = radar_common.parse_iso(str(status.get("cycle_start") or ""))
    if start is not None and start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    return start if start is not None and start <= now else now - timedelta(days=WINDOW_DAYS)


def report(*, now: Optional[datetime] = None, status: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The yield table of every source since the cycle started (see the module docstring)."""
    from tools import winning_score  # lazy: the scoring imports the clustering and the caches

    now = now or datetime.now(timezone.utc)
    status = status if status is not None else apify_adapter.budget_status()
    since = _since(status, now).replace(microsecond=0).isoformat()
    spent = {k: float(v or 0) for k, v in (status.get("by_purpose") or {}).items()}

    with radar_history.connect() as conn:
        counts = {
            r["source"]: (r["n"], r["items"]) for r in conn.execute(
                "SELECT source, COUNT(*) AS n, COUNT(DISTINCT item_key) AS items FROM observations"
                " WHERE observed_at >= ? GROUP BY source", (since,))
        }
        clusters: Dict[str, Set[str]] = defaultdict(set)
        for r in conn.execute(
            "SELECT DISTINCT m.source, m.cluster_id FROM cluster_members m"
            " JOIN observations o ON o.source = m.source AND o.item_key = m.item_key"
            " WHERE o.observed_at >= ?", (since,)):
            clusters[r["source"]].add(r["cluster_id"])
        decisions = [(r["cluster_id"], r["decision"]) for r in conn.execute(
            "SELECT cluster_id, decision FROM score_decisions WHERE shown_at >= ?", (since,))]

    ids = sorted(set().union(*clusters.values())) if clusters else []
    scored = winning_score.score_clusters(ids, now=now) if ids else {}
    passing = {cid for cid, r in scored.items() if not r["reject_reasons"]}
    with_margin = {cid for cid in passing if scored[cid]["pillars"]["margin"].available}
    offered = {cid for cid, _ in decisions}
    approved = {cid for cid, d in decisions if d == "approved"}

    rows: List[Dict[str, Any]] = []
    for source, label, purpose in SOURCES:
        mine = clusters.get(source, set())
        usd = spent.get(purpose, 0.0) if purpose else 0.0
        n_passing = len(mine & passing)
        rows.append({
            "source": source, "label": label, "purpose": purpose, "paid": purpose is not None,
            "spent_usd": round(usd, 2),
            "observations": counts.get(source, (0, 0))[0], "items": counts.get(source, (0, 0))[1],
            "clusters": len(mine), "passing": n_passing, "with_margin": len(mine & with_margin),
            "offered": len(mine & offered), "approved": len(mine & approved),
            "usd_per_passing": round(usd / n_passing, 3) if usd and n_passing else None,
        })
    return {
        "since": since,
        "rows": rows,
        "lookups": [{"purpose": p, "label": label, "spent_usd": round(spent.get(p, 0.0), 2)} for p, label in LOOKUPS],
        "spent_usd": round(sum(spent.values()), 2),
        "offered": len(offered), "approved": len(approved),
    }


def format_table(rep: Dict[str, Any]) -> str:
    head = f"{'Mənbə':<22}{'xərc':>8}{'müşahidə':>10}{'məhsul':>8}{'klaster':>9}{'keçən':>7}{'marjalı':>9}" \
           f"{'təklif':>8}{'təsdiq':>8}{'$/keçən':>9}"
    lines = [f"Mənbə səmərəliliyi, {rep['since'][:10]} tarixindən (Apify: ${rep['spent_usd']:.2f})", head, "-" * len(head)]
    for r in rep["rows"]:
        per = f"${r['usd_per_passing']:.3f}" if r["usd_per_passing"] is not None else "-"
        cost = f"${r['spent_usd']:.2f}" if r["paid"] else "pulsuz"
        lines.append(f"{r['label']:<22}{cost:>8}{r['observations']:>10}{r['items']:>8}{r['clusters']:>9}"
                     f"{r['passing']:>7}{r['with_margin']:>9}{r['offered']:>8}{r['approved']:>8}{per:>9}")
    lines.append("")
    lines.append("Agent 1 yoxlamaları: " + ", ".join(f"{x['label']} ${x['spent_usd']:.2f}" for x in rep["lookups"]))
    lines.append(f"Göstərilən məhsul: {rep['offered']}, təsdiqlənən: {rep['approved']}")
    return "\n".join(lines)


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        from dotenv import load_dotenv

        load_dotenv(radar_common.PROJECT_ROOT / ".env")
    except ImportError:
        pass
    print(format_table(report()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
