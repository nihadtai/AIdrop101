"""
Radar worker: one scan cycle at a time, from the webapp or as its own process
=============================================================================

    python -m tools.radar_worker --once [--category outdoor]
    python -m tools.radar_worker --loop [--interval 3600]

A cycle scans the category that has waited longest (its Shopify stores and Amazon lists in
parallel), runs the paid sources whose time has come (Meta Ad Library search: advertised
products and new dropship stores; TikTok Shop's weekly best sellers of every category; viral
TikTok videos and Instagram posts of shopping hashtags), rebuilds the product clusters, prunes the history and checks
the discovered stores once a day, and runs the daily enrichment when ``scoring.scheduler`` allows it. The queue is kept
in ``data/radar/scheduler_state.json``, so a restart continues where it stopped.

Only one process scans at a time: the webapp's hourly loop, this worker and a manual scan share
the lock ``data/radar/radar_cycle.lock``, and a cycle that finds it taken is skipped. On a VPS
the worker runs as its own service and the webapp gets ``BACKGROUND_JOBS=worker`` (deploy/).

Health: ``data/radar/worker_health.json`` keeps the last cycle and the failed scans in a row per
source. After ``ALERT_AFTER`` failed Amazon scans (captcha, empty lists) or Shopify scans in a
row, or ``ALERT_AFTER`` failed paid-source runs, a Telegram message is sent
(``TELEGRAM_BOT_TOKEN``), once until the source works again.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from tools import radar_common

logger = logging.getLogger(__name__)

DEFAULT_CATEGORIES = [
    "electronics", "home", "beauty", "fashion", "kitchen", "fitness", "kids", "pet", "automotive", "outdoor",
]
ALERT_AFTER = 3
PRUNE_DAYS = 120


def state_path() -> Path:
    return radar_common.RADAR_DATA_DIR / "scheduler_state.json"


def health_path() -> Path:
    return radar_common.RADAR_DATA_DIR / "worker_health.json"


def lock_path() -> Path:
    return radar_common.RADAR_DATA_DIR / "radar_cycle.lock"


def _read_json(path: Path) -> Dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


# ──────────────────────────── LOCK ───────────────────────────────────────────

def _try_lock(handle) -> bool:
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock(handle) -> None:
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


@contextlib.contextmanager
def file_lock(path: Path) -> Iterator[bool]:
    """``True`` when this caller now holds the lock file ``path``, ``False`` when another one does.

    The lock belongs to an open file, so it is released when the process dies, and two callers
    in one process (the webapp loop and a manual scan) exclude each other as well.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a+")
    locked = _try_lock(handle)
    try:
        yield locked
    finally:
        if locked:
            _unlock(handle)
        handle.close()


@contextlib.contextmanager
def cycle_lock() -> Iterator[bool]:
    """The radar's lock (``file_lock`` of ``radar_cycle.lock``)."""
    with file_lock(lock_path()) as locked:
        yield locked


# ──────────────────────────── QUEUE ──────────────────────────────────────────

def categories() -> List[str]:
    """The categories scanned in turn: those with Shopify stores in the config."""
    configured = list(radar_common.load_radar_config().get("shopify", {}).get("categories", {}))
    return configured or list(DEFAULT_CATEGORIES)


def _history_last_scans() -> Dict[str, str]:
    """Last observation per dashboard category, for categories the queue file does not know yet."""
    from tools import radar_history
    from tools.amazon_tracker import amazon_category_for_slug

    try:
        with radar_history.connect() as conn:
            rows = conn.execute(
                "SELECT category, MAX(observed_at) AS last FROM observations GROUP BY category"
            ).fetchall()
    except Exception as err:
        logger.warning(f"Radar history could not be read: {err}")
        return {}
    last: Dict[str, str] = {}
    for row in rows:
        if not row["category"]:
            continue
        cat = amazon_category_for_slug(row["category"])
        last[cat] = max(last.get(cat, ""), row["last"] or "")
    return last


def pick_category() -> str:
    """The category that has waited longest; a never scanned one first, in list order."""
    cats = categories()
    known = dict(_read_json(state_path()).get("last_scan") or {})
    if any(c not in known for c in cats):
        known = {**_history_last_scans(), **known}
    return min(cats, key=lambda c: (known.get(c) or "", cats.index(c)))


def _mark_scanned(category: str, at: str) -> Dict[str, Any]:
    state = _read_json(state_path())
    state.setdefault("last_scan", {})[category] = at
    _write_json(state_path(), state)
    return state


