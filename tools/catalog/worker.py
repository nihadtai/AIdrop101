"""
Catalogue worker
================

    python -m tools.catalog.worker --once [--source shopify] [--stores 50] [--domains 20000]
    python -m tools.catalog.worker --loop

One process (systemd ``ecommerce-catalog.service``) runs the catalogue's collectors in turn:

* ``discovery``   - new Shopify stores from the Tranco list, every ``discovery.run_every_hours``;
* ``shopify``     - the crawler: the stores whose time has come, each turn, unless the radar is
  scanning (Shopify's request limit is per client address: the radar's scans go first);
* ``tiktok``      - TikTok Shop through api.sh (``tools.catalog.tiktok_api``), every
  ``tiktok.run_every_hours`` within the month's call budget;
* ``keepa``       - Amazon through Keepa (``tools.catalog.keepa_amazon``), every turn on the tokens
  that refilled since the last; nothing while ``KEEPA_API_KEY`` is empty;
* ``maintenance`` - once a day: products not seen for ``deactivate_after_days`` leave the catalogue
  views, after ``delete_after_days`` they and the old history are deleted.

The radar's own scans feed the catalogue from the radar's process (``tools.catalog.feed``).

A lock file (``data/catalog/catalog.lock``) keeps a second worker out. Each turn is kept in
``data/catalog/worker_health.json``; after ``alert_after_failures`` failed turns of one source in a
row a Telegram message is sent (``TELEGRAM_BOT_TOKEN``), once until the source works again. A turn
that crawled a full batch is followed by the next after ``busy_pause_s``, otherwise the worker
waits ``interval_s``.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from tools import radar_common
from tools.catalog import db, settings

logger = logging.getLogger(__name__)

SOURCES = ("discovery", "shopify", "tiktok", "keepa", "maintenance")

HINTS = {
    "discovery": "Tranco siyahısı yüklənmir və ya DNS cavab vermir: serverin şəbəkəsini yoxlayın.",
    "shopify": "Shopify mağazaları cavab vermir (şəbəkə və ya 429): config/catalog_sources.json-da "
               "per_host_delay_s və global_delay_s-i artırın.",
    "tiktok": "api.sh cavab vermir və ya kreditlər bitib: app.api.sh-də balansı və .env-dəki APISH_API_KEY-i "
              "yoxlayın.",
    "keepa": "Keepa sorğuları rədd olunur: Keepa abunəsini və .env-dəki KEEPA_API_KEY-i yoxlayın.",
    "maintenance": "Kataloq bazası ilə problem var: diskdə boş yeri və data/catalog/catalog.db-ni yoxlayın.",
}


def lock_path() -> Path:
    return db.CATALOG_DIR / "catalog.lock"


def health_path() -> Path:
    return db.CATALOG_DIR / "worker_health.json"


# ──────────────────────────── SOURCES ────────────────────────────────────────

def maintenance(now: Optional[datetime] = None) -> Dict[str, Any]:
    cfg = settings.section("maintenance")
    out: Dict[str, Any] = {"ran": True}
    out["deactivated"] = db.deactivate_stale(float(cfg["deactivate_after_days"]), now=now)
    out["deleted"] = db.prune(float(cfg["delete_after_days"]), now=now)
    out["stores_counted"] = db.fill_store_counts()
    db.optimize()
    return out


def _maintenance_due(now: datetime) -> bool:
    return db.get_state("maintenance", "last_day") != now.date().isoformat()


def radar_busy() -> bool:
    """The radar is scanning (it holds its lock). Shopify's limit is per client address, shared
    with the radar's own store scans, so the crawler waits for the next turn."""
    from tools.radar_worker import cycle_lock

    with cycle_lock() as free:
        return not free


def run_source(name: str, *, stores: Optional[int] = None, domains: Optional[int] = None,
               calls: Optional[int] = None, now: Optional[datetime] = None, force: bool = False) -> Dict[str, Any]:
    """One collector, when its time has come (``force``: now). Never raises: a failure is returned.
    ``calls``: the paid requests of a forced TikTok or Keepa run."""
    now = now or datetime.now(timezone.utc)
    try:
        if name == "tiktok":
            from tools.catalog import tiktok_api

            if not force and not tiktok_api.is_due(now):
                return {"ran": False, "reason": "not_due"}
            return tiktok_api.run(calls if force else None, now=now)
        if name == "keepa":
            from tools.catalog import keepa_amazon

            return keepa_amazon.run(calls if force else None, now=now)
        if name == "discovery":
            from tools.catalog import shopify_discovery

            if not force and not shopify_discovery.is_due(now):
                return {"ran": False, "reason": "not_due"}
            return shopify_discovery.run(limit=domains, now=now)
        if name == "shopify":
            from tools.catalog import shopify_crawler

            if not force and radar_busy():
                return {"ran": False, "reason": "radar_busy"}
            return shopify_crawler.run(stores, now=now)
        if name == "maintenance":
            if not force and not _maintenance_due(now):
                return {"ran": False, "reason": "not_due"}
            out = maintenance(now)
            db.set_state("maintenance", "last_day", now.date().isoformat())
            return out
        return {"ran": False, "reason": "unknown_source"}
    except Exception as err:
        logger.exception(f"Catalogue {name} failed")
        return {"ran": False, "reason": "error", "error": f"{type(err).__name__}: {err}"[:500]}


