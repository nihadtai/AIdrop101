"""
Shopify stores into the catalogue
=================================

    python -m tools.catalog.shopify_crawler [--stores 50] [--domain shop.com]

Reads the public catalogue of the stores whose turn has come (``stores.next_crawl``), never the
radar's own stores (``status = 'radar'``, the radar's scans feed those) nor ``opted_out`` ones:

1. a store not read yet (or of unknown currency) is first asked for ``/meta.json``: currency,
   country, whether it ships to the US, product count. A store that says it has fewer than
   ``min_products`` products is skipped without reading its products; a store whose ``meta.json``
   does not answer is still tried with ``/products.json``;
2. ``/products.json``: up to ``max_pages_per_store`` pages of ``page_size`` products;
3. the store's kind from its products (``shopify_store_validator.classify_catalogue``: dropship,
   brand or unknown) and its category (the leading category of its titles);
4. a dropship store's best-selling order (``best_selling_for_dropship``), whose places become
   ``rank``;
5. the products into the catalogue (``feed.save_store_products``), each with the category its
   title names.

Statuses: ``new`` (never read), ``active`` (read), ``skip`` (not a public Shopify catalogue, a
password page, or too small: looked at again after ``skip_recheck_days``), ``dead`` (failed
``dead_after_failures`` times in a row: again after ``dead_recheck_days``). The next visit of an
active store: after ``recrawl_days_active`` for a dropship store or one that added products, else
after ``recrawl_days_quiet``. A failure waits ``retry_days`` (1, 3, 7 days by the failures in a
row); a 429 leaves the store alone for ``rate_limited_retry_days``.

A store of a preferred currency (``preferred_currencies``, USD) or that ships to the US is read
before the others (``priority``), a dropship one of them first of all.

Shopify limits a client address across all its stores, not per store: the crawler keeps about one
request a second in all (``global_delay_s``), and ``stop_after_rate_limits`` stores in a row that
answer 429 end the run (the rest stay due for the next run).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from tools import radar_common, shopify_store_validator as ssv
from tools.catalog import db, feed, settings

logger = logging.getLogger(__name__)

SOURCE = "shopify"
CRAWL_STATUSES = ("new", "active", "skip", "dead")


class _Counter:
    """Counts the requests of one store's reading (the session is shared by all stores)."""

    def __init__(self, http):
        self.http, self.requests = http, 0

    def get(self, url: str, **kwargs):
        self.requests += 1
        return self.http.get(url, **kwargs)


class Breaker:
    """Ends a run after ``limit`` stores in a row answered 429: Shopify limits a client address
    across all its stores, so going on would only push every store back a day."""

    def __init__(self, limit: int):
        self.limit, self.in_row, self.tripped = max(1, int(limit)), 0, False
        self._lock = threading.Lock()

    def record(self, outcome: str) -> None:
        with self._lock:
            self.in_row = self.in_row + 1 if outcome == "rate_limited" else 0
            if self.in_row >= self.limit:
                self.tripped = True


def _json(r) -> Optional[Any]:
    if r.status_code != 200 or "json" not in r.headers.get("content-type", ""):
        return None
    try:
        return r.json()
    except ValueError:
        return None


def fetch_meta(host: str, http) -> Tuple[int, Optional[Dict[str, Any]]]:
    """The store's ``/meta.json``: ``(status, data)``; ``data`` is ``None`` unless a JSON 200."""
    r = http.get(f"https://{host}/meta.json")
    data = _json(r)
    return r.status_code, data if isinstance(data, dict) else None


def fetch_best_selling(host: str, http) -> Tuple[int, Optional[List[str]]]:
    """Product ids of the store's best-selling order (first 50), ``None`` when it did not answer."""
    r = http.get(f"https://{host}/collections/all/products.json?limit=50&sort_by=best-selling")
    data = _json(r)
    if not isinstance(data, dict):
        return r.status_code, None
    return r.status_code, [str(p.get("id")) for p in data.get("products") or [] if isinstance(p, dict) and p.get("id")]


def _days(now: datetime, days: float) -> str:
    return (now + timedelta(days=float(days))).replace(microsecond=0).isoformat()


def _priority(currency: Optional[str], ships_to_us: Optional[bool], kind: str, cfg: Dict[str, Any]) -> int:
    preferred = (currency or "").upper() in {c.upper() for c in cfg.get("preferred_currencies") or []}
    if preferred or ships_to_us:
        return 2 if kind == "dropship" else 1
    return 0


# ──────────────────────────── ONE STORE ──────────────────────────────────────

