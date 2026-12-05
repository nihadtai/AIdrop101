"""Phase 0 radar fixes: Amazon slug map, Movers & Shakers list, amazon_latest merge, Shopify fields. No network."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tools.amazon_tracker as at
import tools.radar_common as rc
import tools.shopify_tracker as st
import tools.trend_tools as tt


# ── slug map ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "category, expected",
    [
        ("home", ["home-garden"]),
        ("fitness", ["sporting-goods/3407731"]),
        ("outdoor", ["sporting-goods/706814011"]),
        ("kids", ["toys-and-games"]),
        ("pet", ["pet-supplies"]),
        ("Electronics", ["electronics"]),
        ("home-garden", ["home-garden"]),  # raw slug passes through
        ("all", None),
        ("", None),
        (None, None),
    ],
)
def test_amazon_slugs_for(category, expected):
    assert at.amazon_slugs_for(category) == expected


def test_reverse_slug_map():
    assert at.amazon_category_for_slug("home-garden") == "home"
    assert at.amazon_category_for_slug("electronics") == "electronics"
    assert at.amazon_category_for_slug("unknown-slug") == "unknown-slug"
    assert at.amazon_category_for_slug("sporting-goods/3407731") == "fitness"
    assert at.amazon_category_for_slug("sporting-goods/706814011") == "outdoor"
    assert at.amazon_category_for_slug("sporting-goods") == "fitness"  # observations from before the split


def test_trend_tools_uses_same_slug_map():
    assert tt._AMAZON_SNAPSHOT_KEYS["home"] == "home-garden"
    assert tt._AMAZON_SNAPSHOT_KEYS["kids"] == "toys-and-games"


# ── run_scan with a fake fetcher ─────────────────────────────────────────────

def _item(asin: str, rank: int, title: str) -> dict:
    return {
        "asin": asin, "rank": rank, "title": title, "price": 19.99, "rating": 4.6,
        "reviews": 80, "pct_change": None, "image": "", "url": f"https://www.amazon.com/dp/{asin}",
    }


@pytest.fixture
def radar_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path)
    monkeypatch.setattr(at, "load_radar_config", lambda: {})
    monkeypatch.setattr(at.amazon_movers, "is_available", lambda: False)
    return tmp_path


def _fake_fetch(calls: list):
    def fetch(category, list_type, http, marketplace="https://www.amazon.com"):
        calls.append((category, list_type))
        n = len(calls)
        return {
            "category": category, "list_type": list_type, "ok": True, "status": 200, "error": None,
            "items": [_item(f"B0TEST{n:04d}", 3, f"Silicone Garlic Peeler Tube {category} {list_type}")],
        }
    return fetch


def test_run_scan_maps_dashboard_category(radar_dir, monkeypatch):
    calls: list = []
    monkeypatch.setattr(at, "fetch_category_list", _fake_fetch(calls))
    at.run_scan(categories=["home"], top_n=10)
    assert calls == [("home-garden", "bestsellers"), ("home-garden", "new-releases")]


def test_run_scan_adds_movers_when_enabled(radar_dir, monkeypatch):
    calls: list = []
    monkeypatch.setattr(at, "load_radar_config", lambda: {"amazon": {"try_movers_and_shakers": True}})
    monkeypatch.setattr(at, "fetch_category_list", _fake_fetch(calls))
    at.run_scan(categories=["kids"], top_n=10)
    assert calls[-1] == ("toys-and-games", "movers-and-shakers")
    assert len(calls) == 3


def test_movers_empty_notice_is_reported(monkeypatch):
    html = '<div data-client-recs-list="[]"><h4>Sorry, there are no movers and shakers available in this category.</h4></div>'

    class _Resp:
        status_code = 200
        text = html

    class _Http:
        def get(self, url, **kw):
            return _Resp()

    res = at.fetch_category_list("kitchen", "movers-and-shakers", _Http())
    assert res["ok"] is False
    assert res["error"].startswith("list_not_served")


def test_run_scan_keeps_other_categories_and_drops_stale(radar_dir, monkeypatch):
    now = datetime.now(timezone.utc)
    reports = radar_dir / "reports"
    reports.mkdir(parents=True)
    old_report = {
        "source": "amazon",
        "signals": [
            {"title": "Kitchen fresh", "score": 90, "detected_at": now.isoformat(),
             "metrics": {"asin": "B0KITCHEN1", "category": "kitchen"}},
            {"title": "Kitchen stale", "score": 95,
             "detected_at": (now - timedelta(days=at.MERGED_SIGNAL_MAX_AGE_DAYS + 1)).isoformat(),
             "metrics": {"asin": "B0KITCHEN2", "category": "kitchen"}},
            {"title": "Home old", "score": 99, "detected_at": now.isoformat(),
             "metrics": {"asin": "B0HOMEOLD1", "category": "home-garden"}},
        ],
    }
    (reports / "amazon_latest.json").write_text(json.dumps(old_report), encoding="utf-8")

    monkeypatch.setattr(at, "fetch_category_list", _fake_fetch([]))
    rep = at.run_scan(categories=["home"], top_n=10)

    titles = [s["title"] for s in rep["signals"]]
    assert "Kitchen fresh" in titles          # other category carried over
    assert "Kitchen stale" not in titles      # older than the carry-over window
    assert "Home old" not in titles           # rescanned category is replaced
    assert any(s["metrics"].get("category") == "home-garden" for s in rep["signals"])
    assert rep["stats"]["signals_carried_over"] == 1

    latest = json.loads((reports / "amazon_latest.json").read_text(encoding="utf-8"))
    assert [s["title"] for s in latest["signals"]] == titles


def test_failed_page_does_not_drop_previous_category_signals(radar_dir, monkeypatch):
    now = datetime.now(timezone.utc).isoformat()
    reports = radar_dir / "reports"
    reports.mkdir(parents=True)
    (reports / "amazon_latest.json").write_text(json.dumps({"signals": [
        {"title": "Home kept", "score": 80, "detected_at": now,
         "metrics": {"asin": "B0HOMEKEPT", "category": "home-garden"}},
    ]}), encoding="utf-8")

    def failing(category, list_type, http, marketplace="https://www.amazon.com"):
        return {"category": category, "list_type": list_type, "ok": False, "status": 503,
                "items": [], "error": "HTTP 503"}

    monkeypatch.setattr(at, "fetch_category_list", failing)
    rep = at.run_scan(categories=["home"], top_n=10)
    assert [s["title"] for s in rep["signals"]] == ["Home kept"]


# ── shopify normalisation ────────────────────────────────────────────────────

def test_shopify_normalise_keeps_updated_at_and_variant_counts():
    raw = {
        "id": 1, "title": "Neck Fan", "handle": "neck-fan", "updated_at": "2026-12-01T10:00:00Z",
        "variants": [
            {"price": "29.00", "available": True},
            {"price": "31.00", "available": False},
            {"price": "33.00", "available": True},
        ],
    }
    p = st._normalise_product(raw, "store.com")
    assert p["updated_at"] == "2026-12-01T10:00:00Z"
    assert p["variants_total"] == 3
    assert p["variants_available"] == 2
    assert p["price"] == 29.0 and p["available"] is True


# ── price parsing ────────────────────────────────────────────────────────────

def _card(price_html: str):
    from bs4 import BeautifulSoup

    html = (
        '<div id="gridItemRoot"><div data-asin="B0SPLIT001"></div>'
        '<img alt="Smart Mug Warmer" src="https://img/x.jpg">' + price_html + "</div>"
    )
    return BeautifulSoup(html, "html.parser").div


def _split_price_html(whole: str, fraction: str, symbol: str = "$") -> str:
    return (
        '<span>1 offer from <span class="a-price"><span class="a-offscreen">$14995</span>'
        f'<span aria-hidden="true"><span class="a-price-symbol">{symbol}</span>'
        f'<span class="a-price-whole">{whole}<span class="a-price-decimal"></span></span>'
        f'<span class="a-price-fraction">{fraction}</span></span></span></span>'
    )


@pytest.mark.parametrize(
    "price_html, expected",
    [
        (_split_price_html("149", "95"), 149.95),
        (_split_price_html("1,299", "00"), 1299.0),
        ('<span class="p13n-sc-price">$3.80</span>', 3.8),
        (_split_price_html("149", "95", symbol="AZN"), None),  # not dollars
        ("<span>no offers</span>", None),
    ],
)
def test_grid_card_price(price_html, expected):
    assert at._parse_grid_card(_card(price_html), "https://www.amazon.com", {})["price"] == expected
