"""
Product catalogue database
==========================

``data/catalog/catalog.db`` (SQLite, WAL, FTS5):

* ``products``        - one row per ``(source, item_key)``: title, price, links, category, the latest
  numbers (``METRIC_FIELDS``) and, later, the signal score. ``public`` is 0 for Amazon and TikTok
  rows: they are internal signals and never leave the server in the catalogue API or an export.
* ``product_metrics`` - the numbers and the price of a product per day, written only when one of
  them changed (and once when the product first shows up with a price or a number).
* ``stores``          - Shopify stores: how they were found, what they sell, when to read them next.
* ``source_state``    - each collector's cursors and counters (JSON values).
* ``ingest_runs``     - one row per collector run: items, new, updated, requests, cost, errors.
* ``products_fts``    - full-text index of title, vendor and product type, kept by triggers.

It is a separate file from ``radar_history.db``, so bulk writes here never wait on, or slow, the
radar and Agent 1.

Item keys: Shopify ``<domain>/<product id>``, Amazon the ASIN, TikTok Shop the product id.

The numbers (``METRIC_FIELDS``):

* ``rank``       - place on a best-seller list (Shopify best-selling order, Amazon Best Sellers 1-100,
  TikTok Shop weekly top list)
* ``sales_rank`` - Amazon's own sales rank of the product (Keepa), a different scale from ``rank``
* ``sold``       - the source's running sales counter (TikTok Shop: units sold so far)
* ``sold_7d`` / ``sold_30d`` - units sold in the last 7 / 30 days, when the source reports a window
* ``reviews``, ``rating``, ``listed_num`` (CJ: how many dropshippers listed the product)
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

from tools import radar_common
from tools.db_utils import open_sqlite_conn

CATALOG_DIR = radar_common.PROJECT_ROOT / "data" / "catalog"

# Sources shown in the public catalogue; every other source is an internal signal.
PUBLIC_SOURCES = frozenset({"shopify", "aliexpress", "cj"})
BASE_FIELDS = (
    "store", "title", "category", "price", "compare_at", "currency", "image", "url", "vendor",
    "product_type", "published_at",
)
METRIC_FIELDS = ("rank", "sales_rank", "sold", "sold_7d", "sold_30d", "reviews", "rating", "listed_num")
STORE_FIELDS = (
    "platform", "kind", "category", "currency", "country", "products", "priority", "status",
    "discovered_via", "last_crawl", "next_crawl", "fail_count", "info_json",
)

_CHUNK = 500
_WRITE_LOCK = threading.RLock()
_ready: set = set()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL, item_key TEXT NOT NULL, store TEXT, title TEXT NOT NULL, core_sig TEXT,
    category TEXT, price REAL, compare_at REAL, currency TEXT, image TEXT, url TEXT, vendor TEXT,
    product_type TEXT, published_at TEXT, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1, public INTEGER NOT NULL DEFAULT 1,
    rank INTEGER, sales_rank INTEGER, sold INTEGER, sold_7d INTEGER, sold_30d INTEGER, reviews INTEGER,
    rating REAL, listed_num INTEGER,
    metrics_at TEXT, signal_score REAL, signal_json TEXT, signal_at TEXT, promoted_at TEXT,
    UNIQUE (source, item_key)
);
CREATE INDEX IF NOT EXISTS ix_products_sig ON products (core_sig);
CREATE INDEX IF NOT EXISTS ix_products_store ON products (store);
CREATE INDEX IF NOT EXISTS ix_products_seen ON products (last_seen);
CREATE INDEX IF NOT EXISTS ix_products_browse ON products (public, active, category, signal_score);
CREATE TABLE IF NOT EXISTS product_metrics (
    product_id INTEGER NOT NULL, day TEXT NOT NULL,
    rank INTEGER, sales_rank INTEGER, sold INTEGER, sold_7d INTEGER, sold_30d INTEGER, reviews INTEGER,
    rating REAL, listed_num INTEGER, price REAL,
    PRIMARY KEY (product_id, day)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS stores (
    domain TEXT PRIMARY KEY, platform TEXT NOT NULL DEFAULT 'shopify', kind TEXT NOT NULL DEFAULT 'unknown',
    category TEXT, currency TEXT, country TEXT, products INTEGER, priority INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'new', discovered_via TEXT, first_seen TEXT NOT NULL,
    last_crawl TEXT, next_crawl TEXT, fail_count INTEGER NOT NULL DEFAULT 0, info_json TEXT
);
CREATE INDEX IF NOT EXISTS ix_stores_due ON stores (status, next_crawl);
CREATE TABLE IF NOT EXISTS source_state (
    source TEXT NOT NULL, key TEXT NOT NULL, value TEXT, updated_at TEXT NOT NULL,
    PRIMARY KEY (source, key)
);
CREATE TABLE IF NOT EXISTS ingest_runs (
    id INTEGER PRIMARY KEY, source TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT,
    items INTEGER NOT NULL DEFAULT 0, new_items INTEGER NOT NULL DEFAULT 0,
    updated_items INTEGER NOT NULL DEFAULT 0, requests INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0, errors TEXT, note TEXT
);
CREATE INDEX IF NOT EXISTS ix_runs_source ON ingest_runs (source, started_at);
CREATE VIRTUAL TABLE IF NOT EXISTS products_fts USING fts5(
    title, vendor, product_type, content='products', content_rowid='id', tokenize='porter unicode61'
);
CREATE TRIGGER IF NOT EXISTS products_fts_insert AFTER INSERT ON products BEGIN
    INSERT INTO products_fts (rowid, title, vendor, product_type)
    VALUES (new.id, new.title, new.vendor, new.product_type);
END;
CREATE TRIGGER IF NOT EXISTS products_fts_delete AFTER DELETE ON products BEGIN
    INSERT INTO products_fts (products_fts, rowid, title, vendor, product_type)
    VALUES ('delete', old.id, old.title, old.vendor, old.product_type);
END;
CREATE TRIGGER IF NOT EXISTS products_fts_update AFTER UPDATE OF title, vendor, product_type ON products
WHEN old.title IS NOT new.title OR old.vendor IS NOT new.vendor OR old.product_type IS NOT new.product_type
BEGIN
    INSERT INTO products_fts (products_fts, rowid, title, vendor, product_type)
    VALUES ('delete', old.id, old.title, old.vendor, old.product_type);
    INSERT INTO products_fts (rowid, title, vendor, product_type)
    VALUES (new.id, new.title, new.vendor, new.product_type);
END;
"""

