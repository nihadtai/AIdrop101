"""
New Shopify stores from the Tranco list
=======================================

    python -m tools.catalog.shopify_discovery [--tranco-limit 20000]

Tranco (https://tranco-list.eu) ranks the top one million sites. Every Shopify storefront is served
from Shopify's own network (``shopify_networks``: ``23.227.38.0/24`` and ``2620:127:f00f::/48``;
a store's domain points there with an A record, or its ``www`` with a CNAME to
``shops.myshopify.com``), so a DNS lookup of a domain and of its ``www.`` tells a Shopify store
without a single request to the site.

A run looks up the next ``domains_per_run`` domains of the list (where it stopped is kept in
``source_state``) and adds the Shopify ones as ``new`` stores (``discovered_via = 'tranco'``, the
host that answered and the list rank in ``info``); the crawler's first visit decides what they
sell. When the walk reaches the end it waits for the next list: the list is downloaded again once
it is older than ``list_max_age_days``, and the walk starts over from the top (known stores are
skipped without a lookup). Domains of ``skip_suffixes``, ``skip_domains`` (Shopify's own sites) and
``shopify_store_validator.NOT_A_STORE`` are skipped too.
"""

from __future__ import annotations

import argparse
import io
import ipaddress
import json
import logging
import os
import socket
import sys
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

from tools import radar_common, shopify_store_validator
from tools.catalog import db, feed, settings

logger = logging.getLogger(__name__)

SOURCE = "discovery"
STATE_KEY = "tranco"

Resolver = Callable[[str], List[str]]


def list_path() -> Path:
    return db.CATALOG_DIR / "tranco" / "top-1m.csv.zip"


# ──────────────────────────── THE LIST ───────────────────────────────────────

def _age_days(path: Path, now: datetime) -> float:
    try:
        modified = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
    except OSError:
        return float("inf")
    return max(0.0, (now - modified).total_seconds() / 86400)


def download_list(url: str, *, max_age_days: float, now: Optional[datetime] = None, http_get=None) -> Tuple[Path, bool]:
    """The cached list, downloaded again when older than ``max_age_days``: ``(path, downloaded)``."""
    now = now or datetime.now(timezone.utc)
    path = list_path()
    if _age_days(path, now) < float(max_age_days):
        return path, False
    if http_get is None:
        import requests

        http_get = requests.get
    path.parent.mkdir(parents=True, exist_ok=True)
    r = http_get(url, timeout=180)
    r.raise_for_status()
    data = r.content
    if not zipfile.is_zipfile(io.BytesIO(data)):
        raise ValueError(f"{url} did not send a zip file ({len(data)} bytes)")
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    return path, True


def read_list(path: Path, start: int = 0, limit: Optional[int] = None) -> Iterator[Tuple[int, str]]:
    """``(rank, domain)`` of the list's lines from line ``start`` (0-based), at most ``limit``."""
    def lines(f) -> Iterator[str]:
        yield from io.TextIOWrapper(f, encoding="utf-8", errors="replace")

    def walk(f) -> Iterator[Tuple[int, str]]:
        for i, line in enumerate(lines(f)):
            if i < start:
                continue
            if limit is not None and i >= start + limit:
                return
            rank, _, domain = line.strip().partition(",")
            if domain:
                yield (int(rank) if rank.isdigit() else i + 1), domain.strip().lower()

    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            name = next((n for n in z.namelist() if n.lower().endswith(".csv")), None)
            if name is None:
                return
            with z.open(name) as f:
                yield from walk(f)
    else:
        with open(path, "rb") as f:
            yield from walk(f)


# ──────────────────────────── DNS ────────────────────────────────────────────

def resolve(host: str) -> List[str]:
    """The addresses of ``host`` (none when it does not resolve)."""
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except (OSError, UnicodeError):
        return []
    return sorted({str(info[4][0]) for info in infos})


def networks(cfg: Dict[str, Any]) -> List[Any]:
    return [ipaddress.ip_network(n, strict=False) for n in cfg.get("shopify_networks") or []]


def shopify_host(domain: str, nets: Sequence[Any], resolver: Resolver = resolve) -> Optional[str]:
    """``domain`` or ``www.<domain>``, the first whose address is in Shopify's network; else ``None``."""
    for host in (domain, f"www.{domain}"):
        for addr in resolver(host):
            try:
                ip = ipaddress.ip_address(addr.split("%")[0])
            except ValueError:
                continue
            if any(ip.version == n.version and ip in n for n in nets):
                return host
    return None


