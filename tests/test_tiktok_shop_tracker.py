"""tools/tiktok_shop_tracker.py and the TikTok Shop parts of the score, on real (trimmed) actor rows.
No network, no paid calls."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tools.apify_adapter as aa
import tools.radar_common as rc
import tools.radar_history as rh
import tools.scoring_data as sd
import tools.tiktok_shop_tracker as tts
import tools.winning_score as ws

FIXTURE = Path(__file__).parent / "fixtures" / "apify" / "lergassy_tiktok-shop-top-products-scraper.json"
NOW = datetime(2026, 12, 6, 15, tzinfo=timezone.utc)
AT = NOW.isoformat()
CFG = ws.DEFAULTS


def _rows():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.fixture
def tiktok(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path)
    monkeypatch.setattr(rc, "load_radar_config", lambda: {"tiktok": {"shop": {"categories": {
        "kitchen": ["Kitchenware"], "pet": ["Pet Supplies"], "outdoor": ["Camping & Hiking"],
    }}}})
    monkeypatch.setattr(aa, "get_token", lambda: "tok")
    state = {"runs": [], "rows": _rows()}

    def fake_run(actor, run_input, **kw):
        state["runs"].append((actor, run_input, kw))
        if isinstance(state["rows"], Exception):
            raise state["rows"]
        return state["rows"]

    monkeypatch.setattr(aa, "run_actor", fake_run)
    return state


# ── rows ─────────────────────────────────────────────────────────────────────

def test_a_row_becomes_a_weekly_sales_observation():
    rows = _rows()
    obs = tts.normalise_row(rows[0], "pet", AT)
    assert obs["source"] == "tiktok_shop" and obs["item_key"] == "1732899237776757142" and obs["list_type"] == "top_7d"
    assert obs["sold"] == 15441 and obs["pct_change"] == 660 and obs["rank"] == 1
    assert obs["price"] == 23.28  # the average price paid in the week, not the dearest variant's
    assert obs["posted_at"] == "2026-11-28T00:00:00+00:00" and obs["origin"] == "Swift Birch" and obs["available"] == 1
    assert "crop-jpeg:800:800.jpeg?" in obs["image"] and "webp" not in obs["image"]
    # TikTok's own link format: the actor's shop.tiktok.com/us/pdp/<id> opens the TikTok home page
    assert obs["url"].startswith("https://www.tiktok.com/shop/pdp/") and obs["url"].endswith("/1732899237776757142")
    assert tts.normalise_row(rows[-1], "pet", AT) is None  # the run summary notice


def test_product_url_has_a_slug_of_the_title():
    assert tts.product_url("1729", "Dog Toy Flying Saucer Ball, 2-Pack!") == (
        "https://www.tiktok.com/shop/pdp/dog-toy-flying-saucer-ball-2-pack/1729")
    assert tts.product_url("1729") == "https://www.tiktok.com/shop/pdp/product/1729"


@pytest.mark.parametrize("title, shop, expected", [
    ("Yipetor Slow Feeder Dog Bowl - Built-in Rolling Ball", "Yipetor", "Slow Feeder Dog Bowl - Built-in Rolling Ball"),
    ("Potaroma 3-Pack Variety Rope Cat Toys", "Potaroma Pets", "3-Pack Variety Rope Cat Toys"),
    ("Earth Rated | Max Absorbency Puppy Pee Pads", "Earth Rated", "Max Absorbency Puppy Pee Pads"),
    ("Dog Toy Flying Saucer Ball", "Swift Birch", "Dog Toy Flying Saucer Ball"),
    ("Bark Mystery Box", "BARK", "Mystery Box"),
    ("Muddy Mat", "Muddy Mat", "Muddy Mat"),  # nothing would be left
    ("Hicc Pet Wipes 20pcs", "HICC Pet US", "Wipes 20pcs"),
])
def test_a_leading_shop_name_is_dropped(title, shop, expected):
    assert tts.strip_shop_name(title, shop) == expected


# ── run ──────────────────────────────────────────────────────────────────────

def test_one_run_reads_every_category_and_records_them(tiktok):
    result = tts.run("kitchen", now=NOW)
    assert result["ran"] and result["products"] == {"pet": 5, "kitchen": 1}
    assert result["unmatched"] == ["Camping & Hiking"]
    assert len(tiktok["runs"]) == 1
    actor, run_input, kw = tiktok["runs"][0]
    assert actor == "lergassy~tiktok-shop-top-products-scraper" and kw["purpose"] == "tiktok_shop"
    assert run_input["categories"] == ["Kitchenware", "Pet Supplies", "Camping & Hiking"]
    assert run_input["period"] == "last7Day" and run_input["sortBy"] == "unitsSold" and run_input["productPageFields"]
    assert kw["max_charge_usd"] == pytest.approx(0.05 + 75 * 0.0027)

    with rh.connect() as conn:
        rows = {r["item_key"]: dict(r) for r in conn.execute("SELECT * FROM observations WHERE source = 'tiktok_shop'")}
    assert rows["1732899237776757142"]["category"] == "pet"
    kitchen = [r for r in rows.values() if r["category"] == "kitchen"]
    assert len(kitchen) == 1 and kitchen[0]["title"].startswith("Creative Bottle Cap Opener")
    assert kitchen[0]["origin"] is None and kitchen[0]["image"] is None  # page fields were off for this row
    state = rc.SnapshotStore("tiktok_shop").load("all")
    assert state["top"]["pet"][0]["sold"] == 15441 and state["unmatched"] == ["Camping & Hiking"]


def test_the_run_waits_a_week_and_a_failure_waits_for_the_retry(tiktok):
    tts.run(now=NOW)
    assert tts.run("pet", now=NOW + timedelta(days=6)) == {"ran": False, "reason": "fresh", "category": "pet"}
    assert tts.run(now=NOW + timedelta(days=7, hours=1))["ran"] and len(tiktok["runs"]) == 2

    tiktok["rows"] = aa.ApifyError("Apify 'tiktok_shop' limiti dolub")
    failed = tts.run(now=NOW + timedelta(days=15))
    assert failed["reason"] == "error" and "limiti dolub" in failed["error"]
    assert tts.run(now=NOW + timedelta(days=15, hours=2))["reason"] == "retry_later" and len(tiktok["runs"]) == 3


# ── score ────────────────────────────────────────────────────────────────────

def _tiktok_obs(days_ago=0, sold=15441, pct=660, rank=1, price=23.28, launched="2026-11-28", key="1732899237776757142"):
    return {
        "source": "tiktok_shop", "item_key": key, "list_type": "top_7d",
        "observed_at": (NOW - timedelta(days=days_ago)).isoformat(), "origin": "Swift Birch", "category": "pet",
        "rank": rank, "price": price, "sold": sold, "pct_change": pct, "title": "Dog Toy Flying Saucer Ball",
        "posted_at": f"{launched}T00:00:00+00:00", "url": f"https://shop.tiktok.com/us/pdp/{key}",
        "image": "https://p16.ttcdn-us.com/x~tplv-crop-jpeg:800:800.jpeg",
    }


def test_a_weekly_best_seller_scores_high_from_one_reading():
    v = ws.velocity_pillar([_tiktok_obs()], {}, False, CFG["velocity"], NOW)
    assert v.available and not v.partial and not v.stale
    assert v.score >= 85  # 10k+ sold, +660 %, #1, launched 8 days before
    assert "7 gündə 15,441 satış" in v.evidence[0]["value"] and "gəlir +660%" in v.evidence[0]["value"]
    # a row saved with the actor's link still links the product page
    assert v.evidence[0]["url"] == "https://www.tiktok.com/shop/pdp/dog-toy-flying-saucer-ball/1732899237776757142"

    slow = ws.velocity_pillar([_tiktok_obs(sold=300, pct=-40, rank=24, launched="2024-01-01")], {}, False, CFG["velocity"], NOW)
    assert slow.score < 15


def test_a_weekly_reading_is_fresh_for_eight_days_and_two_weeks_count_as_persistence():
    assert not ws.velocity_pillar([_tiktok_obs(days_ago=7)], {}, False, CFG["velocity"], NOW).stale
    assert ws.velocity_pillar([_tiktok_obs(days_ago=9)], {}, False, CFG["velocity"], NOW).stale
    two = ws.velocity_pillar([_tiktok_obs(days_ago=7, sold=5000), _tiktok_obs(sold=9000)], {}, False, CFG["velocity"], NOW)
    assert two.details["parts"]["persistence"] == 10 and "2 həftə siyahıda" in two.evidence[0]["value"]


def test_tiktok_and_amazon_together_get_the_cross_platform_bonus():
    amazon = {"source": "amazon", "item_key": "B0X", "list_type": "bestsellers", "observed_at": NOW.isoformat(),
              "origin": "amazon:pet:bestsellers", "rank": 8, "price": 19.99, "title": "Flying Saucer Dog Ball"}
    alone = ws.velocity_pillar([_tiktok_obs(sold=2000, pct=50)], {}, False, CFG["velocity"], NOW)
    both = ws.velocity_pillar([_tiktok_obs(sold=2000, pct=50), amazon], {}, False, CFG["velocity"], NOW)
    assert both.details["cross_platform"] and both.score == pytest.approx(alone.score + 10, abs=0.2)
    assert [e["source"] for e in both.evidence] == ["amazon", "tiktok_shop"]


def test_tiktok_price_is_the_anchor_without_an_amazon_price(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path)
    retail = ws._retail_price([_tiktok_obs(price=20.0)], "flying saucer dog ball", sd.CatalogPrices(), CFG["margin"])
    assert retail["source"] == "tiktok_estimate" and retail["price"] == 30.0 and retail["tiktok_price"] == 20.0
    assert ws._search_image([_tiktok_obs()]).endswith(".jpeg")

    dear = ws._retail_price([_tiktok_obs(price=79.0)], "x", sd.CatalogPrices(), CFG["margin"])
    assert "TikTok Shop qiyməti dropship aralığından yuxarıdır" in ws.margin_pillar(dear, None, CFG["margin"]).reject_reason
    m = ws.margin_pillar(retail, {"cost": 3.0, "extras_usd": 4.0, "matches": 4, "price_cny": 21}, CFG["margin"])
    assert m.partial and m.details["retail_source"] == "tiktok_estimate"
