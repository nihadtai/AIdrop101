"""
Product clusters
================

Gives the same product one stable ``cluster_id`` across Shopify stores and Amazon lists.

Matching is deliberately conservative (a wrong merge later produces a wrong margin):

1. both titles are reduced to a *core title* (text before ``,|(:`` / " - ", without
   "for/with ..." tails, colours, sizes and pack words);
2. the head noun check of ``supplier_scorer.compute_text_similarity`` must pass **both ways**;
3. core tokens must overlap (Jaccard) and ``cross_radar.compute_title_similarity`` must agree;
4. prices, when both are known, may differ by at most 3x.

An item is compared only with the cluster's first member, so clusters do not drift.

CLI:  python -m tools.product_clusters
"""

from __future__ import annotations

import hashlib
import logging
import re
import sys
from collections import defaultdict
from typing import Any, Dict, List, Optional, Set

from tools import radar_common, radar_history
from tools.amazon_tracker import amazon_category_for_slug
from tools.cross_radar import compute_title_similarity
from tools.supplier_scorer import compute_text_similarity

logger = logging.getLogger(__name__)

MIN_HEAD_NOUN_SCORE = 52
MIN_TITLE_SIMILARITY = 0.45
MIN_TOKEN_JACCARD = 0.4
MAX_PRICE_RATIO = 3.0

_SPLIT_RE = re.compile(r"[,|(\[:;–—/]| - ")
_TAIL_RE = re.compile(r"\b(?:for|with|including|plus|featuring)\b.*$", re.IGNORECASE)


def core_title(title: str) -> str:
    """Order-preserving, lowercase core product words of a title."""
    head = _SPLIT_RE.split(title or "", maxsplit=1)[0]
    head = _TAIL_RE.sub("", head).strip() or head
    words = [w for w in re.findall(r"[a-z]{3,}", head.lower()) if w not in radar_common._STOPWORDS]
    return " ".join(words)


def _tokens(core: str) -> Set[str]:
    return radar_common.title_tokens(core)


def match_score(core_a: str, core_b: str, price_a: Optional[float] = None, price_b: Optional[float] = None) -> float:
    """0.0 when two core titles are not the same product, otherwise a similarity used to pick the best."""
    tok_a, tok_b = _tokens(core_a), _tokens(core_b)
    if not tok_a or not tok_b:
        return 0.0
    if price_a and price_b and max(price_a, price_b) / min(price_a, price_b) > MAX_PRICE_RATIO:
        return 0.0
    if tok_a == tok_b:
        return 1.0
    jac = radar_common.jaccard(tok_a, tok_b)
    if jac < MIN_TOKEN_JACCARD:
        return 0.0
    if min(compute_text_similarity(core_a, core_b), compute_text_similarity(core_b, core_a)) < MIN_HEAD_NOUN_SCORE:
        return 0.0
    sim, _ = compute_title_similarity(core_a, core_b)
    if sim < MIN_TITLE_SIMILARITY:
        return 0.0
    return jac


def _cluster_id(core: str, taken: Set[str]) -> str:
    basis = " ".join(sorted(_tokens(core))) or core
    base = "cl_" + hashlib.sha1(basis.encode("utf-8")).hexdigest()[:12]
    cid, n = base, 2
    while cid in taken:  # same words but rejected on price: a different product
        cid, n = f"{base}_{n}", n + 1
    return cid


def _excluded_terms() -> Dict[str, List[str]]:
    cfg = radar_common.load_radar_config()
    amazon, shopify = cfg.get("amazon", {}), cfg.get("shopify", {})
    amazon_terms = list(amazon.get("exclude_brands", [])) + list(amazon.get("exclude_terms", []))
    shopify_terms = list(shopify.get("exclude_terms", []))
    return {
        "amazon": amazon_terms,
        "shopify": shopify_terms,
        # TikTok, Instagram, Meta ads: the brand list and both term lists
        "other": amazon_terms + [t for t in shopify_terms if t not in amazon_terms],
    }