def wanted(domain: str, skip_suffixes: Sequence[str], skip_domains: Sequence[str] = ()) -> bool:
    return (
        bool(domain) and shopify_store_validator.is_candidate_domain(domain)
        and not domain.endswith(tuple(skip_suffixes))
        and not any(domain == d or domain.endswith("." + d) for d in skip_domains)
    )


# ──────────────────────────── RUN ────────────────────────────────────────────

def is_due(now: Optional[datetime] = None) -> bool:
    cfg = settings.section(SOURCE)
    if not cfg.get("enabled", True):
        return False
    state = db.get_state(SOURCE, STATE_KEY, {}) or {}
    last = radar_common.parse_iso(state.get("last_run_at"))
    now = now or datetime.now(timezone.utc)
    return last is None or now - last >= timedelta(hours=float(cfg.get("run_every_hours", 24)))


def run(
    *,
    limit: Optional[int] = None,
    now: Optional[datetime] = None,
    resolver: Resolver = resolve,
    http_get=None,
) -> Dict[str, Any]:
    """Look up the next ``limit`` (``domains_per_run``) domains of the list and add the Shopify stores."""
    cfg = settings.section(SOURCE)
    now = now or datetime.now(timezone.utc)
    now_iso = now.replace(microsecond=0).isoformat()
    state = dict(db.get_state(SOURCE, STATE_KEY, {}) or {})
    path, downloaded = download_list(
        cfg["tranco_url"], max_age_days=float(cfg["list_max_age_days"]), now=now, http_get=http_get)
    if downloaded or state.get("list_at") is None:
        state.update(list_at=now_iso, position=0, done=False)
    if state.get("done"):
        state["last_run_at"] = now_iso
        db.set_state(SOURCE, STATE_KEY, state)
        return {"ran": False, "reason": "list_done", "list_at": state["list_at"]}

    run_id = db.start_run(SOURCE, note=f"tranco from {state['position']}")
    n = max(1, int(limit or cfg["domains_per_run"]))
    known = db.store_domains()
    skip, skip_domains = cfg.get("skip_suffixes") or [], cfg.get("skip_domains") or []
    lines, candidates = 0, []
    for rank, raw in read_list(path, int(state["position"]), n):
        lines += 1
        domain = feed.store_domain(raw)
        if domain not in known and wanted(domain, skip, skip_domains):
            known.add(domain)
            candidates.append((rank, domain))

    nets = networks(cfg)
    lookups, lock = [0], threading.Lock()

    def counted(host: str) -> List[str]:
        with lock:
            lookups[0] += 1
        return resolver(host)

    with ThreadPoolExecutor(max_workers=max(1, int(cfg.get("dns_workers", 32)))) as pool:
        hosts = list(pool.map(lambda c: shopify_host(c[1], nets, counted), candidates))
    found = [(rank, domain, host) for (rank, domain), host in zip(candidates, hosts) if host]
    added = db.add_stores(
        ({"domain": d, "status": "new", "discovered_via": "tranco"} for _, d, _ in found), now=now_iso)
    for rank, domain, host in found:
        db.update_store(domain, info={"tranco_rank": rank, "host": host})

    state.update(
        position=int(state["position"]) + lines, done=lines < n, last_run_at=now_iso,
        found_total=int(state.get("found_total") or 0) + added,
    )
    db.set_state(SOURCE, STATE_KEY, state)
    db.finish_run(run_id, items=lines, new=added, requests=lookups[0],  # requests: DNS lookups
                  note=f"tranco {state['position'] - lines}-{state['position']}: {len(found)} shopify")
    return {
        "ran": True, "domains": lines, "looked_up": len(candidates), "dns_lookups": lookups[0],
        "shopify": len(found), "new": added, "position": state["position"], "done": state["done"],
        "list_downloaded": downloaded,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Tranco siyahısından yeni Shopify mağazaları tapır (DNS ilə)")
    parser.add_argument("--tranco-limit", type=int, help="bu dəfə yoxlanacaq domen sayı (default: domains_per_run)")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    print(json.dumps(run(limit=args.tranco_limit), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