_UPSERT = """
INSERT INTO products (source, item_key, store, title, core_sig, category, price, compare_at, currency,
                      image, url, vendor, product_type, published_at, first_seen, last_seen, active, public)
VALUES (:source, :item_key, :store, :title, :core_sig, :category, :price, :compare_at, :currency,
        :image, :url, :vendor, :product_type, :published_at, :first_seen, :last_seen, 1, :public)
ON CONFLICT (source, item_key) DO UPDATE SET
    store = COALESCE(excluded.store, products.store),
    title = excluded.title,
    core_sig = excluded.core_sig,
    category = COALESCE(excluded.category, products.category),
    price = COALESCE(excluded.price, products.price),
    compare_at = CASE WHEN excluded.price IS NULL THEN products.compare_at ELSE excluded.compare_at END,
    currency = COALESCE(excluded.currency, products.currency),
    image = COALESCE(excluded.image, products.image),
    url = COALESCE(excluded.url, products.url),
    vendor = COALESCE(excluded.vendor, products.vendor),
    product_type = COALESCE(excluded.product_type, products.product_type),
    published_at = COALESCE(excluded.published_at, products.published_at),
    first_seen = MIN(products.first_seen, excluded.first_seen),
    last_seen = MAX(products.last_seen, excluded.last_seen),
    active = 1,
    public = excluded.public
"""

_METRIC_UPSERT = f"""
INSERT INTO product_metrics (product_id, day, {', '.join(METRIC_FIELDS)}, price)
VALUES (?, ?, {', '.join('?' * len(METRIC_FIELDS))}, ?)
ON CONFLICT (product_id, day) DO UPDATE SET
    {', '.join(f'{f} = excluded.{f}' for f in METRIC_FIELDS)}, price = excluded.price
"""


