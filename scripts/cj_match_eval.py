"""
Measure the CJ title match before loosening it.

    python scripts/cj_match_eval.py collect [--queries 15] [--per-query 8]
    python scripts/cj_match_eval.py evaluate

``collect`` takes the sourcing queries of the best radar candidates (local data, free), searches
CJ for each (free API quota, about one request per second) and saves every (query, CJ title)
pair with its match features to ``data/radar/cj_match_samples.json``. Labels already in the file
are kept.

Label a pair by setting ``"same"`` to true (the CJ product can be sold as the radar product: same
kind, size and use) or false. ``evaluate`` then prints the precision and recall of the strict
rule and of the relaxed rule at several similarity thresholds. Switch the relaxed rule on
(``scoring.margin.cj_relaxed_match``) only at a threshold with precision >= 90%: a missed
supplier leaves the margin unknown, a wrong one invents it.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import cj_dropshipping_tool, radar_common, scoring_data  # noqa: E402
from tools.supplier_scorer import compute_text_similarity  # noqa: E402
from tools.winning_score import load_scoring_config, rank_candidates  # noqa: E402

CATEGORIES = ["kitchen", "home", "pet", "fitness", "beauty", "electronics", "automotive", "fashion", "kids", "outdoor"]
THRESHOLDS = [50, 55, 60, 65]


def samples_path() -> Path:
    return radar_common.RADAR_DATA_DIR / "cj_match_samples.json"


def features(query: str, name: str) -> Dict[str, Any]:
    words = scoring_data._words(query)
    title = set(scoring_data._words(name))
    return {
        "strict": scoring_data._same_product(query, name, int(load_scoring_config()["margin"]["min_similarity"])),
        "similarity": compute_text_similarity(query, name),
        "overlap": round(sum(1 for w in words if w in title) / len(words), 2) if words else 0.0,
        "head": bool(words) and words[-1] in title,
    }


def _queries(limit: int) -> List[Dict[str, str]]:
    """Round-robin over the categories: the best passing candidates that have a retail price."""
    per_category = []
    for category in CATEGORIES:
        ranked = [
            r for r in rank_candidates(category)
            if not r["reject_reasons"] and r["pillars"]["margin"].details.get("missing") != "retail"
        ]
        per_category.append([{"query": r["query"], "title": r["title"], "category": category} for r in ranked])
    picked: List[Dict[str, str]] = []
    seen = set()
    while len(picked) < limit and any(per_category):
        for items in per_category:
            while items and len(picked) < limit:
                item = items.pop(0)
                if item["query"] not in seen:
                    seen.add(item["query"])
                    picked.append(item)
                    break
    return picked


def collect(limit: int, per_query: int) -> int:
    if not cj_dropshipping_tool.get_cj_access_token():
        print("CJ token alınmadı (CJ_API_KEY).")
        return 2
    path = samples_path()
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    labels = {(s["query"], s["name"]): s.get("same") for s in old}
    samples: List[Dict[str, Any]] = []
    for item in _queries(limit):
        raw = cj_dropshipping_tool.search_cj_products_live(item["query"])
        for p in raw[:per_query]:
            name = str(p.get("name") or "")
            samples.append({
                "category": item["category"], "radar_title": item["title"], "query": item["query"],
                "name": name, "cost": p.get("product_cost_usd"), **features(item["query"], name),
                "same": labels.get((item["query"], name)),
            })
        print(f"{item['category']:>11} | {item['query']:<28} | {len(raw)} CJ nəticəsi")
        time.sleep(2.5)  # CJ allows one request per second and a search may make two
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(samples, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{len(samples)} cüt yazıldı: {path}\nHər cütdə 'same' sahəsini true/false edin, sonra: evaluate")
    return 0


def _score(samples: List[Dict[str, Any]], predict) -> Dict[str, Any]:
    tp = sum(1 for s in samples if predict(s) and s["same"])
    fp = sum(1 for s in samples if predict(s) and not s["same"])
    fn = sum(1 for s in samples if not predict(s) and s["same"])
    return {
        "tp": tp, "fp": fp, "fn": fn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
    }


def evaluate() -> int:
    path = samples_path()
    if not path.exists():
        print("Əvvəlcə: collect")
        return 2
    samples = [s for s in json.loads(path.read_text(encoding="utf-8")) if s.get("same") is not None]
    if not samples:
        print("İşarələnmiş cüt yoxdur.")
        return 2
    overlap = float(load_scoring_config()["margin"]["relaxed_min_overlap"])
    rules = [("ciddi (indiki)", lambda s: s["strict"])]
    for x in THRESHOLDS:
        rules.append((
            f"ciddi + yumşaq, oxşarlıq >= {x}",
            lambda s, x=x: s["strict"] or (s["head"] and s["overlap"] >= overlap and s["similarity"] >= x),
        ))

    def pct(v):
        return "  -  " if v is None else f"{v:5.0%}"

    print(f"{len(samples)} işarələnmiş cüt, {sum(1 for s in samples if s['same'])} eyni məhsul\n")
    print(f"{'qayda':<34} {'TP':>3} {'FP':>3} {'FN':>3}  precision  recall")
    for name, rule in rules:
        r = _score(samples, rule)
        print(f"{name:<34} {r['tp']:>3} {r['fp']:>3} {r['fn']:>3}    {pct(r['precision'])}   {pct(r['recall'])}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="CJ başlıq uyğunluğunu ölçür")
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--queries", type=int, default=15)
    c.add_argument("--per-query", type=int, default=8)
    sub.add_parser("evaluate")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # before argparse: Azerbaijani help on a legacy code page
    args = parser.parse_args(argv)
    return collect(args.queries, args.per_query) if args.command == "collect" else evaluate()


if __name__ == "__main__":
    raise SystemExit(main())
