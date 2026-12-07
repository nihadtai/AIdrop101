"""
External data behind the winning-product score, with caching:

* Google Trends series through the Apify actor ``apify/google-trends-scraper`` (paid, 72h cache);
* retail price from the Shopify catalogue index;
* how many SaaS users were already shown a product.

Nothing here scores anything; see ``tools.winning_score``. No function raises for a missing key
or a failed request: the caller gets "no data".
"""

from __future__ import annotations

import json
import logging
import re
import statistics
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from tools import apify_adapter, radar_common, radar_history
from tools.product_clusters import core_title, match_score

logger = logging.getLogger(__name__)


_FULLWIDTH = str.maketrans({"，": ", ", "、": ", ", "；": "; ", "：": ": ", "｜": "|", "（": "(", "＆": "&", "－": "-"})


def _sourcing_core(title: str) -> str:
    # Amazon sellers write CJK punctuation; core_title splits only on ASCII, so one fullwidth
    # comma used to glue the whole title into the query ("heating cute portab").
    return core_title((title or "").translate(_FULLWIDTH)) or title


def sourcing_query(title: str) -> str:
    """2-3 word head-noun query used for Google Trends and the catalogue price search."""
    from agents.product_research import _extract_sourcing_query  # lazy: agents import the LLM client

    return _extract_sourcing_query(_sourcing_core(title)).lower()


def _fresh(fetched_at: Optional[str], hours: float) -> bool:
    parsed = radar_common.parse_iso(fetched_at)
    return parsed is not None and datetime.now(timezone.utc) - parsed <= timedelta(hours=hours)


def _cache_get(table: str, key: str) -> Optional[Dict[str, Any]]:
    return _cache_get_many(table, [key]).get(key)


def _cache_get_many(table: str, keys: List[str]) -> Dict[str, Dict[str, Any]]:
    """``{key: {"fetched_at", "payload"}}`` for the keys in the cache, read over one connection."""
    keys = list(dict.fromkeys(keys))
    found: Dict[str, Dict[str, Any]] = {}
    if not keys:
        return found
    with radar_history.connect() as conn:
        for start in range(0, len(keys), 500):  # SQLite caps the number of bound parameters
            chunk = keys[start:start + 500]
            rows = conn.execute(
                f"SELECT cache_key, fetched_at, payload FROM {table} WHERE cache_key IN ({','.join('?' * len(chunk))})",
                chunk,
            ).fetchall()
            for row in rows:
                found[row["cache_key"]] = {"fetched_at": row["fetched_at"], "payload": json.loads(row["payload"])}
    return found


def _cache_put(table: str, key: str, payload: Any, fetched_at: str) -> None:
    with radar_history.connect() as conn:
        conn.execute(
            f"INSERT OR REPLACE INTO {table} (cache_key, fetched_at, payload) VALUES (?, ?, ?)",
            (key, fetched_at, json.dumps(payload)),
        )


# ──────────────────────────── GOOGLE TRENDS ──────────────────────────────────

def _trends_url(keyword: str, geo: str) -> str:
    return "https://trends.google.com/trends/explore?" + f"date=today%203-m&geo={geo}&q={keyword.replace(' ', '%20')}"


def _parse_trend_item(item: Dict[str, Any]) -> List[float]:
    """Daily interest values, oldest first; the unfinished last period is dropped."""
    points = []
    for p in item.get("interestOverTime_timelineData") or []:
        value = p.get("value")
        if p.get("isPartial") or not isinstance(value, list) or not value:
            continue
        points.append((int(p.get("time") or 0), float(value[0])))
    return [v for _, v in sorted(points)]


def _run_primary_trends(batch: List[str], geo: str, cfg: Dict[str, Any]) -> Dict[str, List[float]]:
    per_result = float(cfg.get("per_result_usd", 0.006))
    start = float(cfg.get("start_usd", 0.00005))
    items = apify_adapter.run_actor(
        cfg.get("actor", "apify~google-trends-scraper"),
        {"searchTerms": batch, "isMultiple": False, "geo": geo, "timeRange": cfg.get("time_range", "today 3-m")},
        max_charge_usd=start + len(batch) * per_result + 0.01,
        start_usd=start,
        per_result_usd=per_result,
        timeout_s=int(cfg.get("timeout_s", 290)),
        purpose="trends",
    )
    by_term = {
        str(i.get("searchTerm") or i.get("inputUrlOrTerm") or "").strip().lower(): _parse_trend_item(i)
        for i in items if isinstance(i, dict)
    }
    return _require_known_shape(items, batch, by_term)