def run_paid_sources_if_due(category: str) -> Dict[str, Any]:
    """
    The Apify sources of the category, each when its own ``ttl_hours`` has passed (the module
    keeps its time). Returns ``{source: result}``; a failure is a result, never raised.
    """
    out: Dict[str, Any] = {}
    for name, run in PAID_SOURCES.items():
        try:
            out[name] = run(category)
        except Exception as err:
            logger.warning(f"Paid source {name} failed ({category}): {err}")
            out[name] = {"ran": False, "reason": "error", "error": f"{type(err).__name__}: {err}"}
    return out


def _meta_ads(category: str) -> Dict[str, Any]:
    from tools import meta_ads_library

    return meta_ads_library.discover(category)


def _tiktok_shop(category: str) -> Dict[str, Any]:
    from tools import tiktok_shop_tracker

    return tiktok_shop_tracker.run(category)  # one weekly run serves every category


def _tiktok_hashtag(category: str) -> Dict[str, Any]:
    from tools import hashtag_tracker

    return hashtag_tracker.run("tiktok", category)  # one run serves every category


def _instagram_hashtag(category: str) -> Dict[str, Any]:
    from tools import hashtag_tracker

    return hashtag_tracker.run("instagram", category)


PAID_SOURCES = {
    "meta_ads": _meta_ads, "tiktok_shop": _tiktok_shop,
    "tiktok_hashtag": _tiktok_hashtag, "instagram_hashtag": _instagram_hashtag,
}


def _refresh_stores_if_due(today: str) -> Optional[Dict[str, Any]]:
    """Check the discovered dropship stores once per UTC day; ``None`` when already done."""
    from tools import shopify_store_validator

    state = _read_json(state_path())
    if state.get("last_store_refresh") == today:
        return None
    result = shopify_store_validator.refresh()
    state = _read_json(state_path())
    state["last_store_refresh"] = today
    _write_json(state_path(), state)
    return result


def _prune_if_due(today: str) -> Optional[int]:
    """Delete history older than ``PRUNE_DAYS`` once per UTC day; ``None`` when already done."""
    from tools import radar_history

    state = _read_json(state_path())
    if state.get("last_prune") == today:
        return None
    deleted = radar_history.prune(PRUNE_DAYS)
    state["last_prune"] = today
    _write_json(state_path(), state)
    return deleted


# ──────────────────────────── HEALTH ─────────────────────────────────────────

def _source_failed(name: str, summary: Dict[str, Any]) -> Optional[bool]:
    """``None`` when the source was not tried in this cycle."""
    if name == "amazon":
        if not summary.get("pages_fetched"):
            return None
        return not summary.get("pages_ok") or not summary.get("items")
    if name in PAID_SOURCES:
        if summary.get("ran"):
            return False
        return True if summary.get("reason") == "error" else None
    if not summary.get("stores_total"):
        return None
    return not summary.get("stores_ok")


def _send_alert(text: str) -> bool:
    try:
        from tools.notification_tools import send_telegram_notification

        send_telegram_notification(text)
        return True
    except Exception as err:
        logger.warning(f"Radar alert not sent: {err}")
        return False


def _record_health(cycle: Dict[str, Any]) -> Dict[str, Any]:
    health = _read_json(health_path())
    in_row = dict(health.get("failures_in_row") or {})
    alerted = dict(health.get("alerted") or {})
    for name, summary in (cycle.get("sources") or {}).items():
        failed = _source_failed(name, summary)
        if failed is None:
            continue
        if not failed:
            in_row[name], alerted[name] = 0, False
            continue
        in_row[name] = int(in_row.get(name, 0)) + 1
        if in_row[name] >= ALERT_AFTER and not alerted.get(name):
            hint = {
                "amazon": "Amazon VPS IP-ni captcha ilə bloklaya bilər: RADAR_HTTP_PROXY ilə proxy və ya başqa region yoxlayın.",
                "shopify": "Shopify mağazaları cavab vermir: şəbəkəni və 429 limitlərini yoxlayın.",
            }.get(name, "Apify actor-u işləmir: büdcəni (python -m tools.apify_adapter) və actor-un vəziyyətini yoxlayın.")
            errors = "; ".join(f"{k}: {v}" for k, v in list((summary.get("errors") or {}).items())[:3])
            if summary.get("error"):
                errors = str(summary["error"])[:200]
            alerted[name] = _send_alert(
                f"⚠️ Radar: {name} skanı ardıcıl {in_row[name]} dəfə uğursuz oldu "
                f"(son kateqoriya: {cycle.get('category')}). {hint}" + (f"\nXəta: {errors}" if errors else "")
            )
    health.update({
        "updated_at": radar_common.utc_now_iso(),
        "pid": os.getpid(),
        "last_cycle": cycle,
        "failures_in_row": in_row,
        "alerted": alerted,
    })
    _write_json(health_path(), health)
    return health


