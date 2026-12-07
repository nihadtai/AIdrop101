"""
Radar history
=============

SnapshotStore keeps only the *last* scan, so 7/14-day velocity cannot be computed from it.
This module keeps an append-only history in ``data/radar/radar_history.db``:

* ``observations``  - one row per (source, item, list, time): rank, price, reviews, ...
* ``catalog_index`` - every product of every tracked Shopify store (used to count how many
  stores sell something, i.e. saturation)
* ``clusters`` / ``cluster_members`` - filled by ``tools.product_clusters``
* ``score_decisions`` - what users did with the products Agent 1 showed (``tools.score_calibration``),
  with the reason of a rejection when the user gave one; never pruned, it is the calibration data
* caches of paid or LLM answers: ``trend_cache``, ``cj_cache`` (1688), ``ads_cache``,
  ``social_cache`` (caption names), ``screen_cache`` (dropship fit, ``tools.product_screen``)

Item keys: Amazon = ASIN, Shopify = product URL (the only identifier old reports also carry),
TikTok Shop = product id, TikTok video / Instagram post = their id, Meta ad = landing product URL
(the ad id when there is no landing page). ``sold`` is the units-sold counter of TikTok Shop,
``views`` the plays (or likes) of a video/post and the active ad count of a Meta product,
``posted_at`` when the video/post was published or the oldest active ad started.
Recording never raises into a scan: a history failure must not lose the scan itself.
"""

from __future__ import annotations

import contextlib
import logging
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, Iterator, List, Optional

from tools import radar_common
from tools.db_utils import SQLITE_WRITE_LOCK, open_sqlite_conn

logger = logging.getLogger(__name__)

# Shopify products published this recently are recorded even without a bestseller rank.
NEW_PRODUCT_DAYS = 14

OBSERVATION_FIELDS = (
    "source", "item_key", "list_type", "observed_at", "origin", "category", "rank", "best_rank",
    "price", "compare_at", "available", "reviews", "rating", "pct_change", "title", "image", "url",
    "sold", "views", "posted_at",
)

# Columns added after the first release: ALTER TABLE for databases created before them.
_ADDED_COLUMNS = {"sold": "INTEGER", "views": "INTEGER", "posted_at": "TEXT"}
_ADDED_DECISION_COLUMNS = {"reason": "TEXT"}  # score_decisions: why the user rejected a product, when they said

_SCHEMA = """
CREATE TABLE IF NOT EXISTS observations (
    source TEXT NOT NULL, item_key TEXT NOT NULL, list_type TEXT NOT NULL DEFAULT '',
    observed_at TEXT NOT NULL, origin TEXT, category TEXT, rank INTEGER, best_rank INTEGER,
    price REAL, compare_at REAL, available INTEGER, reviews INTEGER, rating REAL,
    pct_change INTEGER, title TEXT, image TEXT, url TEXT,
    sold INTEGER, views INTEGER, posted_at TEXT,
    PRIMARY KEY (source, item_key, list_type, observed_at)
);
CREATE INDEX IF NOT EXISTS ix_obs_time ON observations (observed_at);
CREATE TABLE IF NOT EXISTS catalog_index (
    store TEXT NOT NULL, product_id TEXT NOT NULL, title TEXT NOT NULL, price REAL,
    category TEXT, published_at TEXT, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
    PRIMARY KEY (store, product_id)
);
CREATE TABLE IF NOT EXISTS clusters (
    cluster_id TEXT PRIMARY KEY, title TEXT NOT NULL, core_title TEXT NOT NULL,
    category TEXT, price REAL, created_at TEXT NOT NULL, last_seen TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cluster_members (
    source TEXT NOT NULL, item_key TEXT NOT NULL, cluster_id TEXT NOT NULL,
    added_at TEXT NOT NULL, PRIMARY KEY (source, item_key)
);
CREATE INDEX IF NOT EXISTS ix_members_cluster ON cluster_members (cluster_id);
CREATE INDEX IF NOT EXISTS ix_obs_origin ON observations (origin);
CREATE TABLE IF NOT EXISTS trend_cache (cache_key TEXT PRIMARY KEY, fetched_at TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cj_cache (cache_key TEXT PRIMARY KEY, fetched_at TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ads_cache (cache_key TEXT PRIMARY KEY, fetched_at TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS social_cache (cache_key TEXT PRIMARY KEY, fetched_at TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS screen_cache (cache_key TEXT PRIMARY KEY, fetched_at TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS score_decisions (
    decision_id TEXT PRIMARY KEY, shown_at TEXT NOT NULL, user_id TEXT NOT NULL, thread_id TEXT NOT NULL DEFAULT '',
    cluster_id TEXT NOT NULL, title TEXT, category TEXT, country TEXT, final REAL, confidence REAL,
    margin_multiple REAL, pillars TEXT, position INTEGER, decision TEXT NOT NULL DEFAULT 'shown', decided_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_decisions_cluster ON score_decisions (cluster_id);
"""


def db_path() -> str:
    return str(radar_common.RADAR_DATA_DIR / "radar_history.db")


_migrated: set = set()


def _migrate(conn: sqlite3.Connection, path: str) -> None:
    """Add the columns of ``_ADDED_COLUMNS`` an older database lacks (once per path and process)."""
    if path in _migrated:
        return
    for table, added in (("observations", _ADDED_COLUMNS), ("score_decisions", _ADDED_DECISION_COLUMNS)):
        have = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        for name, kind in added.items():
            if name not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
    conn.commit()
    _migrated.add(path)


@contextlib.contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """Serialised, committing connection to the history database."""
    with SQLITE_WRITE_LOCK:
        path = db_path()
        conn = open_sqlite_conn(path)
        try:
            conn.executescript(_SCHEMA)
            _migrate(conn, path)
            with conn:
                yield conn
        finally:
            conn.close()