def _parse_backup_items(items: List[Dict[str, Any]], batch: List[str]) -> Dict[str, List[float]]:
    """
    ``unitbytes`` output: flat rows ``{keyword, date, value}`` or legacy ``{data: [{date, <kw>: v}]}``.
    It marks no unfinished day in flat mode, so the newest point is always dropped.
    """
    points: Dict[str, List[tuple]] = defaultdict(list)
    wanted = {k.lower() for k in batch}
    for item in items:
        if not isinstance(item, dict) or item.get("error"):
            continue
        if "keyword" in item and "value" in item:
            points[str(item["keyword"]).strip().lower()].append((str(item.get("date")), float(item["value"])))
        for row in item.get("data") or []:
            for key, value in row.items():
                if str(key).lower() in wanted:
                    points[str(key).lower()].append((str(row.get("date")), float(value)))
    return {kw: [v for _, v in sorted(rows)][:-1] for kw, rows in points.items()}


def _run_backup_trends(batch: List[str], geo: str, cfg: Dict[str, Any]) -> Dict[str, List[float]]:
    # worst case: every daily point is billed as one result
    per_result = float(cfg.get("backup_per_result_usd", 0.00045))
    items = apify_adapter.run_actor(
        cfg["backup_actor"],
        {"scrape_type": "interest_over_time", "keywords": batch, "compare_keywords": False,
         "output_format": "flat", "timeframe_type": "predefined",
         "predefined_timeframe": cfg.get("time_range", "today 3-m"),
         "geo_selection_type": "Common Countries", "common_geo": geo},
        max_charge_usd=len(batch) * 95 * per_result + 0.02,
        start_usd=float(cfg.get("backup_start_usd", 0.00005)),
        per_result_usd=per_result,
        timeout_s=int(cfg.get("timeout_s", 290)),
        purpose="trends",
    )
    return _require_known_shape(items, batch, _parse_backup_items(items, batch))


def _require_known_shape(items: list, batch: List[str], by_term: Dict[str, List[float]]) -> Dict[str, List[float]]:
    """An unexpected output shape must not be cached as "no data" for every keyword."""
    if items and not any(by_term.get(k.lower()) for k in batch):
        keys = sorted(items[0])[:12] if isinstance(items[0], dict) else []
        raise apify_adapter.ApifyError(f"Google Trends output not understood, keys: {keys}")
    return by_term


def _fetch_trend_batch(batch: List[str], geo: str, cfg: Dict[str, Any]) -> Dict[str, List[float]]:
    try:
        return _run_primary_trends(batch, geo, cfg)
    except apify_adapter.ApifyError as e:
        if not cfg.get("backup_actor"):
            raise
        logger.warning(f"Primary Google Trends actor failed, using the backup: {e}")
        return _run_backup_trends(batch, geo, cfg)


def _cached_trends(keywords: List[str], cfg: Dict[str, Any]) -> tuple:
    """``(result, missing)``: cached series with data, and keywords with no fresh cache entry."""
    geo = cfg.get("geo", "US")
    ttl = float(cfg.get("ttl_hours", 72))
    result: Dict[str, Dict[str, Any]] = {}
    missing: List[str] = []
    wanted = list(dict.fromkeys(k for k in keywords if k))
    hits = _cache_get_many("trend_cache", [f"{geo}:{kw}" for kw in wanted])
    for kw in wanted:
        hit = hits.get(f"{geo}:{kw}")
        if hit and _fresh(hit["fetched_at"], ttl):
            if hit["payload"]:  # an empty series is a cached "no data"
                result[kw] = {"series": hit["payload"], "fetched_at": hit["fetched_at"], "url": _trends_url(kw, geo)}
        else:
            missing.append(kw)
    return result, missing


def missing_trends(keywords: List[str], cfg: Dict[str, Any]) -> List[str]:
    """Keywords that have never been asked (or whose answer expired): a fetch could still change them."""
    return _cached_trends(keywords, cfg)[1]


