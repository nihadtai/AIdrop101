"""
TikTok Shop through api.sh
==========================

    python -m tools.catalog.tiktok_api [--calls 20]

TikTok Shop has no public catalogue, so its products come from api.sh (https://api.sh/docs, the key
in ``APISH_API_KEY``; 1 credit a call, 1,000 free credits a month). Two kinds of call, each giving
the first page of TikTok's own result:

* keyword search (``/tiktok/v1/shop/search?q=``): ~25 products with price, rating, reviews and
  units sold. The keywords are per radar category in ``config/tiktok_shop_keywords.json``;
* store products (``/tiktok/v1/shop/products?url=``): a store's ~20 best-selling products. A store
  is followed once its products in one search sold ``shop_min_sold`` units.

``sold`` counts the units sold since the product was listed, so reading the same keywords and
stores again (every ``keyword_refresh_days`` / ``shop_refresh_days``) turns its change into a sales
speed: the catalogue keeps each change (``product_metrics``). The rows are internal signals
(``public = 0``).

A month's calls are capped by ``calls_per_month`` and spread over its days (at most
``max_calls_per_run`` a run, a run every ``run_every_hours``). A run stops at the provider's 402
(no credits left) and when the account's ``x-credits-remaining`` falls to ``keep_credits``.
"""

from __future__ import annotations

import argparse
import calendar
import json
import logging
import math
import os
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from tools import radar_common
from tools.catalog import db, feed, settings

logger = logging.getLogger(__name__)

API_BASE = "https://api.api.sh/tiktok/v1/shop"
KEY_ENV = "APISH_API_KEY"
SOURCE = "tiktok"        # the catalogue's TikTok rows (the radar's top lists write the same rows)
STATE = "tiktok_api"     # source_state: kw:<keyword>, shop:<seller id>, calls:<YYYY-MM>, today
RUN = "tiktok_api"       # ingest_runs
EMPTY_TIMES = 2          # a keyword that found nothing this many times in a row is not searched again


class OutOfCredits(Exception):
    """402: the account has no credits left (or a spend limit was reached)."""


class KeyRefused(Exception):
    """401/403: the key is missing, wrong, revoked or not allowed."""


def api_key() -> str:
    return os.environ.get(KEY_ENV, "").strip()


def _int(value: Any) -> Optional[int]:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _num(value: Any) -> Optional[float]:
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) else None


def _iso(now: datetime) -> str:
    return now.astimezone(timezone.utc).replace(microsecond=0).isoformat()


# ──────────────────────────── KEYWORDS AND STORES ────────────────────────────

def clean_keyword(text: str) -> str:
    """TikTok's search finds nothing for ``&`` and stumbles on apostrophes: ``Women's Tops`` ->
    ``Womens Tops``, ``Dog & Cat`` -> ``Dog Cat``."""
    text = re.sub(r"['’`]", "", str(text or ""))
    return re.sub(r"\s+", " ", re.sub(r"[&+/|]", " ", text)).strip()


def keywords(path: Optional[str] = None) -> List[Tuple[str, str]]:
    """``(keyword, radar category)`` in turns: the first keyword of every category, then the
    second... so a short run still covers the categories. A broken file gives none."""
    rel = path or settings.section("tiktok").get("keywords_file") or "config/tiktok_shop_keywords.json"
    file = radar_common.PROJECT_ROOT / rel
    try:
        raw = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        logger.error(f"TikTok keywords not read ({file.name}): {err}")
        return []
    lists = [(cat, [clean_keyword(k) for k in words if clean_keyword(k)])
             for cat, words in raw.items() if not cat.startswith("_") and isinstance(words, list)]
    out, seen = [], set()
    for i in range(max((len(w) for _, w in lists), default=0)):
        for cat, words in lists:
            if i < len(words) and words[i].lower() not in seen:
                seen.add(words[i].lower())
                out.append((words[i], cat))
    return out


def shop_url(seller_id: str, name: Optional[str] = None) -> str:
    """A store's page: TikTok goes by the id, the name part is only for show."""
    slug = re.sub(r"[^a-z0-9]+", "-", str(name or "").lower()).strip("-") or "shop"
    return f"https://shop.tiktok.com/us/store/{slug}/{seller_id}"