def update_clusters() -> Dict[str, int]:
    """
    Assign every observed item that has no cluster yet, and refresh ``last_seen``/category of clusters.
    Returns ``{"new_members", "new_clusters", "clusters_total"}``.
    """
    blocked = _excluded_terms()
    now = radar_common.utc_now_iso()
    new_members = new_clusters = 0

    with radar_history.connect() as conn:
        clusters = {r["cluster_id"]: dict(r) for r in conn.execute("SELECT * FROM clusters")}
        by_token: Dict[str, Set[str]] = defaultdict(set)
        for cid, c in clusters.items():
            for t in _tokens(c["core_title"]):
                by_token[t].add(cid)

        # latest observation of every item without a cluster, oldest first so ids stay stable
        pending = conn.execute(
            """
            SELECT o.source, o.item_key, o.title, o.price, o.category,
                   MAX(o.observed_at) AS last_seen, MIN(o.observed_at) AS first_seen
            FROM observations o
            LEFT JOIN cluster_members m ON m.source = o.source AND m.item_key = o.item_key
            WHERE m.item_key IS NULL
            GROUP BY o.source, o.item_key
            ORDER BY first_seen, o.source, o.item_key
            """
        ).fetchall()

        for row in pending:
            title = row["title"] or ""
            if radar_common.contains_any(title, blocked.get(row["source"], blocked["other"])):
                continue
            core = core_title(title)
            tokens = _tokens(core)
            if len(tokens) < 2:  # a single word is too ambiguous to be a product identity
                continue
            category = row["category"] or "general"
            if row["source"] == "amazon":
                category = amazon_category_for_slug(category)

            candidates: Set[str] = set()
            for t in tokens:
                candidates |= by_token.get(t, set())
            best_cid, best = None, 0.0
            for cid in sorted(candidates):
                c = clusters[cid]
                score = match_score(core, c["core_title"], row["price"], c["price"])
                if score > best:
                    best_cid, best = cid, score

            if best_cid is None:
                best_cid = _cluster_id(core, set(clusters))
                clusters[best_cid] = {
                    "cluster_id": best_cid, "title": title, "core_title": core, "category": category,
                    "price": row["price"], "created_at": now, "last_seen": row["last_seen"],
                }
                conn.execute(
                    "INSERT INTO clusters (cluster_id, title, core_title, category, price, created_at, last_seen) "
                    "VALUES (:cluster_id, :title, :core_title, :category, :price, :created_at, :last_seen)",
                    clusters[best_cid],
                )
                for t in tokens:
                    by_token[t].add(best_cid)
                new_clusters += 1

            elif clusters[best_cid]["price"] is None and row["price"]:
                # first priced member sets the reference, otherwise the price gate never applies
                clusters[best_cid]["price"] = row["price"]
                conn.execute("UPDATE clusters SET price = ? WHERE cluster_id = ?", (row["price"], best_cid))

            conn.execute(
                "INSERT OR IGNORE INTO cluster_members (source, item_key, cluster_id, added_at) VALUES (?, ?, ?, ?)",
                (row["source"], row["item_key"], best_cid, now),
            )
            new_members += 1

        conn.execute(
            """
            UPDATE clusters SET last_seen = COALESCE((
                SELECT MAX(o.observed_at) FROM cluster_members m
                JOIN observations o ON o.source = m.source AND o.item_key = m.item_key
                WHERE m.cluster_id = clusters.cluster_id
            ), last_seen)
            """
        )
        total = conn.execute("SELECT COUNT(*) FROM clusters").fetchone()[0]

    return {"new_members": new_members, "new_clusters": new_clusters, "clusters_total": total}


def cluster_observations(cluster_id: str) -> List[Dict[str, Any]]:
    """All observations of a cluster's members, oldest first."""
    with radar_history.connect() as conn:
        rows = conn.execute(
            """
            SELECT o.* FROM cluster_members m
            JOIN observations o ON o.source = m.source AND o.item_key = m.item_key
            WHERE m.cluster_id = ? ORDER BY o.observed_at
            """,
            (cluster_id,),
        ).fetchall()
    return [dict(r) for r in rows]


class CatalogIndex:
    """
    In-memory token index over all Shopify catalogues, to count how many stores sell a product.
    Build once, query many times.
    """

    def __init__(self) -> None:
        self._entries: List[tuple] = []  # (store, core_title, tokens)
        self._by_token: Dict[str, List[int]] = defaultdict(list)
        with radar_history.connect() as conn:
            rows = conn.execute("SELECT store, title FROM catalog_index").fetchall()
        for r in rows:
            core = core_title(r["title"])
            tokens = _tokens(core)
            if len(tokens) < 2:
                continue
            idx = len(self._entries)
            self._entries.append((r["store"], core, tokens))
            for t in tokens:
                self._by_token[t].append(idx)

    def stores_selling(self, title: str) -> List[str]:
        """Store domains with a product matching ``title`` (price is ignored on purpose)."""
        core = core_title(title)
        tokens = _tokens(core)
        if len(tokens) < 2:
            return []
        shared: Dict[int, int] = defaultdict(int)
        for t in tokens:
            for idx in self._by_token.get(t, []):
                shared[idx] += 1
        found: Set[str] = set()
        for idx, count in shared.items():
            store, other, _ = self._entries[idx]
            if count >= 2 and store not in found and match_score(core, other) > 0:
                found.add(store)
        return sorted(found)


if __name__ == "__main__":
    if sys.platform.startswith("win"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s — %(message)s")
    print(update_clusters())
