"""tools/radar_worker.py: queue, lock, health alerts. No network: the scan itself is faked."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tools.cross_radar as cr
import tools.notification_tools as nt
import tools.product_clusters as pc
import tools.radar_common as rc
import tools.radar_history as rh
import tools.radar_worker as rw
import tools.winning_score as ws

NOW = datetime.now(timezone.utc)


def _report(amazon_ok=True, shopify_ok=True):
    return {
        "signals": [{"title": "x"}],
        "sources": {
            "shopify": {"stores_ok": 3 if shopify_ok else 0, "stores_total": 3, "products": 90, "errors": {}},
            "amazon": {"pages_ok": 2 if amazon_ok else 0, "pages_fetched": 2, "items": 60 if amazon_ok else 0,
                       "errors": {} if amazon_ok else {"kitchen__bestsellers": "captcha"}},
        },
    }


@pytest.fixture
def worker(tmp_path, monkeypatch):
    """Three categories, a fake scan and the calls it received."""
    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path)
    monkeypatch.setattr(rc, "load_radar_config", lambda: {"shopify": {"categories": {"kitchen": [], "pet": [], "outdoor": []}}})
    calls = {"scan": [], "alerts": [], "prune": 0, "report": _report(), "meta": [], "meta_result": {"ran": False, "reason": "fresh"}}

    def scan(category=None, top_n=20):
        calls["scan"].append(category)
        if calls["report"] is None:
            raise RuntimeError("network down")
        return calls["report"]

    def prune(days=120):
        calls["prune"] += 1
        return 0

    monkeypatch.setattr(cr, "run_cross_radar_scan", scan)
    monkeypatch.setattr(pc, "update_clusters", lambda: {"new_members": 0, "new_clusters": 0, "clusters_total": 5})
    monkeypatch.setattr(ws, "enrich_category_if_due", lambda cat, now=None: None)
    monkeypatch.setattr(rh, "prune", prune)
    monkeypatch.setattr(nt, "send_telegram_notification", lambda text, chat_id=None: calls["alerts"].append(text) or "ok")
    # never a real (paid) actor run from a test
    monkeypatch.setattr(rw, "PAID_SOURCES", {"meta_ads": lambda cat: calls["meta"].append(cat) or calls["meta_result"]})
    return calls


def test_categories_are_scanned_in_turn_and_the_queue_survives_a_restart(worker):
    assert [rw.run_cycle()["category"] for _ in range(3)] == ["kitchen", "pet", "outdoor"]
    state = json.loads(rw.state_path().read_text(encoding="utf-8"))
    assert list(state["last_scan"]) == ["kitchen", "pet", "outdoor"]
    assert rw.pick_category() == "kitchen"  # the one that waited longest, read back from the file
    assert worker["prune"] == 1  # once per day, not once per cycle


def test_first_run_orders_categories_by_the_radar_history(worker):
    old = (NOW - timedelta(days=2)).isoformat()
    recent = (NOW - timedelta(hours=1)).isoformat()
    rh.add_observations([
        {"source": "amazon", "item_key": "A1", "list_type": "bestsellers", "observed_at": recent,
         "origin": "amazon:kitchen:bestsellers", "category": "kitchen", "rank": 1, "title": "Peeler"},
        {"source": "amazon", "item_key": "A2", "list_type": "bestsellers", "observed_at": old,
         "origin": "amazon:pet-supplies:bestsellers", "category": "pet-supplies", "rank": 1, "title": "Leash"},
    ])
    assert rw.pick_category() == "outdoor"  # never scanned
    rw._mark_scanned("outdoor", NOW.isoformat())
    assert rw.pick_category() == "pet"  # its Amazon slug maps back to the dashboard category


def test_a_second_scanner_is_skipped_while_the_lock_is_held(worker):
    with rw.cycle_lock() as first:
        assert first
        with rw.cycle_lock() as second:
            assert not second
        assert rw.run_cycle() == {"ran": False, "reason": "busy"}
    assert worker["scan"] == []
    with rw.cycle_lock() as again:
        assert again


def test_a_failed_scan_is_retried_first_and_recorded(worker):
    worker["report"] = None
    cycle = rw.run_cycle()
    assert cycle["category"] == "kitchen" and "network down" in cycle["errors"]["scan"]
    assert rw.pick_category() == "kitchen"
    health = json.loads(rw.health_path().read_text(encoding="utf-8"))
    assert health["last_cycle"]["errors"]["scan"].startswith("RuntimeError")


def test_three_failed_amazon_scans_in_a_row_send_one_alert(worker):
    worker["report"] = _report(amazon_ok=False)
    for _ in range(4):
        rw.run_cycle()
    assert len(worker["alerts"]) == 1
    assert "amazon skanı ardıcıl 3 dəfə" in worker["alerts"][0] and "captcha" in worker["alerts"][0]
    health = json.loads(rw.health_path().read_text(encoding="utf-8"))
    assert health["failures_in_row"] == {"shopify": 0, "amazon": 4}  # meta_ads was not due: not counted

    worker["report"] = _report()  # works again: counter and alert reset
    rw.run_cycle()
    worker["report"] = _report(amazon_ok=False)
    for _ in range(3):
        rw.run_cycle()
    assert len(worker["alerts"]) == 2


def test_scan_summary_per_source():
    shopify = {"stats": {"stores_ok": 2, "stores_total": 3, "products_scanned": 40}, "store_errors": {"a.com": "429"}}
    amazon = {"stats": {"pages_ok": 0, "pages_fetched": 2, "items_scanned": 0}, "page_errors": {"k__b": "captcha"}}
    assert cr.source_summary(shopify, amazon) == {
        "shopify": {"stores_ok": 2, "stores_total": 3, "products": 40, "errors": {"a.com": "429"}},
        "amazon": {"pages_ok": 0, "pages_fetched": 2, "items": 0, "errors": {"k__b": "captcha"}},
    }


def test_paid_sources_run_every_cycle_and_alert_after_three_failures(worker):
    worker["meta_result"] = {"ran": False, "reason": "error", "error": "Apify 'meta_ads_discovery' limiti dolub"}
    for _ in range(3):
        cycle = rw.run_cycle()
    assert worker["meta"] == ["kitchen", "pet", "outdoor"]
    assert cycle["paid"]["meta_ads"]["reason"] == "error"
    assert len(worker["alerts"]) == 1 and "meta_ads" in worker["alerts"][0] and "limiti dolub" in worker["alerts"][0]

    worker["meta_result"] = {"ran": True, "products": 4}
    rw.run_cycle()
    health = json.loads(rw.health_path().read_text(encoding="utf-8"))
    assert health["failures_in_row"]["meta_ads"] == 0


def test_a_crashing_paid_source_does_not_stop_the_cycle(worker, monkeypatch):
    def boom(cat):
        raise RuntimeError("actor schema changed")

    monkeypatch.setattr(rw, "PAID_SOURCES", {"meta_ads": boom})
    cycle = rw.run_cycle()
    assert cycle["clusters"]["clusters_total"] == 5 and not cycle["errors"]
    assert cycle["paid"]["meta_ads"] == {"ran": False, "reason": "error", "error": "RuntimeError: actor schema changed"}
