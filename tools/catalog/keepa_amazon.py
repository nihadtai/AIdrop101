"""
Amazon through Keepa
====================

    python -m tools.catalog.keepa_amazon [--requests 5]

Keepa (https://keepa.com/#!api, the key in ``KEEPA_API_KEY``) sells Amazon data for tokens: a plan
refills a number of tokens a minute (``refillRate``; the €49 plan 20, 28,800 a day) and every answer
says how many are left (``tokensLeft``). Nothing runs while the key is empty.

The worker calls ``run`` every turn; a run spends the tokens that refilled since the last one:

1. sub-categories (``/category``, every ``tree_refresh_days``): the largest ``children_per_root``
   sub-categories of each root in ``categories``;
2. Best Sellers lists (``/bestsellers``, ~``list_tokens`` tokens each, at most
   ``max_lists_per_run`` a run), each every ``list_refresh_days``. A list's first ``top_per_list``
   ASINs are kept; a stored product takes its new place (``rank``: its best place on any Keepa
   list) at once, and one that left every list loses it;
3. product details (``/product?stats=..&history=0``, 1 token an ASIN, ``batch`` ASINs a request):
   title, image, price, sales rank, units bought last month (``monthlySold``), rating and reviews of
   the listed ASINs whose numbers are older than ``product_refresh_days``, best places first.

The rows are internal signals (``public = 0``): Amazon's data stays on the server.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from tools import radar_common
from tools.catalog import db, feed, settings

logger = logging.getLogger(__name__)

API = "https://api.keepa.com"
KEY_ENV = "KEEPA_API_KEY"
SOURCE = "amazon"   # the same rows as the radar's Amazon lists (item key: the ASIN)
STATE = "keepa"     # source_state: tree, list:<category id>
RUN = "keepa"       # ingest_runs

KEEPA_EPOCH_MINUTES = 21564000            # Keepa time: minutes since 2011-01-01
IMAGE_BASE = "https://m.media-amazon.com/images/I/"
# Product.CsvType indexes of stats.current
AMAZON, NEW, SALES, LISTPRICE, RATING, COUNT_REVIEWS = 0, 1, 3, 4, 16, 17
SKIP_TYPES = {1, 2, 3, 4}                 # downloadable, ebook, unaccessible, invalid


class KeepaError(Exception):
    """A refused request (bad key, no subscription, bad parameters, Keepa's own failure)."""


class NoTokens(Exception):
    """429: the tokens ran out; the next run goes on."""


def api_key() -> str:
    return os.environ.get(KEY_ENV, "").strip()


def keepa_time(minutes: Any) -> Optional[str]:
    try:
        m = int(minutes)
    except (TypeError, ValueError):
        return None
    if m <= 0:
        return None
    return datetime.fromtimestamp((m + KEEPA_EPOCH_MINUTES) * 60, tz=timezone.utc).replace(microsecond=0).isoformat()


def _iso(now: datetime) -> str:
    return now.astimezone(timezone.utc).replace(microsecond=0).isoformat()


# ──────────────────────────── CLIENT ─────────────────────────────────────────

class Client:
    def __init__(self, key: str, domain: int, http_get: Callable, timeout: float):
        self.key, self.domain, self.http_get, self.timeout = key, int(domain), http_get, timeout
        self.tokens_left: Optional[int] = None
        self.refill_rate: Optional[int] = None
        self.tokens_used = 0
        self.requests = 0

    def call(self, path: str, *, domain: bool = True, **params: Any) -> Dict[str, Any]:
        query = {"key": self.key, **({"domain": self.domain} if domain else {}), **params}
        resp = self.http_get(f"{API}/{path}", params=query, timeout=self.timeout)
        self.requests += 1
        try:
            body = resp.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        if body.get("tokensLeft") is not None:
            self.tokens_left = int(body["tokensLeft"])
        if body.get("refillRate") is not None:
            self.refill_rate = int(body["refillRate"])
        self.tokens_used += int(body.get("tokensConsumed") or 0)
        status = int(resp.status_code)
        if status == 429:
            raise NoTokens("HTTP 429")
        error = body.get("error")
        if status >= 400 or error:
            if isinstance(error, dict):
                error = error.get("message") or error.get("type") or json.dumps(error)[:200]
            raise KeepaError(f"HTTP {status}: {error or 'refused'}")
        return body

    def can_spend(self, tokens: int) -> bool:
        return self.tokens_left is not None and self.tokens_left >= tokens

    def token_status(self) -> Dict[str, Any]:
        """Free: the tokens left and the refill rate."""
        return self.call("token", domain=False)


# ──────────────────────────── RECORDS ────────────────────────────────────────

def _cents(value: Any) -> Optional[float]:
    return round(value / 100.0, 2) if isinstance(value, (int, float)) and value > 0 else None


def _image(p: Dict[str, Any]) -> Optional[str]:
    images = p.get("images")
    if isinstance(images, list):
        for img in images:
            name = isinstance(img, dict) and (img.get("l") or img.get("m"))
            if name:
                return IMAGE_BASE + str(name)
    csv = str(p.get("imagesCSV") or "").split(",")[0].strip()
    return IMAGE_BASE + csv if csv else None


def product_record(p: Dict[str, Any], place: Optional[int] = None, category: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """One Keepa product -> one catalogue record (``place``: its best Best Sellers place)."""
    asin, title = str(p.get("asin") or "").strip(), str(p.get("title") or "").strip()
    if not asin or not title or p.get("productType") in SKIP_TYPES:
        return None
    stats = p.get("stats") or {}
    current = stats.get("current") or []

    def now_value(i: int) -> Optional[int]:
        v = current[i] if len(current) > i else None
        return int(v) if isinstance(v, (int, float)) and v >= 0 else None

    price = _cents(stats.get("buyBoxPrice")) or _cents(now_value(NEW)) or _cents(now_value(AMAZON))
    list_price = _cents(now_value(LISTPRICE))
    rating = now_value(RATING)
    sold = p.get("monthlySold")
    metrics: Dict[str, Any] = {
        "rank": place,
        "sales_rank": now_value(SALES) or None,
        "sold_30d": int(sold) if isinstance(sold, (int, float)) and sold > 0 else None,
    }
    if rating:
        metrics["rating"] = rating / 10.0
    if now_value(COUNT_REVIEWS) is not None:
        metrics["reviews"] = now_value(COUNT_REVIEWS)
    return {
        "source": SOURCE, "item_key": asin, "title": title,
        "category": category or feed.guess_category(title), "price": price,
        "compare_at": list_price if list_price and price and list_price > price else None,
        "currency": "USD", "image": _image(p), "url": f"https://www.amazon.com/dp/{asin}",
        "vendor": p.get("brand") or None, "published_at": keepa_time(p.get("listedSince")),
        "public": 0, "metrics": metrics,
    }


# ──────────────────────────── LISTS ──────────────────────────────────────────

def _older(at: Optional[str], days: float, now: datetime) -> bool:
    stamp = radar_common.parse_iso(at)
    return stamp is None or now - stamp >= timedelta(days=days)


def _tree(client: Client, cfg: Dict[str, Any], now: datetime, out: Dict[str, Any]) -> Dict[str, Any]:
    """``{"at", "roots": {root id: {"name", "children": [[id, name], ...]}}}``, looked up again
    every ``tree_refresh_days`` (1 lookup of up to 10 roots)."""
    tree = db.get_state(STATE, "tree") or {}
    roots = [int(c) for ids in (cfg.get("categories") or {}).values() for c in ids]
    if not cfg.get("sub_categories", True) or not roots:
        return tree
    known = {int(r) for r in (tree.get("roots") or {})}
    if not _older(tree.get("at"), float(cfg["tree_refresh_days"]), now) and set(roots) <= known:
        return tree
    info: Dict[int, Dict[str, Any]] = {}

    def lookup(ids: List[int]) -> bool:
        """Category objects by id, 10 a request (one token): ``False`` when the tokens ran out."""
        for i in range(0, len(ids), 10):
            if not client.can_spend(1):
                return False
            body = client.call("category", category=",".join(str(c) for c in ids[i:i + 10]), parents=0)
            out["lookups"] += 1
            for cid, cat in (body.get("categories") or {}).items():
                if isinstance(cat, dict):
                    info[int(cid)] = cat
        return True

    if not lookup(sorted(set(roots))):
        return tree
    kids_of = {root: [int(k) for k in (info.get(root) or {}).get("children") or []] for root in roots}
    # a root's answer names its children only by id: their names and sizes need their own lookup
    if not lookup(sorted({k for kids in kids_of.values() for k in kids if k not in info})):
        return tree
    found: Dict[str, Any] = {}
    for root, kids in kids_of.items():
        kids = sorted(kids, key=lambda k: -((info.get(k) or {}).get("productCount") or 0))
        found[str(root)] = {"name": (info.get(root) or {}).get("name"), "children": [
            [k, (info.get(k) or {}).get("name")] for k in kids[:int(cfg["children_per_root"])]]}
    tree = {"at": _iso(now), "roots": found}
    db.set_state(STATE, "tree", tree)
    return tree


def list_ids(cfg: Dict[str, Any], tree: Dict[str, Any]) -> List[Tuple[int, str, Optional[str]]]:
    """``(category id, radar category, name)`` of every Best Sellers list read: each root, then its
    sub-categories, the roots of all categories first; at most ``max_lists``."""
    roots, children = [], []
    seen: set = set()
    for radar_cat, ids in (cfg.get("categories") or {}).items():
        for root in ids:
            node = (tree.get("roots") or {}).get(str(root)) or {}
            if int(root) not in seen:
                seen.add(int(root))
                roots.append((int(root), radar_cat, node.get("name")))
            for cid, name in node.get("children") or []:
                if int(cid) not in seen:
                    seen.add(int(cid))
                    children.append((int(cid), radar_cat, name))
    return (roots + children)[:int(cfg["max_lists"])]


def places() -> Dict[str, Tuple[int, str]]:
    """``ASIN -> (best place, radar category of that list)`` over the Keepa lists read."""
    out: Dict[str, Tuple[int, str]] = {}
    for key, value in db.get_states(STATE, "list:").items():
        if not isinstance(value, dict):
            continue
        for i, asin in enumerate(value.get("asins") or [], start=1):
            if asin not in out or i < out[asin][0]:
                out[asin] = (i, value.get("category"))
    return out


def _read_lists(client: Client, cfg: Dict[str, Any], lists, now: datetime, out: Dict[str, Any]) -> None:
    states = db.get_states(STATE, "list:")
    days = float(cfg["list_refresh_days"])
    due = [lst for lst in lists if _older((states.get(f"list:{lst[0]}") or {}).get("at"), days, now)]
    due.sort(key=lambda lst: (states.get(f"list:{lst[0]}") or {}).get("at") or "")
    now_iso = _iso(now)
    for cat_id, radar_cat, name in due[:int(cfg["max_lists_per_run"])]:
        if out["requests_left"] <= 0 or not client.can_spend(int(cfg["list_tokens"])):
            out["stopped"] = out["stopped"] or "tokens"
            return
        body = client.call("bestsellers", category=cat_id)
        out["requests_left"] -= 1
        asins = [str(a) for a in ((body.get("bestSellersList") or {}).get("asinList") or [])][:int(cfg["top_per_list"])]
        if not asins:  # an unknown or empty category: the places it gave stay, it is asked again later
            old = states.get(f"list:{cat_id}") or {}
            db.set_state(STATE, f"list:{cat_id}", {**old, "at": now_iso, "category": radar_cat, "name": name,
                                                    "asins": old.get("asins") or [], "empty": True})
            out["empty_lists"] = out.get("empty_lists", 0) + 1
            continue
        db.set_state(STATE, f"list:{cat_id}", {"at": now_iso, "category": radar_cat, "name": name, "asins": asins})
        out["lists"] += 1
        # every list read whole: who left all the Keepa lists loses the place, the rest take the best
        out["left_list"] += feed._left_list(SOURCE, f"keepa:{cat_id}", asins, {"rank": None}, now_iso)
        best = places()
        db.update_metrics(SOURCE, {a: {"rank": best[a][0]} for a in asins if a in best}, seen_at=now_iso)


def _read_products(client: Client, cfg: Dict[str, Any], now: datetime, out: Dict[str, Any]) -> None:
    best = places()
    order = sorted(best, key=lambda a: best[a][0])
    stamps = db.metrics_times(SOURCE, order)
    days = float(cfg["product_refresh_days"])
    due = [a for a in order if _older(stamps.get(a), days, now)]
    per_asin = 2 if cfg.get("rating", True) else 1   # a rating refresh may cost one more token
    now_iso = _iso(now)
    while due and out["requests_left"] > 0:
        n = min(int(cfg["batch"]), len(due), (client.tokens_left or 0) // per_asin)
        if n < min(int(cfg["min_batch"]), len(due)):
            out["stopped"] = out["stopped"] or "tokens"
            return
        batch, due = due[:n], due[n:]
        params: Dict[str, Any] = {"asin": ",".join(batch), "stats": int(cfg["stats_days"]), "history": 0}
        if cfg.get("rating", True):
            params["rating"] = 1
        body = client.call("product", **params)
        out["requests_left"] -= 1
        records = []
        for p in body.get("products") or []:
            place, radar_cat = best.get(str(p.get("asin")), (None, None))
            rec = product_record(p, place, radar_cat)
            if rec:
                records.append(rec)
        saved = db.upsert_products(records, seen_at=now_iso)
        out["asked"] += len(batch)
        for k in ("items", "new", "updated", "metric_rows"):
            out[k] += saved[k]


# ──────────────────────────── RUN ────────────────────────────────────────────

def run(requests: Optional[int] = None, *, now: Optional[datetime] = None, http_get: Optional[Callable] = None) -> Dict[str, Any]:
    """One run on the tokens there are (``requests``: at most that many paid requests)."""
    cfg = settings.section("keepa")
    if not cfg.get("enabled", True):
        return {"ran": False, "reason": "disabled"}
    key = api_key()
    if not key:
        return {"ran": False, "reason": "no_key"}
    now = now or datetime.now(timezone.utc)
    if http_get is None:
        import requests as _requests

        http_get = _requests.get
    client = Client(key, int(cfg["domain"]), http_get, float(cfg["timeout_s"]))
    out: Dict[str, Any] = {"ran": True, "lookups": 0, "lists": 0, "left_list": 0, "asked": 0, "items": 0,
                           "new": 0, "updated": 0, "metric_rows": 0, "stopped": None,
                           "requests_left": int(requests if requests is not None else cfg["max_requests_per_run"])}
    run_id = db.start_run(RUN)
    try:
        client.token_status()
        tree = _tree(client, cfg, now, out)
        _read_lists(client, cfg, list_ids(cfg, tree), now, out)
        _read_products(client, cfg, now, out)
    except NoTokens:
        out["stopped"] = "tokens"
    except Exception as err:  # a refused key or plan, a network failure: the worker alerts
        logger.warning(f"Keepa run failed: {err}")
        out["reason"], out["error"] = "error", f"{type(err).__name__}: {err}"[:500]
    out.pop("requests_left")
    out.update(requests=client.requests, tokens_used=client.tokens_used, tokens_left=client.tokens_left,
               refill_rate=client.refill_rate)
    db.finish_run(
        run_id, items=out["items"], new=out["new"], updated=out["updated"], requests=client.requests,
        errors=out.get("error"),
        note=f"{out['lists']} lists, {out['asked']} ASINs, tokens used {client.tokens_used}, left {client.tokens_left}"
             + (f", stopped: {out['stopped']}" if out["stopped"] else ""),
    )
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Amazon məhsulları (Keepa) kataloqa")
    parser.add_argument("--requests", type=int, help="ən çox bu qədər pullu sorğu")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        from dotenv import load_dotenv

        load_dotenv(radar_common.PROJECT_ROOT / ".env")
    except ImportError:
        pass
    out = run(args.requests)
    print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
    return 1 if out.get("reason") == "error" else 0


if __name__ == "__main__":
    raise SystemExit(main())