def crawl_store(
    store: Dict[str, Any], http, cfg: Dict[str, Any], now: Optional[datetime] = None, breaker: Optional[Breaker] = None,
) -> Dict[str, Any]:
    """Read one store and write what was read: its products and its next visit. A store that fails
    is a result (``outcome``), not an exception; only a failing catalogue database raises. After
    ``breaker`` tripped the store is left as it is (``deferred``): it stays due."""
    from tools.shopify_tracker import _normalise_product  # lazy: the tracker imports the radar

    domain = store["domain"]
    if breaker is not None and breaker.tripped:
        return {"domain": domain, "outcome": "deferred", "products": 0, "new": 0, "updated": 0, "requests": 0}
    now = now or datetime.now(timezone.utc)
    now_iso = now.replace(microsecond=0).isoformat()
    info = dict(store.get("info") or json.loads(store.get("info_json") or "{}"))
    host = info.get("host") or domain
    counter = _Counter(http)
    out: Dict[str, Any] = {"domain": domain, "outcome": "failed", "products": 0, "new": 0, "updated": 0}

    def finish(outcome: str, **fields: Any) -> Dict[str, Any]:
        out.update(outcome=outcome, requests=counter.requests)
        info.update(last_outcome=outcome)
        db.update_store(domain, info=info, now=now_iso, **fields)
        if breaker is not None:
            breaker.record(outcome)
        return out

    try:
        meta = None
        if store.get("status") != "active" or not store.get("currency"):
            status, meta = fetch_meta(host, counter)
            if status == 429:
                info["rate_limited_at"] = now_iso
                return finish("rate_limited", next_crawl=_days(now, cfg["rate_limited_retry_days"]))
            if meta:
                info.update(
                    name=meta.get("name"), ships_to_us="US" in (meta.get("ships_to_countries") or []),
                    meta_products=meta.get("published_products_count"),
                )
                count = meta.get("published_products_count")
                if isinstance(count, int) and count < int(cfg["min_products"]):
                    info["reason"] = f"{count} products"
                    return finish("skip", status="skip", fail_count=0, last_crawl=now_iso, products=count,
                                  currency=meta.get("currency"), country=meta.get("country"),
                                  next_crawl=_days(now, cfg["skip_recheck_days"]))

        status, raw = ssv.fetch_catalogue(
            host, counter, pages=int(cfg["max_pages_per_store"]), limit=int(cfg["page_size"]))
        if raw is None:
            if status == 429:
                info["rate_limited_at"] = now_iso
                return finish("rate_limited", next_crawl=_days(now, cfg["rate_limited_retry_days"]))
            if status >= 500:
                raise ConnectionError(f"HTTP {status}")
            info["reason"] = f"HTTP {status}" if status != 200 else "not a JSON catalogue"
            return finish("skip", status="skip", fail_count=0, last_crawl=now_iso,
                          next_crawl=_days(now, cfg["skip_recheck_days"]))
        if len(raw) < int(cfg["min_products"]):
            info["reason"] = f"{len(raw)} products"
            return finish("skip", status="skip", fail_count=0, last_crawl=now_iso, products=len(raw),
                          next_crawl=_days(now, cfg["skip_recheck_days"]))

        total = (meta or {}).get("published_products_count", info.get("meta_products"))  # the store's own count
        total = total if isinstance(total, int) else None
        measured = ssv.classify_catalogue(raw, domain, now, total=total)
        kind = measured["kind"]
        ranks = None
        if kind == "dropship" and cfg.get("best_selling_for_dropship", True):
            _, ids = fetch_best_selling(host, counter)
            ranks = {pid: i + 1 for i, pid in enumerate(ids)} if ids is not None else None

        currency = (meta or {}).get("currency") or store.get("currency")
        country = (meta or {}).get("country") or store.get("country")
        products = [_normalise_product(p, host) for p in raw]
        res = feed.save_store_products(domain, products, ranks, now_iso, currency=currency)
        out.update(products=len(products), new=res["new"], updated=res["updated"], kind=kind)

        added = res["new"] > 0 and store.get("status") == "active"
        info.update(
            partial=status == 429, median_price=measured.get("median_price"),
            supplier_share=measured.get("supplier_share"), recent_30d=measured.get("recent_30d"),
            dropship_evidence=measured.get("dropship_evidence"), vendors=measured.get("vendors"),
            reason=None, error=None,
        )
        days = cfg["recrawl_days_active"] if kind == "dropship" or added else cfg["recrawl_days_quiet"]
        return finish(
            "ok", status="active", kind=kind, category=ssv.guess_category(measured["all_titles"]) or None,
            currency=currency, country=country, products=max(len(products), total or 0), fail_count=0,
            last_crawl=now_iso, next_crawl=_days(now, days),
            priority=_priority(currency, info.get("ships_to_us"), kind, cfg),
        )
    except Exception as err:
        fails = int(store.get("fail_count") or 0) + 1
        info["error"] = f"{type(err).__name__}: {err}"[:300]
        out["error"] = info["error"]
        if fails >= int(cfg["dead_after_failures"]):
            return finish("failed", status="dead", fail_count=fails,
                          next_crawl=_days(now, cfg["dead_recheck_days"]))
        retry = list(cfg.get("retry_days") or [1])
        return finish("failed", fail_count=fails, next_crawl=_days(now, retry[min(fails, len(retry)) - 1]))


