"""
Score calibration log
=====================

    python -m tools.score_calibration

Agent 1 shows radar products with a winning score; this module keeps what happened to each of
them, so the pillar weights can later be set from real outcomes instead of guesses.

* ``score_decisions`` (in ``data/radar/radar_history.db``): one row per product shown on the
  approval screen, with its score, confidence, pillar scores and place. Agent 1 writes it as
  ``shown``; ``human_approval_product`` sets the decision.
* Sales: Agent 2 keeps Agent 1's product, ``radar_cluster_id`` included, in the binding
  (``product_supplier_bindings.product_json`` in ``data/orders.db``), and every order carries the
  binding SKU in ``orders.product_sku``.

The report groups the decisions by score band: how many were approved and how many customer
orders followed. The weights should only be changed once ``MIN_DECISIONS`` decisions or orders
have been collected; fewer than that is noise.
"""

from __future__ import annotations

import argparse
import json
import logging
import sqlite3
import sys
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

from tools import radar_common, radar_history

logger = logging.getLogger(__name__)

# shown: still on the screen or the run was left; not_chosen: another product was approved
DECISIONS = ("shown", "approved", "not_chosen", "rejected", "brand", "research")
# optional reason picked on the approval screen when rejecting (labels: web ProductGate, dashboard)
REJECT_REASONS = ("brand", "commodity", "low_margin", "saturated", "other")
BANDS = (0, 30, 40, 50, 60, 70)
MIN_DECISIONS = 30


def current_thread_id() -> str:
    """The pipeline thread of the running LangGraph node, or "" outside a graph run."""
    try:
        from langgraph.config import get_config

        return str((get_config().get("configurable") or {}).get("thread_id") or "")
    except Exception:
        return ""


def _pillar_scores(product: Dict[str, Any]) -> Dict[str, Optional[float]]:
    pillars = product.get("pillars") or {}
    return {
        name: (round(float(p["score"]), 1) if p.get("available") and p.get("score") is not None else None)
        for name, p in pillars.items() if isinstance(p, dict)
    }