# ──────────────────────────── CYCLE ──────────────────────────────────────────

def run_cycle(category: Optional[str] = None, *, top_n: int = 20) -> Dict[str, Any]:
    """
    Scan one category and refresh what depends on the scan. Returns what happened:
    ``{"ran": False, "reason": "busy"}`` when another process holds the radar lock.
    Never raises: a failing step is recorded in ``errors`` and the cycle goes on.
    """
    with cycle_lock() as locked:
        if not locked:
            logger.info("Radar cycle skipped: another process is scanning.")
            return {"ran": False, "reason": "busy"}
        cat = (category or pick_category()).strip().lower()
        started = radar_common.utc_now_iso()
        cycle: Dict[str, Any] = {"ran": True, "category": cat, "started_at": started, "errors": {}}

        try:
            from tools.cross_radar import run_cross_radar_scan

            report = run_cross_radar_scan(category=cat, top_n=top_n)
            cycle["sources"] = report.get("sources") or {}
            cycle["signals"] = len(report.get("signals") or [])
        except Exception as err:
            logger.warning(f"Radar scan failed ({cat}): {err}")
            cycle["errors"]["scan"] = f"{type(err).__name__}: {err}"

        paid = run_paid_sources_if_due(cat)
        cycle["paid"] = paid
        cycle.setdefault("sources", {}).update(paid)

        try:
            from tools.product_clusters import update_clusters

            cycle["clusters"] = update_clusters()
        except Exception as err:
            logger.warning(f"Cluster update failed: {err}")
            cycle["errors"]["clusters"] = f"{type(err).__name__}: {err}"

        today = datetime.now(timezone.utc).date().isoformat()
        try:
            cycle["pruned"] = _prune_if_due(today)
        except Exception as err:
            cycle["errors"]["prune"] = f"{type(err).__name__}: {err}"
        try:
            cycle["stores_refreshed"] = _refresh_stores_if_due(today)
        except Exception as err:
            cycle["errors"]["stores"] = f"{type(err).__name__}: {err}"

        try:
            from tools.winning_score import enrich_category_if_due

            cycle["enriched"] = enrich_category_if_due(cat)
        except Exception as err:
            logger.warning(f"Radar enrichment failed ({cat}): {err}")
            cycle["errors"]["enrich"] = f"{type(err).__name__}: {err}"

        cycle["finished_at"] = radar_common.utc_now_iso()
        if "scan" not in cycle["errors"]:
            _mark_scanned(cat, started)  # a crashed scan is retried first next time
        try:
            _record_health(cycle)
        except Exception as err:
            logger.warning(f"Radar health not recorded: {err}")
        return cycle


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Trend Radar worker")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--once", action="store_true", help="bir dövr işlət və çıx")
    mode.add_argument("--loop", action="store_true", help="dövrləri fasiləsiz işlət")
    parser.add_argument("--category", help="yalnız bu kateqoriya (--once ilə)")
    parser.add_argument("--interval", type=int, default=3600, help="dövrlər arası saniyə (--loop ilə)")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # before argparse: Azerbaijani help on a legacy code page
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:  # the keys (Telegram, Apify, CJ) live in the project's .env, as for the webapp
        from dotenv import load_dotenv

        load_dotenv(radar_common.PROJECT_ROOT / ".env")
    except ImportError:
        pass

    if args.once:
        cycle = run_cycle(args.category)
        print(json.dumps(cycle, ensure_ascii=False, indent=1, default=str))
        return 0 if cycle.get("ran") and not cycle.get("errors") else 1

    interval = max(60, int(args.interval))
    while True:
        started = time.monotonic()
        cycle = run_cycle()
        logger.info(
            "Radar cycle: %s", json.dumps(
                {k: cycle.get(k) for k in ("ran", "reason", "category", "clusters", "enriched", "errors")},
                ensure_ascii=False, default=str,
            )
        )
        time.sleep(max(0.0, interval - (time.monotonic() - started)))


if __name__ == "__main__":
    raise SystemExit(main())