def product_record(p: Dict[str, Any], category: Optional[str] = None, *, guess_first: bool = False) -> Optional[Dict[str, Any]]:
    """One api.sh product (search or store list) -> one catalogue record. ``category`` is the
    keyword's (a store's products are guessed from the title first: stores sell across categories)."""
    pid, title = str(p.get("id") or "").strip(), str(p.get("title") or "").strip()
    if not pid or not title:
        return None
    seller = p.get("seller") or {}
    price, original = _num(p.get("price")), _num(p.get("original_price"))
    reviews, rating = _int(p.get("review_count")), _num(p.get("rating"))
    guessed = feed.guess_category(title)
    metrics = {"sold": _int(p.get("sold")), "reviews": reviews,
               "rating": rating if rating or reviews else None}  # 0 with no reviews: not rated yet
    return {
        "source": SOURCE, "item_key": pid, "store": (seller.get("name") or None), "title": title,
        "category": (guessed or category) if guess_first else (category or guessed),
        "price": price, "compare_at": original if original and price and original > price else None,
        "currency": p.get("currency") or "USD", "image": p.get("image"), "url": p.get("url"),
        "public": 0, "metrics": {k: v for k, v in metrics.items() if v is not None},
    }


def sellers_of(products: List[Dict[str, Any]], shops: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """``seller id -> {"name", "sold", "url"}``: the units sold of a search's products by seller."""
    urls = {str(s.get("id")): s.get("url") for s in shops or [] if s.get("id")}
    out: Dict[str, Dict[str, Any]] = {}
    for p in products:
        seller = p.get("seller") or {}
        sid = str(seller.get("id") or "").strip()
        if not sid:
            continue
        row = out.setdefault(sid, {"name": seller.get("name"), "sold": 0, "url": urls.get(sid)})
        row["sold"] += _int(p.get("sold")) or 0
    return out


# ──────────────────────────── BUDGET ─────────────────────────────────────────

def calls_allowed(now: datetime, cfg: Dict[str, Any]) -> int:
    """This run's calls: what is left of the month, spread over its remaining days, less what
    today already used, at most ``max_calls_per_run``."""
    month, day = now.strftime("%Y-%m"), now.date().isoformat()
    used_month = int(db.get_state(STATE, f"calls:{month}", 0) or 0)
    today = db.get_state(STATE, "today") or {}
    used_today = int(today.get("calls", 0)) if today.get("day") == day else 0
    cap = int(cfg["calls_per_month"])
    days_left = calendar.monthrange(now.year, now.month)[1] - now.day + 1
    daily = math.ceil(max(0, cap - (used_month - used_today)) / days_left)
    return max(0, min(int(cfg["max_calls_per_run"]), daily - used_today, cap - used_month))


def _count_calls(now: datetime, calls: int) -> None:
    if not calls:
        return
    month, day = now.strftime("%Y-%m"), now.date().isoformat()
    db.set_state(STATE, f"calls:{month}", int(db.get_state(STATE, f"calls:{month}", 0) or 0) + calls)
    today = db.get_state(STATE, "today") or {}
    db.set_state(STATE, "today", {"day": day, "calls": (int(today.get("calls", 0)) if today.get("day") == day else 0) + calls})


def is_due(now: datetime) -> bool:
    last = radar_common.parse_iso(db.get_state(STATE, "last_run_at"))
    hours = float(settings.section("tiktok").get("run_every_hours", 6))
    return last is None or now - last >= timedelta(hours=hours)


def _due(states: Dict[str, Any], prefix: str, ids: List[str], days: float, now: datetime) -> List[str]:
    """``ids`` whose last reading (``at``) is older than ``days``, never read first, in their order."""
    cutoff = now - timedelta(days=days)
    stamped = []
    for i, ident in enumerate(ids):
        at = radar_common.parse_iso((states.get(f"{prefix}{ident}") or {}).get("at"))
        if at is None or at <= cutoff:
            stamped.append((at is not None, at or now, i, ident))
    return [ident for *_, ident in sorted(stamped)]


# ──────────────────────────── CALLS ──────────────────────────────────────────

class Client:
    """api.sh calls; counts the charged ones (200 and 404) and keeps the credits left."""

    def __init__(self, key: str, http_get: Callable, timeout: float, keep_credits: int):
        self.key, self.http_get, self.timeout, self.keep = key, http_get, timeout, keep_credits
        self.charged = self.requests = 0
        self.remaining: Optional[int] = None
        self.stop: Optional[str] = None
        self._lock = threading.Lock()

    def get(self, path: str, **params: Any) -> Optional[Dict[str, Any]]:
        """The answer's JSON; ``None`` when api.sh found nothing (404, still charged). Raises
        ``OutOfCredits``, ``KeyRefused``, or ``RuntimeError`` for an answer to try again later."""
        resp = self.http_get(f"{API_BASE}/{path}", params={**params, "raw": "0"},
                             headers={"x-api-key": self.key}, timeout=self.timeout)
        status = int(resp.status_code)
        try:
            body = resp.json()
        except ValueError:
            body = None
        error = body.get("error") if isinstance(body, dict) else None
        with self._lock:
            self.requests += 1
            if status in (200, 404):
                self.charged += 1
            left = _int((resp.headers or {}).get("x-credits-remaining"))
            if left is not None:  # calls answer out of order: the lowest count is the latest
                self.remaining = left if self.remaining is None else min(self.remaining, left)
                left = self.remaining
                if left <= self.keep and not self.stop:
                    self.stop = "keep_credits"
        if status == 402:
            raise OutOfCredits(str(error or "HTTP 402"))
        if status in (401, 403):
            raise KeyRefused(f"HTTP {status}: {error or 'key refused'}")
        if status == 404:
            return None
        if status != 200 or not isinstance(body, dict):
            raise RuntimeError(f"HTTP {status}: {error or 'no JSON answer'}")
        return body


def _search(client: Client, keyword: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    body = client.get("search", q=keyword) or {}
    return list(body.get("products") or []), list(body.get("shops") or [])


def _shop(client: Client, url: str) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    body = client.get("products", url=url) or {}
    return list(body.get("products") or []), dict(body.get("shop") or {})


# ──────────────────────────── RUN ────────────────────────────────────────────

def run(calls: Optional[int] = None, *, now: Optional[datetime] = None, http_get: Optional[Callable] = None) -> Dict[str, Any]:
    """
    One run: due keywords and stores, as many calls as the budget allows (``calls``: exactly that
    many at most, budget aside). Returns a summary; nothing is raised for a call that failed.
    """
    cfg = settings.section("tiktok")
    if not cfg.get("enabled", True):
        return {"ran": False, "reason": "disabled"}
    key = api_key()
    if not key:
        return {"ran": False, "reason": "no_key"}
    now = now or datetime.now(timezone.utc)
    allowed = int(calls) if calls is not None else calls_allowed(now, cfg)
    if allowed <= 0:
        return {"ran": False, "reason": "budget"}
    if http_get is None:
        import requests

        http_get = requests.get

    words = keywords()
    category_of = dict(words)
    states = db.get_states(STATE)
    live = [w for w, _ in words if int((states.get(f"kw:{w}") or {}).get("empty", 0)) < EMPTY_TIMES]
    due_words = _due(states, "kw:", live, float(cfg["keyword_refresh_days"]), now)
    shops = {k[5:]: v for k, v in states.items() if k.startswith("shop:") and isinstance(v, dict) and not v.get("gone")}
    by_sold = sorted(shops, key=lambda s: -(shops[s].get("sold") or 0))
    due_shops = _due(states, "shop:", by_sold, float(cfg["shop_refresh_days"]), now)
    n_shops = min(len(due_shops), int(round(allowed * float(cfg["shop_share"]))))
    n_words = min(len(due_words), allowed - n_shops)
    n_shops = min(len(due_shops), allowed - n_words)
    tasks = [("shop", s) for s in due_shops[:n_shops]] + [("kw", w) for w in due_words[:n_words]]

    now_iso = _iso(now)
    run_id = db.start_run(RUN)
    client = Client(key, http_get, float(cfg["timeout_s"]), int(cfg["keep_credits"]))
    out: Dict[str, Any] = {"ran": True, "keywords": 0, "shops": 0, "shops_found": 0, "items": 0, "new": 0,
                           "updated": 0, "metric_rows": 0, "errors": {}}

    def work(task: Tuple[str, str]) -> Tuple[Tuple[str, str], Any]:
        if client.stop:
            return task, None
        kind, ident = task
        try:
            if kind == "kw":
                return task, _search(client, ident)
            info = shops[ident]
            return task, _shop(client, info.get("url") or shop_url(ident, info.get("name")))
        except OutOfCredits as err:
            client.stop = client.stop or "out_of_credits"
            return task, err
        except KeyRefused as err:
            client.stop = "key_refused"
            return task, err
        except Exception as err:
            return task, err

    records: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, int(cfg["workers"]))) as pool:
        results = list(pool.map(work, tasks))
    for (kind, ident), result in results:
        if result is None:
            continue
        if isinstance(result, Exception):
            out["errors"][f"{kind}:{ident}"] = f"{type(result).__name__}: {result}"[:300]
            continue
        if kind == "kw":
            products, found_shops = result
            category = category_of.get(ident)
            records += [r for r in (product_record(p, category) for p in products) if r]
            empty = 0 if products else int((states.get(f"kw:{ident}") or {}).get("empty", 0)) + 1
            db.set_state(STATE, f"kw:{ident}", {"at": now_iso, "products": len(products), "category": category,
                                                 **({"empty": empty} if empty else {})})
            out["keywords"] += 1
            for sid, seller in sellers_of(products, found_shops).items():
                if seller["sold"] < int(cfg["shop_min_sold"]):
                    continue
                known = shops.get(sid) or dict(states.get(f"shop:{sid}") or {})
                if not known:
                    out["shops_found"] += 1
                known.update(name=seller["name"] or known.get("name"), category=known.get("category") or category,
                             sold=max(int(known.get("sold") or 0), seller["sold"]),
                             url=seller.get("url") or known.get("url"))
                known.setdefault("found_at", now_iso)
                shops[sid] = known
                db.set_state(STATE, f"shop:{sid}", known)
        else:
            products, shop = result
            info = shops[ident]
            records += [r for r in (product_record(p, info.get("category"), guess_first=True) for p in products) if r]
            info.update(at=now_iso, products=len(products))
            if not products and not shop:
                info["gone"] = True  # api.sh found no such store: not asked again
            for field in ("sold", "rating", "followers"):
                if shop.get(field) is not None:
                    info[f"shop_{field}"] = shop[field]
            if shop.get("products") is not None:
                info["listed"] = shop["products"]
            db.set_state(STATE, f"shop:{ident}", info)
            out["shops"] += 1

    saved = db.upsert_products(records, seen_at=now_iso)
    out.update({k: saved[k] for k in ("items", "new", "updated", "metric_rows")})
    _count_calls(now, client.charged)
    if client.remaining is not None:
        db.set_state(STATE, "credits_remaining", client.remaining)
    if calls is None:
        db.set_state(STATE, "last_run_at", now_iso)
    out.update(calls=client.charged, requests=client.requests, credits_remaining=client.remaining,
               stopped=client.stop, cost_usd=round(client.charged * float(cfg["usd_per_call"]), 4))
    if client.stop == "key_refused":
        out["reason"], out["error"] = "error", next(iter(out["errors"].values()), "key refused")
    db.finish_run(
        run_id, items=out["items"], new=out["new"], updated=out["updated"], requests=client.charged,
        cost_usd=out["cost_usd"], errors=out["errors"] or None,
        note=f"{out['keywords']} keywords, {out['shops']} stores, {out['shops_found']} new stores"
             + (f", credits left {client.remaining}" if client.remaining is not None else "")
             + (f", stopped: {client.stop}" if client.stop else ""),
    )
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="TikTok Shop məhsulları (api.sh) kataloqa")
    parser.add_argument("--calls", type=int, help="bu qədər sorğu (büdcədən asılı olmadan)")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        from dotenv import load_dotenv

        load_dotenv(radar_common.PROJECT_ROOT / ".env")
    except ImportError:
        pass
    out = run(args.calls)
    print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
    return 1 if out.get("reason") == "error" else 0


if __name__ == "__main__":
    raise SystemExit(main())