# ──────────────────────────── CONNECTIONS ────────────────────────────────────

def db_path() -> Path:
    return CATALOG_DIR / "catalog.db"


def _open() -> sqlite3.Connection:
    path = str(db_path())
    fresh = not os.path.exists(path)
    conn = open_sqlite_conn(path)
    if fresh or path not in _ready:
        conn.executescript(_SCHEMA)
        _ready.add(path)
    return conn


@contextlib.contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """Serialised, committing connection for writers."""
    with _WRITE_LOCK:
        conn = _open()
        try:
            with conn:
                yield conn
        finally:
            conn.close()


@contextlib.contextmanager
def read() -> Iterator[sqlite3.Connection]:
    """Connection for readers: in WAL mode it never waits for a writer."""
    conn = _open()
    try:
        yield conn
    finally:
        conn.close()


# ──────────────────────────── VALUES ─────────────────────────────────────────

def _clean(value: Any) -> Any:
    """Strings stripped, empty strings as ``None`` (so the upsert keeps the stored value)."""
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


def _num(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return None


def core_sig(title: str) -> Optional[str]:
    """Hash of the title's core words (``product_clusters.core_title``); ``None`` under two words.

    The same product sold by many stores gets one signature as long as its core words agree:
    cheap enough for a million rows, exact matching is left to the radar's clusters.
    """
    from tools.product_clusters import core_title  # lazy: the clusters module imports the trackers

    tokens = radar_common.title_tokens(core_title(title or ""))
    if len(tokens) < 2:
        return None
    return hashlib.sha1(" ".join(sorted(tokens)).encode("utf-8")).hexdigest()[:16]


def _record(r: Dict[str, Any], seen_at: str) -> Optional[Dict[str, Any]]:
    source = str(_clean(r.get("source")) or "").lower()
    key = _clean(str(r.get("item_key") or ""))
    title = _clean(r.get("title"))
    if not source or not key or not title:
        return None
    rec = {f: _clean(r.get(f)) for f in BASE_FIELDS}
    rec["title"] = str(title)[:500]
    rec["price"], rec["compare_at"] = _num(rec["price"]), _num(rec["compare_at"])
    if rec["category"]:
        rec["category"] = str(rec["category"]).lower()
    if rec["currency"]:
        rec["currency"] = str(rec["currency"]).upper()
    if rec["store"]:
        rec["store"] = str(rec["store"]).lower()
    public = r.get("public")
    rec.update(
        source=source, item_key=key, core_sig=r.get("core_sig") or core_sig(rec["title"]),
        first_seen=r.get("first_seen") or seen_at, last_seen=r.get("last_seen") or seen_at,
        public=int(bool(public)) if public is not None else int(source in PUBLIC_SOURCES),
    )
    if isinstance(r.get("metrics"), dict):
        rec["metrics"] = {f: r["metrics"][f] for f in METRIC_FIELDS if f in r["metrics"]}
    return rec


# ──────────────────────────── PRODUCTS ───────────────────────────────────────

def _existing(conn: sqlite3.Connection, keys: Sequence[Tuple[str, str]]) -> Dict[Tuple[str, str], sqlite3.Row]:
    """``(source, item_key) -> row`` (id, price and the numbers) of the stored products."""
    by_source: Dict[str, List[str]] = {}
    for source, key in keys:
        by_source.setdefault(source, []).append(key)
    out: Dict[Tuple[str, str], sqlite3.Row] = {}
    for source, items in by_source.items():
        for i in range(0, len(items), _CHUNK):
            part = items[i:i + _CHUNK]
            rows = conn.execute(
                f"SELECT id, item_key, price, {', '.join(METRIC_FIELDS)} FROM products "
                f"WHERE source = ? AND item_key IN ({', '.join('?' * len(part))})",
                [source, *part],
            )
            for row in rows:
                out[(source, row["item_key"])] = row
    return out


def _write_metrics(
    conn: sqlite3.Connection,
    recs: Sequence[Dict[str, Any]],
    before: Dict[Tuple[str, str], sqlite3.Row],
    after: Dict[Tuple[str, str], sqlite3.Row],
    seen_at: str,
) -> int:
    """Store the given numbers and add a history row where a number or the price changed. The row's
    day is when the record was seen (``last_seen``; an imported record keeps its own)."""
    updates, history = [], []
    for r in recs:
        key = (r["source"], r["item_key"])
        row = after.get(key)
        if row is None:
            continue
        at = r.get("last_seen") or seen_at
        day = at[:10]
        prev = before.get(key)
        numbers = {f: (prev[f] if prev is not None else None) for f in METRIC_FIELDS}
        given = r.get("metrics")
        if given:
            numbers.update(given)
            updates.append((*[numbers[f] for f in METRIC_FIELDS], at, row["id"]))
        price = r.get("price") if r.get("price") is not None else (prev["price"] if prev is not None else None)
        if prev is None:
            changed = price is not None or any(v is not None for v in numbers.values())
        else:
            changed = price != prev["price"] or any(numbers[f] != prev[f] for f in METRIC_FIELDS)
        if changed:
            history.append((row["id"], day, *[numbers[f] for f in METRIC_FIELDS], price))
    if updates:
        conn.executemany(
            f"UPDATE products SET {', '.join(f'{f} = ?' for f in METRIC_FIELDS)}, metrics_at = ? WHERE id = ?",
            updates,
        )
    if history:
        conn.executemany(_METRIC_UPSERT, history)
    return len(history)


def upsert_products(records: Iterable[Dict[str, Any]], *, seen_at: Optional[str] = None) -> Dict[str, int]:
    """
    Insert or refresh products. A record needs ``source``, ``item_key`` and ``title``; the other
    ``BASE_FIELDS`` are optional and a missing one keeps the stored value. ``public`` defaults to
    the source (``PUBLIC_SOURCES``). ``metrics`` (a dict of some ``METRIC_FIELDS``) sets those
    numbers; ``None`` clears one. ``first_seen``/``last_seen`` default to ``seen_at`` (now).
    Returns ``{"items", "new", "updated", "metric_rows"}``.
    """
    seen_at = seen_at or radar_common.utc_now_iso()
    recs: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for r in records:
        rec = _record(r, seen_at)
        if rec:
            recs[(rec["source"], rec["item_key"])] = rec
    out = {"items": len(recs), "new": 0, "updated": 0, "metric_rows": 0}
    if not recs:
        return out
    items = list(recs.values())
    with connect() as conn:
        for i in range(0, len(items), _CHUNK):
            chunk = items[i:i + _CHUNK]
            keys = [(r["source"], r["item_key"]) for r in chunk]
            before = _existing(conn, keys)
            conn.executemany(_UPSERT, chunk)
            after = _existing(conn, keys)
            out["new"] += sum(1 for k in keys if k not in before)
            out["updated"] += sum(1 for k in keys if k in before)
            out["metric_rows"] += _write_metrics(conn, chunk, before, after, seen_at)
    return out


def update_metrics(source: str, values: Dict[str, Dict[str, Any]], *, seen_at: Optional[str] = None) -> int:
    """
    Set some numbers of stored products: ``item_key -> {field: value}`` (``None`` clears a
    number). Unknown products are skipped. Returns the history rows written.
    """
    seen_at = seen_at or radar_common.utc_now_iso()
    source = source.strip().lower()
    recs = [
        {"source": source, "item_key": str(k), "price": None,
         "metrics": {f: v for f, v in (m or {}).items() if f in METRIC_FIELDS}}
        for k, m in values.items() if k
    ]
    if not recs:
        return 0
    written = 0
    with connect() as conn:
        for i in range(0, len(recs), _CHUNK):
            chunk = recs[i:i + _CHUNK]
            stored = _existing(conn, [(r["source"], r["item_key"]) for r in chunk])
            written += _write_metrics(conn, chunk, stored, stored, seen_at)
    return written


def get_product(source: str, item_key: str) -> Optional[Dict[str, Any]]:
    with read() as conn:
        row = conn.execute("SELECT * FROM products WHERE source = ? AND item_key = ?", (source, item_key)).fetchone()
    return dict(row) if row else None


def metrics_times(source: str, keys: Sequence[str]) -> Dict[str, Optional[str]]:
    """``item_key -> metrics_at`` (when its numbers were last set) of the stored products among ``keys``."""
    keys = [str(k) for k in keys if k]
    out: Dict[str, Optional[str]] = {}
    with read() as conn:
        for i in range(0, len(keys), _CHUNK):
            part = keys[i:i + _CHUNK]
            rows = conn.execute(
                f"SELECT item_key, metrics_at FROM products WHERE source = ? "
                f"AND item_key IN ({', '.join('?' * len(part))})", [source, *part])
            out.update({r["item_key"]: r["metrics_at"] for r in rows})
    return out


def product_history(product_id: int) -> List[Dict[str, Any]]:
    with read() as conn:
        rows = conn.execute("SELECT * FROM product_metrics WHERE product_id = ? ORDER BY day", (product_id,))
        return [dict(r) for r in rows]


def keys_with(source: str, field: str, *, store: Optional[str] = None, category: Optional[str] = None) -> List[str]:
    """Item keys of a source's products that have the number ``field`` set (e.g. those holding a
    rank), of one store and/or category."""
    if field not in METRIC_FIELDS:
        raise ValueError(field)
    sql, params = f"SELECT item_key FROM products WHERE source = ? AND {field} IS NOT NULL", [source]
    if store is not None:
        sql += " AND store = ?"
        params.append(store.lower())
    if category is not None:
        sql += " AND category = ?"
        params.append(category.lower())
    with read() as conn:
        return [r["item_key"] for r in conn.execute(sql, params)]


# ──────────────────────────── STORES ─────────────────────────────────────────

def add_stores(rows: Iterable[Dict[str, Any]], *, now: Optional[str] = None) -> int:
    """
    Add stores (``domain`` plus any ``STORE_FIELDS``). A known store keeps its data; only its
    empty category, currency, country and ``discovered_via`` are filled. Returns how many were new.
    """
    now = now or radar_common.utc_now_iso()
    values: Dict[str, tuple] = {}
    for r in rows:
        domain = str(r.get("domain") or "").strip().lower()
        if not domain:
            continue
        values[domain] = (
            domain, r.get("platform") or "shopify", r.get("kind") or "unknown", _clean(r.get("category")),
            _clean(r.get("currency")), _clean(r.get("country")), r.get("products"), int(r.get("priority") or 0),
            r.get("status") or "new", _clean(r.get("discovered_via")), now, r.get("next_crawl"),
        )
    if not values:
        return 0
    with connect() as conn:
        known = set()
        domains = list(values)
        for i in range(0, len(domains), _CHUNK):
            part = domains[i:i + _CHUNK]
            known |= {r["domain"] for r in conn.execute(
                f"SELECT domain FROM stores WHERE domain IN ({', '.join('?' * len(part))})", part)}
        conn.executemany(
            """
            INSERT INTO stores (domain, platform, kind, category, currency, country, products, priority,
                                status, discovered_via, first_seen, next_crawl)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (domain) DO UPDATE SET
                category = COALESCE(stores.category, excluded.category),
                currency = COALESCE(stores.currency, excluded.currency),
                country = COALESCE(stores.country, excluded.country),
                discovered_via = COALESCE(stores.discovered_via, excluded.discovered_via)
            """,
            list(values.values()),
        )
    return len(set(values) - known)


def update_store(domain: str, *, now: Optional[str] = None, **fields: Any) -> None:
    """Set fields of a store (``info`` is stored as JSON); an unknown store is added."""
    domain = domain.strip().lower()
    if "info" in fields:
        fields["info_json"] = json.dumps(fields.pop("info"), ensure_ascii=False)
    unknown = set(fields) - set(STORE_FIELDS)
    if unknown:
        raise ValueError(f"unknown store fields: {sorted(unknown)}")
    now = now or radar_common.utc_now_iso()
    cols = list(fields)
    with connect() as conn:
        conn.execute(
            f"INSERT INTO stores (domain, first_seen{''.join(', ' + c for c in cols)}) "
            f"VALUES (?, ?{', ?' * len(cols)}) "
            "ON CONFLICT (domain) DO " + (
                f"UPDATE SET {', '.join(f'{c} = excluded.{c}' for c in cols)}" if cols else "NOTHING"
            ),
            [domain, now, *[fields[c] for c in cols]],
        )


def fill_store_counts() -> int:
    """Stores of unknown size take the number of their active products in the catalogue."""
    with connect() as conn:
        return conn.execute(
            "UPDATE stores SET products = (SELECT COUNT(*) FROM products p "
            "WHERE p.source = stores.platform AND p.store = stores.domain AND p.active = 1) "
            "WHERE products IS NULL"
        ).rowcount


def get_store(domain: str) -> Optional[Dict[str, Any]]:
    with read() as conn:
        row = conn.execute("SELECT * FROM stores WHERE domain = ?", (domain.strip().lower(),)).fetchone()
    if not row:
        return None
    store = dict(row)
    store["info"] = json.loads(store.pop("info_json") or "{}")
    return store


def due_stores(statuses: Sequence[str], limit: int, *, now: Optional[str] = None) -> List[Dict[str, Any]]:
    """Stores of ``statuses`` whose ``next_crawl`` has come (or is not set): highest priority, longest waiting first."""
    if limit <= 0 or not statuses:
        return []
    now = now or radar_common.utc_now_iso()
    with read() as conn:
        rows = conn.execute(
            f"SELECT * FROM stores WHERE status IN ({', '.join('?' * len(statuses))}) "
            "AND (next_crawl IS NULL OR next_crawl <= ?) "
            "ORDER BY priority DESC, COALESCE(next_crawl, '') ASC, domain LIMIT ?",
            [*statuses, now, int(limit)],
        ).fetchall()
    return [dict(r) for r in rows]


def store_domains(statuses: Optional[Sequence[str]] = None) -> set:
    with read() as conn:
        if statuses:
            rows = conn.execute(
                f"SELECT domain FROM stores WHERE status IN ({', '.join('?' * len(statuses))})", list(statuses))
        else:
            rows = conn.execute("SELECT domain FROM stores")
        return {r["domain"] for r in rows}


# ──────────────────────────── STATE AND RUNS ─────────────────────────────────

def get_state(source: str, key: str, default: Any = None) -> Any:
    with read() as conn:
        row = conn.execute("SELECT value FROM source_state WHERE source = ? AND key = ?", (source, key)).fetchone()
    if row is None or row["value"] is None:
        return default
    return json.loads(row["value"])


def get_states(source: str, prefix: str = "") -> Dict[str, Any]:
    """``key -> value`` of a source's state whose key starts with ``prefix``."""
    with read() as conn:
        rows = conn.execute(
            "SELECT key, value FROM source_state WHERE source = ? AND substr(key, 1, ?) = ?",
            (source, len(prefix), prefix),
        ).fetchall()
    return {r["key"]: json.loads(r["value"]) if r["value"] is not None else None for r in rows}


def set_state(source: str, key: str, value: Any) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO source_state (source, key, value, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (source, key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (source, key, json.dumps(value, ensure_ascii=False), radar_common.utc_now_iso()),
        )


def start_run(source: str, note: str = "") -> int:
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO ingest_runs (source, started_at, note) VALUES (?, ?, ?)",
            (source, radar_common.utc_now_iso(), note or None),
        )
        return int(cur.lastrowid)


def finish_run(
    run_id: int,
    *,
    items: int = 0,
    new: int = 0,
    updated: int = 0,
    requests: int = 0,
    cost_usd: float = 0.0,
    errors: Any = None,
    note: Optional[str] = None,
) -> None:
    if errors is not None and not isinstance(errors, str):
        errors = json.dumps(errors, ensure_ascii=False)[:4000] if errors else None
    with connect() as conn:
        conn.execute(
            "UPDATE ingest_runs SET finished_at = ?, items = ?, new_items = ?, updated_items = ?, requests = ?, "
            "cost_usd = ?, errors = ?, note = COALESCE(?, note) WHERE id = ?",
            (radar_common.utc_now_iso(), int(items), int(new), int(updated), int(requests),
             round(float(cost_usd), 4), errors, note, int(run_id)),
        )


def last_runs(limit: int = 20, source: Optional[str] = None) -> List[Dict[str, Any]]:
    with read() as conn:
        if source:
            rows = conn.execute(
                "SELECT * FROM ingest_runs WHERE source = ? ORDER BY id DESC LIMIT ?", (source, int(limit)))
        else:
            rows = conn.execute("SELECT * FROM ingest_runs ORDER BY id DESC LIMIT ?", (int(limit),))
        return [dict(r) for r in rows]


# ──────────────────────────── MAINTENANCE AND STATS ──────────────────────────

def _cutoff(days: float, now: Optional[datetime]) -> str:
    now = now or datetime.now(timezone.utc)
    return (now - timedelta(days=days)).replace(microsecond=0).isoformat()


def deactivate_stale(days: float = 60, *, now: Optional[datetime] = None) -> int:
    """Products not seen for ``days`` leave the catalogue views (``active = 0``)."""
    with connect() as conn:
        cur = conn.execute("UPDATE products SET active = 0 WHERE active = 1 AND last_seen < ?", (_cutoff(days, now),))
        return cur.rowcount


def prune(days: float = 180, *, now: Optional[datetime] = None) -> Dict[str, int]:
    """Delete inactive products not seen for ``days`` and history older than ``days``.
    Returns ``{"products", "metric_rows"}`` deleted."""
    cutoff = _cutoff(days, now)
    with connect() as conn:
        stale = "SELECT id FROM products WHERE active = 0 AND last_seen < ?"
        history = conn.execute(f"DELETE FROM product_metrics WHERE product_id IN ({stale})", (cutoff,)).rowcount
        products = conn.execute("DELETE FROM products WHERE active = 0 AND last_seen < ?", (cutoff,)).rowcount
        history += conn.execute("DELETE FROM product_metrics WHERE day < ?", (cutoff[:10],)).rowcount
    return {"products": products, "metric_rows": history}


def optimize() -> None:
    """Fresh query planner statistics and a WAL file folded back into the database."""
    with connect() as conn:
        conn.execute("PRAGMA optimize")
    with read() as conn:
        conn.execute("PRAGMA wal_checkpoint(PASSIVE)")


def stats(*, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Products per source and category, stores per status and kind, the last run of each source."""
    day_ago = _cutoff(1, now)
    with read() as conn:
        sources = [dict(r) for r in conn.execute(
            "SELECT source, COUNT(*) AS total, SUM(active) AS active, SUM(public) AS public, "
            "SUM(first_seen >= ?) AS new_24h FROM products GROUP BY source ORDER BY total DESC", (day_ago,))]
        categories = [dict(r) for r in conn.execute(
            "SELECT COALESCE(category, '') AS category, COUNT(*) AS products FROM products "
            "WHERE active = 1 GROUP BY 1 ORDER BY 2 DESC")]
        stores = [dict(r) for r in conn.execute(
            "SELECT status, kind, COUNT(*) AS stores, COALESCE(SUM(products), 0) AS products FROM stores "
            "GROUP BY status, kind ORDER BY stores DESC")]
        runs = [dict(r) for r in conn.execute(
            "SELECT r.* FROM ingest_runs r JOIN (SELECT source, MAX(id) AS id FROM ingest_runs GROUP BY source) l "
            "ON l.id = r.id ORDER BY r.source")]
        metric_rows = conn.execute("SELECT COUNT(*) FROM product_metrics").fetchone()[0]
    return {
        "products": sum(s["total"] for s in sources),
        "public": sum(int(s["public"] or 0) for s in sources),
        "sources": sources, "categories": categories, "stores": stores,
        "metric_rows": metric_rows, "last_runs": runs,
    }