def get_trends(keywords: List[str], cfg: Dict[str, Any], *, fetch: bool) -> Dict[str, Dict[str, Any]]:
    """
    ``{keyword: {"series": [...], "fetched_at", "url"}}`` for every keyword with data.
    With ``fetch`` the missing/expired keywords are requested from Apify in batches.
    """
    geo = cfg.get("geo", "US")
    result, missing = _cached_trends(keywords, cfg)

    if not fetch or not missing or not cfg.get("enabled", True):
        return result

    batch_size = int(cfg.get("batch_size", 20))
    for start in range(0, len(missing), batch_size):
        batch = missing[start:start + batch_size]
        try:
            by_term = _fetch_trend_batch(batch, geo, cfg)
        except apify_adapter.ApifyError as e:
            logger.warning(f"Google Trends not fetched: {e}")
            break
        now = radar_common.utc_now_iso()
        for kw in batch:
            series = by_term.get(kw.lower(), [])
            _cache_put("trend_cache", f"{geo}:{kw}", series, now)
            if series:
                result[kw] = {"series": series, "fetched_at": now, "url": _trends_url(kw, geo)}
    return result


# ──────────────────────────── RETAIL PRICE FROM THE CATALOGUE ────────────────

def _words(text: str) -> List[str]:
    return [w.rstrip("s") for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in radar_common._STOPWORDS]


class CatalogPrices:
    """
    Shopify catalogue products whose title contains every word of a 2-3 word query and ends in
    the same head noun. Build once, query many times.
    """

    def __init__(self) -> None:
        self._by_head: Dict[str, List[tuple]] = defaultdict(list)  # head -> (store, words, price)
        with radar_history.connect() as conn:
            rows = conn.execute("SELECT store, title, price FROM catalog_index WHERE price > 0").fetchall()
        for r in rows:
            words = _words(core_title(r["title"]))
            if words:
                self._by_head[words[-1]].append((r["store"], set(words), float(r["price"])))

    def retail_price(
        self, query: str, anchor: Optional[float], band: List[float], min_stores: int,
        *, max_spread: Optional[float] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Median of per-store median prices; ``None`` below ``min_stores``. With an Amazon
        ``anchor`` only prices inside ``anchor * band`` count. Without one (Amazon hid its
        price) the per-store prices must agree within ``max_spread`` instead.
        """
        words = _words(query)
        if len(words) < 2 or not (anchor or max_spread):
            return None
        low, high = (anchor * band[0], anchor * band[1]) if anchor else (0.0, float("inf"))
        per_store: Dict[str, List[float]] = defaultdict(list)
        for store, title_words, price in self._by_head.get(words[-1], []):
            if set(words) <= title_words and low <= price <= high:
                per_store[store].append(price)
        if len(per_store) < min_stores:
            return None
        medians = [statistics.median(v) for v in per_store.values()]
        if not anchor and max(medians) / min(medians) > float(max_spread):
            return None
        return {"price": round(statistics.median(medians), 2), "stores": sorted(per_store)}


# ──────────────────────────── INTERNAL (SaaS) SATURATION ─────────────────────

def count_users_shown(titles: List[str]) -> Dict[str, int]:
    """``{title: number of distinct users who were already shown a matching product}``."""
    from tools import discovery_pool

    try:
        with discovery_pool._get_conn() as conn:
            rows = conn.execute("SELECT user_id, english_name FROM user_product_history").fetchall()
    except Exception as e:
        logger.debug(f"User history not readable: {e}")
        return {}
    shown = [(r["user_id"], core_title(r["english_name"])) for r in rows]
    # a match needs shared words, so only history entries sharing a word with the title are compared
    by_token: Dict[str, List[int]] = defaultdict(list)
    for i, (_, other) in enumerate(shown):
        for t in radar_common.title_tokens(other):
            by_token[t].append(i)
    result: Dict[str, int] = {}
    for title in titles:
        core = core_title(title)
        near = {i for t in radar_common.title_tokens(core) for i in by_token.get(t, ())}
        result[title] = len({shown[i][0] for i in near if match_score(core, shown[i][1]) > 0})
    return result
