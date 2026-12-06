"""Radar history: append-only observations, Shopify recording filter, catalogue index, backfill. No network."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import backfill_radar_history as bf
import tools.amazon_tracker as at
import tools.radar_common as rc
import tools.radar_history as rh


def _iso(days_ago: float = 0) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).replace(microsecond=0).isoformat()


@pytest.fixture
def radar_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path)
    monkeypatch.setattr(rc, "load_radar_config", lambda: {})
    return tmp_path


def _rows(table: str) -> list:
    with rh.connect() as conn:
        return [dict(r) for r in conn.execute(f"SELECT * FROM {table}")]


def test_observations_are_append_only_and_deduplicated(radar_dir):
    row = {"source": "amazon", "item_key": "B0AAAAAAA1", "observed_at": _iso(1), "rank": 9, "title": "x"}
    assert rh.add_observations([row, row]) == 1
    assert rh.add_observations([{**row, "observed_at": _iso(0), "rank": 3}]) == 1
    assert sorted(r["rank"] for r in _rows("observations")) == [3, 9]
    assert rh.add_observations([{"source": "amazon", "item_key": None, "observed_at": _iso()}]) == 0


def _product(pid: str, title: str, published_days: float = 400, price: float = 30.0) -> dict:
    return {
        "id": pid, "title": title, "product_type": "", "price": price, "compare_at_price": None,
        "available": True, "published_at": _iso(published_days), "image": "",
        "url": f"https://shop.com/products/{pid}",
    }


def test_shopify_records_only_interesting_products_but_indexes_all(radar_dir):
    products = [
        _product("ranked", "Garlic Press"),
        _product("quiet", "Plain Cutting Board"),
        _product("fresh", "Neck Cooling Fan", published_days=3),
        _product("changed", "Herb Stripper Comb"),
        _product("signal", "Oil Dispenser Bottle"),
        _product("gift", "Gift Card"),
    ]
    previous = {p["id"]: {"price": p["price"], "available": True, "best_rank": None} for p in products}
    previous["ranked"]["best_rank"] = 2
    previous["changed"]["price"] = 45.0
    rh.record_shopify_scan(
        "shop.com", "kitchen", products, previous, True, {"ranked": 2}, {"signal"}, ["gift card"], _iso()
    )
    assert sorted(r["item_key"].rsplit("/", 1)[1] for r in _rows("observations")) == [
        "changed", "fresh", "ranked", "signal",
    ]
    assert len(_rows("catalog_index")) == 5  # gift card excluded, quiet product still indexed


def test_catalog_upsert_keeps_first_seen(radar_dir):
    base = {"store": "s.com", "product_id": "1", "title": "Garlic Press", "price": 9.0}
    rh.upsert_catalog([{**base, "seen_at": _iso(10)}])
    rh.upsert_catalog([{**base, "price": 12.0, "seen_at": _iso(0)}])
    (row,) = _rows("catalog_index")
    assert row["price"] == 12.0 and row["first_seen"] < row["last_seen"]


def test_prune(radar_dir):
    rh.add_observations([
        {"source": "amazon", "item_key": "old", "observed_at": _iso(200)},
        {"source": "amazon", "item_key": "new", "observed_at": _iso(1)},
    ])
    with rh.connect() as conn:  # the Meta ad checks and the Gemini names of posts age out too
        for table in ("ads_cache", "social_cache"):
            conn.executemany(f"INSERT INTO {table} (cache_key, fetched_at, payload) VALUES (?, ?, '{{}}')",
                             [("old", _iso(200)), ("new", _iso(1))])
    assert rh.prune(days=120) == 3
    assert [r["item_key"] for r in _rows("observations")] == ["new"]
    assert [r["cache_key"] for r in _rows("ads_cache")] == ["new"] == [r["cache_key"] for r in _rows("social_cache")]


def test_amazon_scan_writes_history(radar_dir, monkeypatch):
    monkeypatch.setattr(at, "load_radar_config", lambda: {})
    monkeypatch.setattr(at.amazon_movers, "is_available", lambda: False)

    def fetch(category, list_type, http, marketplace="https://www.amazon.com"):
        return {"ok": True, "error": None, "items": [{
            "asin": "B0AAAAAAA1", "rank": 4, "title": "Garlic Peeler Tube", "price": 9.0,
            "rating": 4.5, "reviews": 10, "pct_change": None, "image": "", "url": "u",
        }]}

    monkeypatch.setattr(at, "fetch_category_list", fetch)
    at.run_scan(categories=["kitchen"])
    assert sorted(r["list_type"] for r in _rows("observations")) == ["bestsellers", "new-releases"]


def test_backfill_is_idempotent_and_collapses_carried_signals(radar_dir):
    reports = radar_dir / "reports"
    reports.mkdir()
    signal = {
        "origin": "amazon:kitchen:new-releases", "title": "Silicone Garlic Peeler", "price": 9.9,
        "url": "https://www.amazon.com/dp/B0AAAAAAA1", "detected_at": _iso(5),
        "metrics": {"asin": "B0AAAAAAA1", "rank": 7, "reviews": 20, "category": "kitchen"},
    }
    for name in ("amazon_20261101_000000.json", "amazon_20261102_000000.json"):
        (reports / name).write_text(json.dumps({"finished_at": _iso(), "signals": [signal]}), encoding="utf-8")
    (reports / "amazon_latest.json").write_text(json.dumps({"signals": [signal]}), encoding="utf-8")
    shop = radar_dir / "shopify"
    shop.mkdir()
    (shop / "shop.com.json").write_text(json.dumps({
        "fetched_at": _iso(1), "products": {"1": {"title": "Silicone Garlic Peeler", "price": 14.0}},
    }), encoding="utf-8")

    first = bf.backfill()
    assert first["amazon_report_rows"] == 1 and first["catalog_products"] == 1
    assert first["clusters"]["clusters_total"] == 1
    second = bf.backfill()
    assert second["amazon_report_rows"] == 0 and second["clusters"]["new_members"] == 0