def failed(name: str, summary: Dict[str, Any]) -> Optional[bool]:
    """``True`` for a failed run, ``False`` for a good one, ``None`` when it did not run."""
    if summary.get("reason") == "error":
        return True
    if not summary.get("ran"):
        return None
    if name == "shopify":  # every store failed or answered 429: the network, or Shopify blocks us
        return bool(summary.get("stores")) and not (summary.get("ok") or summary.get("skip"))
    if name == "tiktok":   # the credits ran out before the month's budget, or every call failed
        return summary.get("stopped") == "out_of_credits" or (
            bool(summary.get("errors")) and not (summary.get("keywords") or summary.get("shops")))
    return False


# ──────────────────────────── HEALTH ─────────────────────────────────────────

def _send_alert(text: str) -> bool:
    try:
        from tools.notification_tools import send_telegram_notification

        send_telegram_notification(text)
        return True
    except Exception as err:
        logger.warning(f"Catalogue alert not sent: {err}")
        return False


def record_health(turn: Dict[str, Any]) -> Dict[str, Any]:
    path = health_path()
    try:
        health = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        health = {}
    after = int(settings.section("worker").get("alert_after_failures", 3))
    in_row = dict(health.get("failures_in_row") or {})
    alerted = dict(health.get("alerted") or {})
    for name, summary in (turn.get("sources") or {}).items():
        bad = failed(name, summary)
        if bad is None:
            continue
        if not bad:
            in_row[name], alerted[name] = 0, False
            continue
        in_row[name] = int(in_row.get(name, 0)) + 1
        if in_row[name] >= after and not alerted.get(name):
            error = summary.get("error") or "; ".join(
                f"{d}: {e}" for d, e in list((summary.get("errors") or {}).items())[:3])
            alerted[name] = _send_alert(
                f"⚠️ Məhsul kataloqu: {name} ardıcıl {in_row[name]} dəfə uğursuz oldu. {HINTS.get(name, '')}"
                + (f"\nXəta: {str(error)[:300]}" if error else "")
            )
    health.update(updated_at=radar_common.utc_now_iso(), pid=os.getpid(), last_turn=turn,
                  failures_in_row=in_row, alerted=alerted)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(health, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, path)
    return health


# ──────────────────────────── TURN ───────────────────────────────────────────

def run_turn(
    source: Optional[str] = None,
    *,
    stores: Optional[int] = None,
    domains: Optional[int] = None,
    calls: Optional[int] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Every collector whose time has come, or only ``source`` (then at once). Returns what happened:
    ``{"ran": False, "reason": "busy"}`` when another worker holds the lock."""
    from tools.radar_worker import file_lock

    with file_lock(lock_path()) as locked:
        if not locked:
            logger.info("Catalogue turn skipped: another worker is running.")
            return {"ran": False, "reason": "busy"}
        now = now or datetime.now(timezone.utc)
        turn: Dict[str, Any] = {"ran": True, "started_at": now.replace(microsecond=0).isoformat(), "sources": {}}
        for name in ([source] if source else SOURCES):
            turn["sources"][name] = run_source(name, stores=stores, domains=domains, calls=calls, now=now,
                                               force=bool(source))
        turn["finished_at"] = radar_common.utc_now_iso()
        try:
            record_health(turn)
        except Exception as err:
            logger.warning(f"Catalogue health not recorded: {err}")
        return turn


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Məhsul kataloqunun worker-i")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--once", action="store_true", help="bir növbə işlət və çıx")
    mode.add_argument("--loop", action="store_true", help="növbələri fasiləsiz işlət")
    parser.add_argument("--source", choices=SOURCES, help="yalnız bu mənbə, gözləmədən (--once ilə)")
    parser.add_argument("--stores", type=int, help="crawler-in bu növbədə oxuyacağı mağaza sayı")
    parser.add_argument("--domains", type=int, help="discovery-nin bu növbədə yoxlayacağı domen sayı")
    parser.add_argument("--calls", type=int, help="tiktok və ya keepa: bu növbədəki pullu sorğu sayı")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:  # the Telegram keys live in the project's .env, as for the radar worker
        from dotenv import load_dotenv

        load_dotenv(radar_common.PROJECT_ROOT / ".env")
    except ImportError:
        pass

    if args.once:
        turn = run_turn(args.source, stores=args.stores, domains=args.domains, calls=args.calls)
        print(json.dumps(turn, ensure_ascii=False, indent=1, default=str))
        bad = [n for n, s in (turn.get("sources") or {}).items() if failed(n, s)]
        return 0 if turn.get("ran") and not bad else 1

    while True:
        started = time.monotonic()
        turn = run_turn(stores=args.stores, domains=args.domains)
        crawl = (turn.get("sources") or {}).get("shopify") or {}
        logger.info("Catalogue turn: %s", json.dumps(
            {n: {k: s.get(k) for k in ("ran", "reason", "stores", "ok", "new", "shopify", "calls", "requests",
                                       "tokens_left", "stopped", "error") if k in s}
             for n, s in (turn.get("sources") or {}).items()}, ensure_ascii=False, default=str))
        cfg = settings.section("worker")
        full = int(crawl.get("stores") or 0) >= int(args.stores or settings.section("shopify")["max_stores_per_run"])
        pause = float(cfg["busy_pause_s"] if full else cfg["interval_s"])
        time.sleep(max(1.0, pause - (time.monotonic() - started)))


if __name__ == "__main__":
    raise SystemExit(main())