# ──────────────────────────── RUN ────────────────────────────────────────────

def pick_stores(n: int, new_share: float, now_iso: str) -> List[Dict[str, Any]]:
    """Due stores: at most ``new_share`` of ``n`` never read, unless the known ones leave room."""
    if n <= 0:
        return []
    known = db.due_stores(["active", "skip", "dead"], n, now=now_iso)
    new = db.due_stores(["new"], n, now=now_iso)
    take_new = new[:max(int(round(n * new_share)), n - len(known))]
    return known[:n - len(take_new)] + take_new


def _session(cfg: Dict[str, Any]):
    return radar_common.PoliteSession(
        min_delay_s=float(cfg["per_host_delay_s"]), timeout_s=float(cfg["timeout_s"]),
        global_delay_s=float(cfg["global_delay_s"]), use_browser_ua=False,
    )


def run(
    max_stores: Optional[int] = None,
    *,
    domains: Optional[List[str]] = None,
    now: Optional[datetime] = None,
    http=None,
) -> Dict[str, Any]:
    """Read the due stores (at most ``max_stores``, ``max_stores_per_run``), or only ``domains``."""
    cfg = settings.section(SOURCE)
    if not cfg.get("enabled", True) and not domains:
        return {"ran": False, "reason": "disabled"}
    now = now or datetime.now(timezone.utc)
    now_iso = now.replace(microsecond=0).isoformat()
    if domains:
        names = [feed.store_domain(d) for d in domains if feed.store_domain(d)]
        db.add_stores(({"domain": d, "discovered_via": "manual"} for d in names), now=now_iso)
        stores = [s for s in (db.get_store(d) for d in names) if s and s["status"] in CRAWL_STATUSES]
    else:
        n = min(int(max_stores or cfg["max_stores_per_run"]), int(cfg["max_stores_per_run"]))
        stores = pick_stores(n, float(cfg["new_share"]), now_iso)
    if not stores:
        return {"ran": False, "reason": "nothing_due"}

    http = http or _session(cfg)
    breaker = Breaker(int(cfg.get("stop_after_rate_limits") or 5))
    run_id = db.start_run(SOURCE, note=f"{len(stores)} stores")
    with ThreadPoolExecutor(max_workers=max(1, int(cfg["workers"]))) as pool:
        results = list(pool.map(lambda s: crawl_store(s, http, cfg, now, breaker), stores))

    summary: Dict[str, Any] = {"ran": True, "stores": len(results), "ok": 0, "skip": 0, "failed": 0,
                               "rate_limited": 0, "deferred": 0, "stopped": breaker.tripped,
                               "products": 0, "new": 0, "updated": 0, "requests": 0}
    errors: Dict[str, str] = {}
    for r in results:
        summary[r["outcome"]] = summary.get(r["outcome"], 0) + 1
        for k in ("products", "new", "updated", "requests"):
            summary[k] += int(r.get(k) or 0)
        if r.get("error"):
            errors[r["domain"]] = r["error"]
    summary["errors"] = dict(list(errors.items())[:20])
    db.finish_run(run_id, items=summary["products"], new=summary["new"], updated=summary["updated"],
                  requests=summary["requests"], errors=summary["errors"] or None)
    return summary


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Shopify mağazalarının kataloqunu məhsul kataloquna oxuyur")
    parser.add_argument("--stores", type=int, help="bu dəfə oxunacaq mağaza sayı (default: max_stores_per_run)")
    parser.add_argument("--domain", action="append", help="yalnız bu mağaza (bir neçə dəfə yazmaq olar)")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    print(json.dumps(run(args.stores, domains=args.domain), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