def record_shown(
    products: Sequence[Dict[str, Any]], *, user_id: str, thread_id: str = "", country: str = "US",
    now: Optional[str] = None,
) -> List[str]:
    """One ``shown`` row per radar product, in screen order. Returns the row ids ("" for a
    product without a radar cluster, which has no score to calibrate)."""
    at = now or radar_common.utc_now_iso()
    ids: List[str] = []
    rows = []
    for position, p in enumerate(products, 1):
        cid = p.get("radar_cluster_id")
        if not cid:
            ids.append("")
            continue
        decision_id = uuid.uuid4().hex
        ids.append(decision_id)
        rows.append((
            decision_id, at, user_id, thread_id, cid, p.get("radar_title") or p.get("name") or "",
            p.get("radar_category") or "", p.get("market_country") or country,
            p.get("winning_score"), p.get("score_confidence"), p.get("margin_multiple"),
            json.dumps(_pillar_scores(p)), position,
        ))
    if rows:
        with radar_history.connect() as conn:
            conn.executemany(
                "INSERT INTO score_decisions (decision_id, shown_at, user_id, thread_id, cluster_id, title, "
                "category, country, final, confidence, margin_multiple, pillars, position) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
    return ids


def record_decisions(decisions: Dict[str, str], now: Optional[str] = None) -> int:
    """Set the decision of shown rows: ``{decision_id: decision}``. The last decision wins
    (market research first, approval later). Unknown ids and decisions are ignored."""
    wanted = {k: v for k, v in decisions.items() if k and v in DECISIONS}
    if not wanted:
        return 0
    at = now or radar_common.utc_now_iso()
    with radar_history.connect() as conn:
        before = conn.total_changes
        conn.executemany(
            "UPDATE score_decisions SET decision = ?, decided_at = ? WHERE decision_id = ?",
            [(d, at, k) for k, d in wanted.items()],
        )
        return conn.total_changes - before


def record_reasons(reasons: Dict[str, str]) -> int:
    """Store the optional reason of rejected rows: ``{decision_id: reason}`` (``REJECT_REASONS``)."""
    wanted = {k: v for k, v in reasons.items() if k and v in REJECT_REASONS}
    if not wanted:
        return 0
    with radar_history.connect() as conn:
        before = conn.total_changes
        conn.executemany("UPDATE score_decisions SET reason = ? WHERE decision_id = ?", [(r, k) for k, r in wanted.items()])
        return conn.total_changes - before


def decision_examples(limit: int = 12) -> Dict[str, List[Any]]:
    """
    What users told about shown products, newest first, one entry per title: ``good`` = titles
    they approved, ``bad`` = ``(title, reason)`` of products rejected *with* a reason (a brand
    mark counts as one). A plain rejection says nothing about the product (users reject to see
    other products) and is left out.
    """
    with radar_history.connect() as conn:
        rows = conn.execute(
            "SELECT title, decision, reason FROM score_decisions WHERE title != '' AND "
            "(decision = 'approved' OR decision = 'brand' OR (decision = 'rejected' AND reason IS NOT NULL)) "
            "ORDER BY COALESCE(decided_at, shown_at) DESC"
        ).fetchall()
    good: List[str] = []
    bad: List[tuple] = []
    seen: set = set()
    for r in rows:
        title = str(r["title"]).strip()
        if title.lower() in seen:
            continue
        seen.add(title.lower())
        if r["decision"] == "approved" and len(good) < limit:
            good.append(title)
        elif r["decision"] != "approved" and len(bad) < limit:
            bad.append((title, r["reason"] or "brand"))
    return {"good": good, "bad": bad}


def approval_decisions(shown: Iterable[Dict[str, Any]], chosen: Optional[Dict[str, Any]], decision: str) -> Dict[str, str]:
    """``{decision_id: decision}`` for an approval screen answer.

    ``approved``: the chosen product, the other shown ones become ``not_chosen``;
    ``research``: only the chosen product; ``rejected`` and ``brand``: every product given.
    """
    out: Dict[str, str] = {}
    for p in shown:
        key = str(p.get("score_decision_id") or "")
        if not key:
            continue
        if decision in ("rejected", "brand"):
            out[key] = decision
        elif p is chosen:
            out[key] = decision
        elif decision == "approved":
            out[key] = "not_chosen"
    return out


# ──────────────────────────── REPORT ─────────────────────────────────────────

def _orders_by_cluster(orders_db: str) -> Dict[str, Dict[str, int]]:
    """``{cluster_id: {"bindings", "orders", "samples"}}`` from Agent 2's bindings and the orders."""
    out: Dict[str, Dict[str, int]] = defaultdict(lambda: {"bindings": 0, "orders": 0, "samples": 0})
    try:
        conn = sqlite3.connect(Path(orders_db).resolve().as_uri() + "?mode=ro", uri=True)
    except sqlite3.Error:
        return {}
    try:
        sku_cluster: Dict[str, str] = {}
        for sku, product_json in conn.execute("SELECT binding_sku, product_json FROM product_supplier_bindings"):
            try:
                cid = (json.loads(product_json) or {}).get("radar_cluster_id")
            except ValueError:
                continue
            if cid:
                sku_cluster[sku] = cid
                out[cid]["bindings"] += 1
        for sku, order_type, count in conn.execute(
            "SELECT product_sku, order_type, COUNT(*) FROM orders GROUP BY product_sku, order_type"
        ):
            cid = sku_cluster.get(sku)
            if cid:
                out[cid]["samples" if order_type == "sample" else "orders"] += count
    except sqlite3.Error as err:  # a fresh install has no orders tables yet
        logger.info(f"Orders not read for calibration: {err}")
    finally:
        conn.close()
    return dict(out)


def _band(score: Optional[float], bands: Sequence[int]) -> str:
    s = float(score or 0)
    low = max([b for b in bands if b <= s] or [bands[0]])
    higher = [b for b in bands if b > low]
    return f"{low}-{higher[0]}" if higher else f"{low}+"


def report(orders_db: Optional[str] = None, bands: Sequence[int] = BANDS) -> Dict[str, Any]:
    """Decisions and sales per score band, plus the totals."""
    from tools.binding_store import BINDINGS_DB_PATH

    with radar_history.connect() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM score_decisions ORDER BY shown_at")]
    sales = _orders_by_cluster(orders_db or BINDINGS_DB_PATH)

    empty = lambda: {"shown": 0, "decided": 0, "approved": 0, "rejected": 0, "brand": 0, "not_chosen": 0,  # noqa: E731
                     "research": 0, "bindings": 0, "orders": 0}
    by_band: Dict[str, Dict[str, Any]] = {_band(b, bands): empty() for b in bands}
    sold_at: Dict[str, Dict[str, Any]] = {}  # the row a cluster's sales belong to: its last approval
    for r in rows:
        b = by_band[_band(r["final"], bands)]
        b["shown"] += 1
        if r["decision"] != "shown":
            b["decided"] += 1
            b[r["decision"]] += 1
        cid = r["cluster_id"]
        if cid in sales and (r["decision"] == "approved" or sold_at.get(cid, {}).get("decision") != "approved"):
            sold_at[cid] = r
    for cid, r in sold_at.items():  # once per cluster, however often it was shown
        b = by_band[_band(r["final"], bands)]
        b["bindings"] += sales[cid]["bindings"]
        b["orders"] += sales[cid]["orders"]
    for b in by_band.values():
        b["approval_rate"] = round(b["approved"] / b["decided"], 2) if b["decided"] else None

    decided = sum(b["decided"] for b in by_band.values())
    orders = sum(b["orders"] for b in by_band.values())
    return {
        "bands": by_band,
        "shown": len(rows),
        "decided": decided,
        "orders": orders,
        "enough_data": decided >= MIN_DECISIONS or orders >= MIN_DECISIONS,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Qalib məhsul balının kalibrasiya hesabatı")
    parser.add_argument("--json", action="store_true", help="hesabatı JSON kimi çıxar")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # before argparse: Azerbaijani help on a legacy code page
    args = parser.parse_args(argv)

    rep = report()
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        return 0
    print(f"Göstərilən: {rep['shown']} · qərar verilən: {rep['decided']} · müştəri sifarişi: {rep['orders']}\n")
    print(f"{'bal':>7} | {'göstərildi':>10} | {'qərar':>5} | {'təsdiq':>6} | {'faiz':>5} | {'rədd':>4} | "
          f"{'brend':>5} | {'SKU':>3} | {'sifariş':>7}")
    for name, b in rep["bands"].items():
        rate = f"{b['approval_rate']:.0%}" if b["approval_rate"] is not None else "-"
        print(f"{name:>7} | {b['shown']:>10} | {b['decided']:>5} | {b['approved']:>6} | {rate:>5} | "
              f"{b['rejected']:>4} | {b['brand']:>5} | {b['bindings']:>3} | {b['orders']:>7}")
    if not rep["enough_data"]:
        print(f"\nData hələ azdır: çəkiləri ən azı {MIN_DECISIONS} qərar və ya sifarişdən sonra dəyişin.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