def add_observations(rows: Iterable[Dict[str, Any]]) -> int:
    """Append rows (duplicates by source/item/list/time are ignored). Returns the number inserted."""
    values = []
    for row in rows:
        if not row.get("item_key") or not row.get("observed_at"):
            continue
        values.append(tuple(
            (row.get(f) or "") if f == "list_type" else row.get(f) for f in OBSERVATION_FIELDS
        ))
    if not values:
        return 0
    sql = (
        f"INSERT OR IGNORE INTO observations ({', '.join(OBSERVATION_FIELDS)}) "
        f"VALUES ({', '.join('?' * len(OBSERVATION_FIELDS))})"
    )
    with connect() as conn:
        before = conn.total_changes
        conn.executemany(sql, values)
        return conn.total_changes - before


def upsert_catalog(rows: Iterable[Dict[str, Any]]) -> int:
    """Insert/refresh catalogue products. ``first_seen`` is kept, ``last_seen`` moves forward."""
    values = [
        (r["store"], str(r["product_id"]), r["title"], r.get("price"), r.get("category"),
         r.get("published_at"), r["seen_at"], r["seen_at"])
        for r in rows if r.get("store") and r.get("product_id") and r.get("title")
    ]
    if not values:
        return 0
    with connect() as conn:
        conn.executemany(
            """
            INSERT INTO catalog_index
                (store, product_id, title, price, category, published_at, first_seen, last_seen)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(store, product_id) DO UPDATE SET
                title = excluded.title,
                price = excluded.price,
                category = COALESCE(excluded.category, catalog_index.category),
                published_at = COALESCE(excluded.published_at, catalog_index.published_at),
                first_seen = MIN(catalog_index.first_seen, excluded.first_seen),
                last_seen = MAX(catalog_index.last_seen, excluded.last_seen)
            """,
            values,
        )
    return len(values)


# ──────────────────────────── RECORDING FROM THE TRACKERS ────────────────────

def record_amazon_list(slug: str, list_type: str, items: List[Dict[str, Any]], observed_at: str) -> int:
    """Record every item of one Amazon category list."""
    try:
        return add_observations({
            "source": "amazon", "item_key": i.get("asin"), "list_type": list_type,
            "observed_at": observed_at, "origin": f"amazon:{slug}:{list_type}", "category": slug,
            "rank": i.get("rank"), "price": i.get("price"), "reviews": i.get("reviews"),
            "rating": i.get("rating"), "pct_change": i.get("pct_change"), "title": i.get("title"),
            "image": i.get("image"), "url": i.get("url"),
        } for i in items)
    except Exception as e:
        logger.warning(f"Radar history (amazon {slug}/{list_type}) not recorded: {e}")
        return 0


def _is_recent(ts: Optional[str], days: int) -> bool:
    parsed = radar_common.parse_iso(ts)
    return parsed is not None and datetime.now(timezone.utc) - parsed <= timedelta(days=days)


def record_shopify_scan(
    domain: str,
    category: str,
    products: List[Dict[str, Any]],
    previous: Dict[str, Any],
    previous_exists: bool,
    rank_map: Dict[str, int],
    signal_ids: set,
    exclude_terms: List[str],
    observed_at: str,
) -> int:
    """
    Index the whole catalogue and record observations only for products worth tracking:
    bestseller-ranked, signalling, newly added/published or changed since the last scan.
    """
    try:
        catalog, observations = [], []
        for p in products:
            if radar_common.contains_any(f"{p.get('title', '')} {p.get('product_type', '')}", exclude_terms):
                continue
            pid = p["id"]
            catalog.append({
                "store": domain, "product_id": pid, "title": p.get("title"), "price": p.get("price"),
                "category": category, "published_at": p.get("published_at"), "seen_at": observed_at,
            })
            prev = previous.get(pid)
            best_rank = rank_map.get(pid)
            changed = prev is not None and (
                prev.get("price") != p.get("price")
                or prev.get("available") != p.get("available")
                or prev.get("best_rank") != best_rank
            )
            if not (
                best_rank is not None
                or pid in signal_ids
                or changed
                or (previous_exists and prev is None)
                or _is_recent(p.get("published_at"), NEW_PRODUCT_DAYS)
            ):
                continue
            observations.append({
                "source": "shopify", "item_key": p.get("url"), "observed_at": observed_at,
                "origin": domain, "category": category, "best_rank": best_rank,
                "price": p.get("price"), "compare_at": p.get("compare_at_price"),
                "available": int(bool(p.get("available"))), "title": p.get("title"),
                "image": p.get("image"), "url": p.get("url"),
            })
        upsert_catalog(catalog)
        return add_observations(observations)
    except Exception as e:
        logger.warning(f"Radar history (shopify {domain}) not recorded: {e}")
        return 0


def prune(days: int = 120) -> int:
    """Delete observations and catalogue rows not seen for ``days``. Returns deleted row count."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    with connect() as conn:
        before = conn.total_changes
        conn.execute("DELETE FROM observations WHERE observed_at < ?", (cutoff,))
        conn.execute("DELETE FROM catalog_index WHERE last_seen < ?", (cutoff,))
        conn.execute("DELETE FROM trend_cache WHERE fetched_at < ?", (cutoff,))
        conn.execute("DELETE FROM cj_cache WHERE fetched_at < ?", (cutoff,))
        conn.execute("DELETE FROM ads_cache WHERE fetched_at < ?", (cutoff,))
        conn.execute("DELETE FROM social_cache WHERE fetched_at < ?", (cutoff,))
        conn.execute("DELETE FROM screen_cache WHERE fetched_at < ?", (cutoff,))
        return conn.total_changes - before
