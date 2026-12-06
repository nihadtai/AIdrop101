"""
Compare the Apify prices in config/radar_sources.json with the actors' current prices.

    python scripts/apify_price_check.py

Read-only: ``GET /v2/users/me`` (plan tier) and ``GET /v2/acts/{actor}`` (pricing). For every
paid actor the radar uses it prints the configured price and the current price for your plan
tier, and exits with 1 when one differs, so the cost estimates and run caps stay honest.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import apify_adapter, radar_common  # noqa: E402
from tools.winning_score import load_scoring_config  # noqa: E402

Check = Tuple[str, Optional[float], str]  # config path, configured price, event name


def _checks() -> List[Tuple[str, Optional[str], List[Check]]]:
    scoring = load_scoring_config()
    trend, s1688 = scoring["trend"], scoring["source_1688"]
    radar = radar_common.load_radar_config()
    movers = radar.get("apify", {}).get("movers", {})
    meta = (radar.get("meta") or {}).get("discovery") or {}
    check = (radar.get("meta") or {}).get("check") or {}
    tiktok = (radar.get("tiktok") or {}).get("shop") or {}
    tiktok_tags = (radar.get("tiktok") or {}).get("hashtag") or {}
    ig_tags = (radar.get("instagram") or {}).get("hashtag") or {}
    return [
        ("TikTok hashtag videos", tiktok_tags.get("actor"), [
            ("tiktok.hashtag.per_result_usd", tiktok_tags.get("per_result_usd"), "result"),
        ]),
        ("Instagram hashtag posts", ig_tags.get("actor"), [
            ("instagram.hashtag.per_result_usd", ig_tags.get("per_result_usd"), "result"),
        ]),
        ("Meta Ad Library", meta.get("actor"), [
            ("meta.discovery.start_usd", meta.get("start_usd"), "apify-actor-start"),
            ("meta.discovery.per_result_usd", meta.get("per_result_usd"), "apify-default-dataset-item"),
        ]),
        ("Meta Ad Library (namizəd yoxlaması)", check.get("actor"), [
            ("meta.check.start_usd", check.get("start_usd"), "apify-actor-start"),
            ("meta.check.per_result_usd", check.get("per_result_usd"), "apify-default-dataset-item"),
        ]),
        ("TikTok Shop top products", tiktok.get("actor"), [
            ("tiktok.shop.start_usd", tiktok.get("start_usd"), "apify-actor-start"),
            ("tiktok.shop.per_result_usd", tiktok.get("per_result_usd"), "product"),
        ]),
        ("Google Trends", trend.get("actor"), [
            ("scoring.trend.start_usd", trend.get("start_usd"), "apify-actor-start"),
            ("scoring.trend.per_result_usd", trend.get("per_result_usd"), "apify-default-dataset-item"),
        ]),
        ("Google Trends (backup)", trend.get("backup_actor"), [
            ("scoring.trend.backup_start_usd", trend.get("backup_start_usd"), "apify-actor-start"),
            ("scoring.trend.backup_per_result_usd", trend.get("backup_per_result_usd"), "result-scraped"),
        ]),
        ("1688 image search", s1688.get("actor"), [
            ("scoring.source_1688.start_usd", s1688.get("start_usd"), "run-base-fee"),
            ("scoring.source_1688.per_image_usd", s1688.get("per_image_usd"), "image-search"),
        ]),
        ("Amazon Movers", movers.get("actor"), [
            ("apify.movers.start_usd", movers.get("start_usd"), "apify-actor-start"),
            ("apify.movers.per_result_usd", movers.get("per_result_usd"), "apify-default-dataset-item"),
        ]),
    ]


def _event_price(event: Dict[str, Any], tier: str) -> Optional[float]:
    tiered = event.get("eventTieredPricingUsd") or {}
    if tier in tiered:
        return float(tiered[tier]["tieredEventPriceUsd"])
    if event.get("eventPriceUsd") is not None:
        return float(event["eventPriceUsd"])
    return None


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles use a legacy code page
    token = apify_adapter.get_token()
    if not token:
        print("APIFY_TOKEN təyin edilməyib.")
        return 2
    headers = {"Authorization": f"Bearer {token}"}
    me = httpx.get(f"{apify_adapter.API_BASE}/users/me", headers=headers, timeout=20).json().get("data") or {}
    tier = str((me.get("plan") or {}).get("tier") or (me.get("plan") or {}).get("id") or "FREE").upper()
    print(f"Plan tier: {tier}\n")

    mismatches = 0
    for label, actor, checks in _checks():
        if not actor:
            continue
        data = httpx.get(f"{apify_adapter.API_BASE}/acts/{actor}", headers=headers, timeout=20).json().get("data") or {}
        infos = data.get("pricingInfos") or []
        latest = infos[-1] if infos else {}
        events = (latest.get("pricingPerEvent") or {}).get("actorChargeEvents") or {}
        print(f"{label}: {actor} ({latest.get('pricingModel', 'no pricing')})")
        for path, configured, event_name in checks:
            current = _event_price(events.get(event_name) or {}, tier)
            ok = current is not None and configured is not None and abs(float(configured) - current) < 1e-9
            mismatches += 0 if ok else 1
            print(f"  {'OK ' if ok else 'DIF'} {path}: config {configured} | Apify {current} ({event_name})")
        other = sorted(set(events) - {c[2] for c in checks})
        if other:
            print(f"      other events: {', '.join(other)}")
    print("\nHamısı uyğundur." if not mismatches else f"\n{mismatches} qiymət fərqlidir: config-i yeniləyin.")
    return 1 if mismatches else 0


if __name__ == "__main__":
    raise SystemExit(main())
