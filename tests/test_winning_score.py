"""Stage 2: the five pillars and their data providers. No network, no paid calls."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tools.brand_blocklist as bb
import tools.economics_config as ec
import tools.product_clusters as pc
import tools.radar_common as rc
import tools.radar_history as rh
import tools.scoring_data as sd
import tools.shopify_tracker as st
import tools.source_1688 as s1688
import tools.winning_score as ws

NOW = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
CFG = ws.DEFAULTS


@pytest.fixture(autouse=True)
def economics_defaults(tmp_path, monkeypatch):
    """Cost assumptions from the code defaults, not from the editable config/economics.json."""
    monkeypatch.setattr(ec, "ECONOMICS_PATH", tmp_path / "no_economics.json")


@pytest.fixture
def radar_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path)
    monkeypatch.setattr(rc, "load_radar_config", lambda: {})
    monkeypatch.setattr(sd, "count_users_shown", lambda titles: {t: 0 for t in titles})
    monkeypatch.setattr(sd.time, "sleep", lambda s: None)
    return tmp_path


def _amazon(days_ago, rank, reviews=100, price=39.99, asin="B0CHOPPER1", **extra):
    return {
        "source": "amazon", "item_key": asin, "list_type": "bestsellers",
        "observed_at": (NOW - timedelta(days=days_ago)).isoformat(), "origin": "amazon:kitchen:bestsellers",
        "category": "kitchen", "rank": rank, "reviews": reviews, "price": price,
        "title": "Manual Vegetable Chopper", "url": f"https://www.amazon.com/dp/{asin}", **extra,
    }


# ── velocity ─────────────────────────────────────────────────────────────────

def test_rising_rank_gives_high_velocity():
    rows = [_amazon(7, 25, reviews=100), _amazon(0, 8, reviews=160)]
    v = ws.velocity_pillar(rows, {}, False, CFG["velocity"], NOW)
    assert v.available and not v.partial and not v.stale
    assert v.score > 65
    assert "rank 25→8" in v.evidence[0]["value"]


def test_single_observation_is_partial_and_low():
    v = ws.velocity_pillar([_amazon(0, 8)], {}, False, CFG["velocity"], NOW)
    assert v.available and v.partial
    assert 0 < v.score <= 20


def test_new_on_a_fully_scanned_list_counts_as_rank_45():
    scans = {"amazon:kitchen:bestsellers": [(NOW - timedelta(days=7), 30), (NOW, 30)]}
    v = ws.velocity_pillar([_amazon(0, 5, reviews=None)], scans, False, CFG["velocity"], NOW)
    assert "rank 45→5" in v.evidence[0]["value"]
    # a scan with only a few rows (backfilled report) proves nothing about absence
    scans = {"amazon:kitchen:bestsellers": [(NOW - timedelta(days=7), 3), (NOW, 30)]}
    v = ws.velocity_pillar([_amazon(0, 5, reviews=None)], scans, False, CFG["velocity"], NOW)
    assert "45→" not in v.evidence[0]["value"]


def test_movers_place_stands_in_for_a_missing_percentage():
    def mover(rank):
        row = _amazon(0, rank, reviews=None, list_type="movers-and-shakers", pct_change=None)
        return ws._amazon_velocity([row], [], NOW, CFG["velocity"])["parts"]["mover"]

    assert mover(1) == pytest.approx(16.0)
    assert mover(50) == pytest.approx(4.0)
    assert mover(1) > mover(10) > mover(50)


def test_old_observations_are_stale_then_unavailable():
    v = ws.velocity_pillar([_amazon(10, 20), _amazon(5, 10)], {}, False, CFG["velocity"], NOW)
    assert v.available and v.stale
    assert ws.velocity_pillar([_amazon(30, 5)], {}, False, CFG["velocity"], NOW).available is False


def test_cross_platform_bonus():
    shopify = {
        "source": "shopify", "item_key": "https://s.com/p", "observed_at": NOW.isoformat(), "origin": "s.com",
        "best_rank": None, "available": 1, "title": "Manual Vegetable Chopper", "url": "https://s.com/p",
    }
    alone = ws.velocity_pillar([_amazon(7, 25), _amazon(0, 8)], {}, False, CFG["velocity"], NOW)
    both = ws.velocity_pillar([_amazon(7, 25), _amazon(0, 8), shopify], {}, False, CFG["velocity"], NOW)
    assert both.score == pytest.approx(min(100, alone.score + 10))


# ── trend ────────────────────────────────────────────────────────────────────

def _trend(series):
    return ws.trend_pillar({"series": series, "url": "u", "fetched_at": "t"}, "chopper", CFG["trend"])


def test_rising_series_scores_high():
    assert _trend([30] * 60 + [75] * 28).score > 90


def test_past_peak_is_penalised():
    t = _trend([20] * 20 + [100] * 20 + [20] * 48)
    assert "pik keçib" in t.details["flags"]
    assert t.score < 10


def test_sparse_series_is_capped():
    t = _trend([0] * 55 + [0, 100] * 16)
    assert "aşağı axtarış həcmi" in t.details["flags"]
    assert t.score <= 30


def test_no_trend_data_is_unavailable():
    assert ws.trend_pillar(None, "chopper", CFG["trend"]).available is False
    assert _trend([0] * 90).available is False


def test_trends_are_fetched_once_and_cached(radar_dir, monkeypatch):
    calls = []

    def fake_run(actor, run_input, **kw):
        calls.append(run_input["searchTerms"])
        timeline = [{"time": str(1000 + i), "value": [i]} for i in range(60)]
        timeline.append({"time": "5000", "value": [999], "isPartial": True})
        return [{"searchTerm": run_input["searchTerms"][0], "interestOverTime_timelineData": timeline}]

    monkeypatch.setattr(sd.apify_adapter, "run_actor", fake_run)
    assert sd.get_trends(["vegetable chopper"], CFG["trend"], fetch=False) == {}
    first = sd.get_trends(["vegetable chopper", "unknown thing"], CFG["trend"], fetch=True)
    assert first["vegetable chopper"]["series"] == list(range(60))
    sd.get_trends(["vegetable chopper", "unknown thing"], CFG["trend"], fetch=True)
    assert len(calls) == 1


def test_unrecognised_trend_output_is_not_cached(radar_dir, monkeypatch):
    calls = []
    monkeypatch.setattr(sd.apify_adapter, "run_actor", lambda *a, **k: calls.append(1) or [{"foo": 1}])
    sd.get_trends(["vegetable chopper"], CFG["trend"], fetch=True)
    sd.get_trends(["vegetable chopper"], CFG["trend"], fetch=True)
    assert len(calls) == 2  # asked again: nothing was cached, and no other actor is tried


# ── margin ───────────────────────────────────────────────────────────────────

def _supplier(cost=7.0, extras=2.0):
    return {"source": "1688", "pid": "O1", "url": "https://1688/o1", "cost": cost, "extras_usd": extras,
            "price_cny": cost * 7, "matches": 3}


def _margin(cost, source="shopify"):
    return ws.margin_pillar({"price": 39.99, "source": source, "url": "r"}, _supplier(cost), CFG["margin"])


def test_good_margin():
    m = _margin(7.0)  # landed $9
    assert m.details["margin_multiple"] == 4.44
    assert m.score > 80 and not m.reject_reason and not m.partial
    assert m.details["supplier_hint"] == {"offer_id": "O1", "url": "https://1688/o1", "cost": 7.0}
    assert m.details["cost_source"] == "1688" and m.details["margin_verified"] is False


def test_low_margin_is_rejected():
    m = _margin(13.0)  # landed $15
    assert m.details["margin_multiple"] == 2.67
    assert "marja aşağıdır" in m.reject_reason


def test_expensive_amazon_item_is_rejected_even_without_a_supplier():
    m = ws.margin_pillar({"price": 149.98, "source": "amazon_estimate", "amazon_price": 99.99}, None, CFG["margin"])
    assert "dropship aralığından" in m.reject_reason


def test_unknown_cost_is_unavailable_not_rejected():
    m = ws.margin_pillar({"price": 39.99, "source": "shopify"}, None, CFG["margin"])
    assert not m.available and not m.reject_reason and m.details["margin_verified"] is False


def test_estimated_retail_is_marked_partial():
    assert _margin(7.0, source="amazon_estimate").partial


def test_catalog_price_needs_two_stores_within_band(radar_dir):
    rows = [
        ("a.com", "1", "Premium Vegetable Chopper", 30.0),
        ("b.com", "2", "Vegetable Chopper, Large", 40.0),
        ("c.com", "3", "Vegetable Chopper Deluxe Station", 35.0),  # different head noun
        ("d.com", "4", "Vegetable Chopper", 400.0),               # outside the band
    ]
    rh.upsert_catalog(
        {"store": s, "product_id": i, "title": t, "price": p, "seen_at": NOW.isoformat()} for s, i, t, p in rows
    )
    prices = sd.CatalogPrices()
    found = prices.retail_price("vegetable chopper", 20.0, [0.6, 2.5], 2)
    assert found == {"price": 35.0, "stores": ["a.com", "b.com"]}
    assert prices.retail_price("vegetable chopper", 20.0, [0.6, 2.5], 3) is None


# ── saturation ───────────────────────────────────────────────────────────────

def _saturation(**kw):
    base = dict(store_count=0, amazon_reviews=100, age_days=5, trend_score=None,
                internal_users=0, known_saturated=False, cfg=CFG["saturation"])
    return ws.saturation_pillar(**{**base, **kw})


def test_unsaturated_product():
    s = _saturation()
    assert s.score == 0 and not s.reject_reason


def test_twelve_stores_are_rejected():
    assert "12 mağaza" in _saturation(store_count=12).reject_reason


def test_several_strong_signals_reject_by_score():
    s = _saturation(store_count=7, amazon_reviews=40000, internal_users=None)  # 84
    assert s.score >= 80 and s.reject_reason


def test_old_product_with_weak_trend_gets_extra_points():
    assert _saturation(age_days=200, trend_score=10).score == 20


def test_known_saturated_list_blocks():
    assert _saturation(known_saturated=True).reject_reason


# ── shopify cross-store bonus ────────────────────────────────────────────────

@pytest.mark.parametrize("stores, bonus", [(2, 20), (4, 20), (6, 0)])
def test_cross_store_bonus_only_for_early_spread(stores, bonus):
    signals = [
        rc.RadarSignal(source="shopify", title="Magnetic Spice Rack", url=f"u{i}", image="", price=20.0,
                       score=50, reasons=[], metrics={}, origin=f"s{i}.com")
        for i in range(stores)
    ]
    st._apply_cross_store(signals)
    assert signals[0].score == 50 + bonus


# ── end to end on a temporary history ────────────────────────────────────────

def _stub_1688(monkeypatch, calls=None, geos=None):
    monkeypatch.setattr(s1688, "_fx_cny_per_usd", lambda: 7.0)

    def fake_run(actor, run_input, **kw):
        if "trends" in actor:
            if geos is not None:
                geos.append(run_input["geo"])
            if calls is not None:
                calls["trends"].append(sorted(run_input["searchTerms"]))
            series = [{"time": str(i), "value": [10 + i]} for i in range(60)]
            return [{"searchTerm": t, "interestOverTime_timelineData": series} for t in run_input["searchTerms"]]
        if calls is not None:
            calls["1688"].append(run_input["imageUrls"])
        return [_block([14, 21, 28])]

    monkeypatch.setattr(sd.apify_adapter, "run_actor", fake_run)


def test_evaluate_clusters(radar_dir, monkeypatch):
    now = datetime.now(timezone.utc)
    rows = [_amazon(0, 25, reviews=100, price=26.0, image="https://img/c.jpg"),
            _amazon(0, 8, reviews=160, price=26.0, image="https://img/c.jpg")]
    rows[0]["observed_at"] = (now - timedelta(days=7)).isoformat()
    rows[1]["observed_at"] = now.isoformat()
    rh.add_observations(rows)
    pc.update_clusters()
    with rh.connect() as conn:
        cid = conn.execute("SELECT cluster_id FROM clusters").fetchone()[0]
    _stub_1688(monkeypatch)

    offline = ws.evaluate_clusters([cid])[cid]
    assert offline["pillars"]["velocity"].available and not offline["pillars"]["margin"].available
    assert not offline["pillars"]["trend"].available and offline["pillars"]["ads"].available is False
    assert offline["unfetched"] == ["1688", "trend"] or offline["unfetched"] == ["1688"]

    online = ws.evaluate_clusters([cid], fetch_1688=True)[cid]["pillars"]
    margin = online["margin"]
    assert margin.details["retail_source"] == "amazon_estimate"
    assert margin.details["retail_price_usd"] == 39.0
    assert margin.details["cost_source"] == "1688" and margin.details["landed_cost_usd"] == 11.43

    cached = ws.evaluate_clusters([cid])[cid]["pillars"]["margin"]
    assert cached.score == margin.score


def test_margin_comes_first_and_trends_only_where_there_is_one(radar_dir, monkeypatch):
    lint_url = "https://s.com/products/lint"
    shopify = [{
        "source": "shopify", "item_key": lint_url, "observed_at": (NOW - timedelta(days=d)).isoformat(),
        "origin": "s.com", "best_rank": 3, "available": 1, "title": "Electric Lint Remover", "url": lint_url,
        "price": 45.0, "image": "https://cdn.shopify.com/lint.jpg",
    } for d in (7, 0)]
    peeler = {"asin": "B0PEELER01", "title": "Silicone Garlic Peeler", "price": None}
    rh.add_observations([_amazon(7, 25, price=26.0, image="https://img/chopper.jpg"),
                         _amazon(0, 8, price=26.0, image="https://img/chopper.jpg"),
                         _amazon(7, 30, **peeler), _amazon(0, 9, **peeler), *shopify])
    pc.update_clusters()
    with rh.connect() as conn:
        ids = {r["title"]: r["cluster_id"] for r in conn.execute("SELECT cluster_id, title FROM clusters")}
    chopper, garlic, lint = (ids[t] for t in ("Manual Vegetable Chopper", "Silicone Garlic Peeler", "Electric Lint Remover"))
    calls = {"trends": [], "1688": []}
    _stub_1688(monkeypatch, calls)

    offline = ws.evaluate_clusters([chopper, garlic, lint], now=NOW)
    assert offline[chopper]["unfetched"][0] == "1688" and offline[lint]["unfetched"][0] == "1688"
    assert "1688" not in offline[garlic]["unfetched"]  # no retail price: nothing to look up

    out = ws.evaluate_clusters([chopper, garlic, lint], fetch_trends=True, fetch_1688=True, now=NOW)
    queries = {cid: out[cid]["query"] for cid in out}
    assert sorted(calls["1688"]) == [["https://cdn.shopify.com/lint.jpg"], ["https://img/chopper.jpg"]]
    assert calls["trends"] == [sorted([queries[chopper], queries[lint]])]  # none for the peeler without a margin
    assert out[lint]["pillars"]["margin"].details["cost_source"] == "1688"
    assert out[chopper]["pillars"]["margin"].details["cost_source"] == "1688"
    assert out[garlic]["pillars"]["margin"].details["missing"] == "retail"
    assert all(out[cid]["unfetched"] == [] for cid in out)


def test_retail_floor_is_three_times_the_landed_cost_of_a_one_yuan_product():
    floor = ws.retail_floor_usd(CFG["margin"])
    assert 24.0 < floor < 26.0  # ~$8.4 landed (freight, 3PL fee, YunExpress) x 3, 2 % margin of safety
    assert ws.retail_floor_usd({**CFG["margin"], "min_margin_multiple": 2.0}) < floor


def test_no_1688_search_below_the_retail_floor(radar_dir, monkeypatch):
    rh.add_observations([_amazon(7, 25, price=12.0, image="https://img/cheap.jpg"),
                         _amazon(0, 8, price=12.0, image="https://img/cheap.jpg")])  # $18 retail estimate
    pc.update_clusters()
    with rh.connect() as conn:
        cid = conn.execute("SELECT cluster_id FROM clusters").fetchone()[0]
    calls = {"trends": [], "1688": []}
    _stub_1688(monkeypatch, calls)

    out = ws.score_clusters([cid], enrich=True, now=NOW)[cid]
    assert calls == {"trends": [], "1688": []} and out["unfetched"] == []  # nothing bought, nothing pending
    floor = ws.retail_floor_usd(CFG["margin"])
    assert out["reject_reasons"] == [f"satış qiyməti marja üçün aşağıdır ($18.00 < ${floor:.2f})"]
    assert out["pillars"]["margin"].details["retail_floor_usd"] == floor


def test_a_known_supplier_is_judged_by_its_margin_not_the_floor():
    m = ws.margin_pillar({"price": 20.0, "source": "shopify"}, _supplier(cost=1.0, extras=7.0), CFG["margin"], min_retail=25.0)
    assert m.available and m.reject_reason.startswith("marja aşağıdır")


def test_market_country_picks_trend_geo_and_1688_corridor(radar_dir, monkeypatch):
    rh.add_observations([_amazon(7, 25, price=26.0, image="https://img/c.jpg"),
                         _amazon(0, 8, price=26.0, image="https://img/c.jpg")])
    pc.update_clusters()
    with rh.connect() as conn:
        chopper = conn.execute("SELECT cluster_id FROM clusters").fetchone()[0]
    geos, corridors = [], []
    _stub_1688(monkeypatch, geos=geos)
    estimate = s1688.estimate_supplier
    monkeypatch.setattr(s1688, "estimate_supplier", lambda q, r, c, country="US", matches=None: corridors.append(country) or estimate(q, r, c, country, matches))

    out = ws.evaluate_clusters([chopper], fetch_trends=True, fetch_1688=True, now=NOW, country="UK")
    assert geos == ["GB"] and corridors == ["GB"]  # UI code UK = ISO GB
    assert out[chopper]["market"] == "GB" and out[chopper]["pillars"]["trend"].available

    # caches are per market: the US has no GB trend
    query = out[chopper]["query"]
    assert sd.missing_trends([query], {**CFG["trend"], "geo": "GB"}) == []
    assert sd.missing_trends([query], {**CFG["trend"], "geo": "US"}) == [query]
    us = ws.evaluate_clusters([chopper], now=NOW)[chopper]
    assert us["market"] == "US" and not us["pillars"]["trend"].available


def test_catalog_price_without_an_amazon_price_needs_three_agreeing_stores(radar_dir):
    rows = [
        ("a.com", "1", "Premium Vegetable Chopper", 30.0),
        ("b.com", "2", "Vegetable Chopper, Large", 40.0),
        ("c.com", "3", "Manual Vegetable Chopper", 35.0),
    ]
    rh.upsert_catalog(
        {"store": s, "product_id": i, "title": t, "price": p, "seen_at": NOW.isoformat()} for s, i, t, p in rows
    )
    prices = sd.CatalogPrices()
    retail = ws._retail_price([_amazon(0, 8, price=None)], "vegetable chopper", prices, CFG["margin"])
    assert retail == {"price": 35.0, "source": "shopify_catalog", "url": "https://a.com",
                      "stores": ["a.com", "b.com", "c.com"], "amazon_price": None}
    assert prices.retail_price("vegetable chopper", None, [0.6, 2.5], 3) is None  # no anchor and no spread rule
    rh.upsert_catalog([{"store": "d.com", "product_id": "4", "title": "Vegetable Chopper", "price": 120.0,
                        "seen_at": NOW.isoformat()}])
    assert sd.CatalogPrices().retail_price("vegetable chopper", None, [0.6, 2.5], 3, max_spread=2.5) is None


# ── rare keywords and failures ───────────────────────────────────────────────

def test_a_rare_keyword_is_cached_as_no_data_and_not_asked_again(radar_dir, monkeypatch):
    actors = []

    def fake_run(actor, run_input, **kw):
        actors.append(actor)
        # what the actor answers for a keyword Google Trends has no data for (seen 2026-12-07)
        return [{"searchTerm": t, "inputUrlOrTerm": t, "interestOverTime_timelineData": [], "interestBy": []}
                for t in run_input["searchTerms"]]

    monkeypatch.setattr(sd.apify_adapter, "run_actor", fake_run)
    assert sd.get_trends(["wine drinking attachment"], CFG["trend"], fetch=True) == {}
    assert sd.get_trends(["wine drinking attachment"], CFG["trend"], fetch=True) == {}
    assert actors == ["apify~google-trends-scraper"]  # one paid run, no second actor
    assert sd.missing_trends(["wine drinking attachment"], CFG["trend"]) == []


def test_a_failed_trends_run_is_not_cached(radar_dir, monkeypatch):
    actors = []

    def fail(actor, run_input, **kw):
        actors.append(actor)
        raise sd.apify_adapter.ApifyError("HTTP 500")

    monkeypatch.setattr(sd.apify_adapter, "run_actor", fail)
    assert sd.get_trends(["vegetable chopper"], CFG["trend"], fetch=True) == {}
    assert actors == ["apify~google-trends-scraper"]
    assert sd.missing_trends(["vegetable chopper"], CFG["trend"]) == ["vegetable chopper"]  # asked again next run


# ── 1688 image search ────────────────────────────────────────────────────────

def _block(prices, **extra):
    return {"type": "imageResult", "status": "OK", "results": [
        {"offerId": str(i), "priceYuan": p, "moq": 2, "title": "切菜器", **extra} for i, p in enumerate(prices)
    ]}


def test_1688_search_is_cached_and_estimates_landed_cost(radar_dir, monkeypatch):
    calls = []
    monkeypatch.setattr(s1688.apify_adapter, "run_actor", lambda *a, **k: calls.append(a[1]) or [_block([14, 21, 28])])
    monkeypatch.setattr(s1688, "_fx_cny_per_usd", lambda: 7.0)
    cfg = CFG["source_1688"]
    assert s1688.search_by_image("https://img/x.jpg", cfg, fetch=False) is None
    quote = s1688.search_by_image("https://img/x.jpg", cfg, fetch=True)
    s1688.search_by_image("https://img/x.jpg", cfg, fetch=True)
    assert len(calls) == 1 and calls[0]["imageUrls"] == ["https://img/x.jpg"]

    supplier = s1688.estimate_supplier(quote, 39.0, cfg)
    # ¥21 / 7 = $3.00; + ¥6 China freight $0.86 + agent 5% + $0.80 = $0.95 + YunExpress US 3.40 + 0.35kg * 9.20 = $6.62
    assert supplier["cost"] == 3.0 and supplier["extras_usd"] == 8.43
    assert supplier["country"] == "US" and supplier["shipping_usd"] == 6.62
    m = ws.margin_pillar({"price": 39.0, "source": "amazon_estimate"}, supplier, CFG["margin"])
    assert m.available and m.partial and m.details["margin_verified"] is False
    assert m.details["landed_cost_usd"] == 11.43
    assert m.details["margin_multiple"] == 3.41 and m.details["supplier_hint"]["offer_id"]

    uk = s1688.estimate_supplier(quote, 39.0, cfg, country="UK")  # UI code UK = ISO GB line
    assert uk["country"] == "GB" and uk["shipping_usd"] == 6.04  # 3.10 + 0.35 * 8.40


@pytest.mark.parametrize("prices, extra", [
    ([10, 12], {}),                  # too few matches
    ([2, 10, 90], {}),               # prices disagree: probably different products
    ([10, 11, 12], {"moq": 500}),    # factory quantities only
])
def test_1688_estimate_is_withheld(monkeypatch, prices, extra):
    monkeypatch.setattr(s1688, "_fx_cny_per_usd", lambda: 7.0)
    quote = {"candidates": [s1688._candidate({**m, **extra}) for m in _block(prices)["results"]]}
    assert s1688.estimate_supplier(quote, 39.0, CFG["source_1688"]) is None


def _m(prices):
    return [{"offer_id": str(i), "price_cny": p} for i, p in enumerate(prices)]


@pytest.mark.parametrize("prices, group", [
    ([14, 21, 28], [14, 21, 28]),                                  # all agree
    ([2.01, 1.5, 1.35, 7.99, 1.25, 1.8], [2.01, 1.5, 1.35, 1.25, 1.8]),  # one bundle at 6x: dropped, not the search
    # the utensil holder of 2026-12-06: parts at ¥0.15-0.22 among holders at ¥2.4-6.5
    ([5.25, 2.5, 2.42, 0.22, 0.22, 2.5, 0.15, 6.5], [5.25, 2.5, 2.42, 2.5, 6.5]),
    ([1, 1, 9, 9], []),                                            # two pairs: neither has min_matches
])
def test_price_consensus_keeps_the_largest_agreeing_group(prices, group):
    assert [m["price_cny"] for m in s1688.price_consensus(_m(prices), 5.0, 3)] == group


def test_price_consensus_prefers_the_visually_closer_group():
    # two groups of three: the one with the earlier (closer) matches wins
    assert [m["offer_id"] for m in s1688.price_consensus(_m([1, 30, 1.2, 31, 1.1, 32]), 2.0, 3)] == ["0", "2", "4"]


def test_1688_estimate_uses_the_agreeing_matches_and_says_so(monkeypatch):
    monkeypatch.setattr(s1688, "_fx_cny_per_usd", lambda: 7.0)
    quote = {"candidates": [s1688._candidate(m) for m in _block([14, 21, 0.3, 28, 0.2])["results"]]}
    supplier = s1688.estimate_supplier(quote, 39.0, CFG["source_1688"])
    assert supplier["price_cny"] == 21 and supplier["matches"] == 3 and supplier["results"] == 5
    m = ws.margin_pillar({"price": 39.0, "source": "amazon_estimate"}, supplier, CFG["margin"])
    assert "5 nəticədən qiyməti uyğun 3 şəklin medianı ¥21" in m.evidence[1]["value"]


def test_1688_estimate_from_the_listings_that_are_the_product(monkeypatch):
    # the TikTok scrolling remote of 2026-12-07: laser pointers and a diffuser agreed on a price
    monkeypatch.setattr(s1688, "_fx_cny_per_usd", lambda: 7.0)
    quote = {"candidates": [s1688._candidate(m) for m in _block([248, 12.9, 12, 65, 24.6, 35, 78, 25])["results"]]}
    assert s1688.estimate_supplier(quote, 39.0, CFG["source_1688"])["price_cny"] == 24.6  # unchecked: look-alikes count
    assert s1688.estimate_supplier(quote, 39.0, CFG["source_1688"], matches=[]) is None  # none is the product
    assert s1688.estimate_supplier(quote, 39.0, CFG["source_1688"], matches=[4]) is None  # one is not enough

    supplier = s1688.estimate_supplier(quote, 39.0, CFG["source_1688"], matches=[7, 2, 99])
    assert supplier["verified"] and supplier["matches"] == 2 and supplier["results"] == 8
    assert supplier["price_cny"] == 18.5 and supplier["pid"] == "2"  # the link: the closest look of the two
    m = ws.margin_pillar({"price": 39.0, "source": "amazon_estimate"}, supplier, CFG["margin"])
    assert "8 nəticədən eyni məhsul olan 2 elanın medianı ¥18.5" in m.evidence[1]["value"]


def test_1688_listings_are_checked_once_per_search(radar_dir):
    asked = []

    def llm(prompt, system, schema):
        asked.append(prompt)
        return '{"products": [{"id": "0", "matches": [1, 2, 9]}]}'  # 9: no such listing; id 1 not answered

    cands = [s1688._candidate(m) for m in _block([10, 11, 12])["results"]]
    items = [{"image": "https://img/a.jpg", "fetched_at": "t1", "title": "Garlic Press", "candidates": cands},
             {"image": "https://img/b.jpg", "fetched_at": "t1", "title": "Egg Slicer", "candidates": cands},
             {"image": "https://img/c.jpg", "fetched_at": "t1", "title": "Empty", "candidates": []}]
    got = s1688.verify_matches(items, CFG["source_1688"], llm=llm)
    assert got == {("https://img/a.jpg", "t1", "Garlic Press"): [1, 2], ("https://img/c.jpg", "t1", "Empty"): []}
    assert "Garlic Press" in asked[0] and "1: ¥11 切菜器" in asked[0]

    again = s1688.verify_matches(items[:1], CFG["source_1688"], llm=llm)
    assert again == {("https://img/a.jpg", "t1", "Garlic Press"): [1, 2]} and len(asked) == 1  # cached
    s1688.verify_matches([{**items[0], "fetched_at": "t2"}], CFG["source_1688"], llm=llm)
    assert len(asked) == 2  # a new search has other listings: asked again

    def broken(prompt, system, schema):
        raise RuntimeError("503")

    assert s1688.verify_matches([items[1]], CFG["source_1688"], llm=broken) == {}  # unchecked, raises nothing


def test_agent1_checks_cached_listings_with_its_lookups(radar_dir, monkeypatch):
    rows = [_amazon(7, 25, price=26.0, image="https://img/c.jpg"), _amazon(0, 8, price=26.0, image="https://img/c.jpg")]
    rh.add_observations(rows)
    pc.update_clusters()
    with rh.connect() as conn:
        cid = conn.execute("SELECT cluster_id FROM clusters").fetchone()[0]
    calls = {"trends": [], "1688": []}
    _stub_1688(monkeypatch, calls)
    s1688.search_by_image("https://img/c.jpg", CFG["source_1688"], fetch=True)  # cached before the check existed
    monkeypatch.setattr(s1688, "can_verify", lambda cfg: True)
    asked = []
    monkeypatch.setattr(s1688, "_default_llm", lambda model: lambda p, s, sc: asked.append(p) or
                        '{"products": [{"id": "0", "matches": [0, 1]}]}')

    local = ws.evaluate_clusters([cid], now=NOW)[cid]
    assert not asked and "1688" in local["unfetched"]  # no Gemini without lookups: still to check
    assert local["pillars"]["margin"].details["missing"] == "supplier"

    fresh = ws.evaluate_clusters([cid], fetch_1688=True, now=NOW)[cid]
    assert len(asked) == 1 and calls["1688"] == [["https://img/c.jpg"]]  # no second image search
    margin = fresh["pillars"]["margin"]
    assert margin.available and "1688" not in fresh["unfetched"]
    assert "3 nəticədən eyni məhsul olan 2 elanın medianı ¥17.5" in margin.evidence[1]["value"]
    assert ws.evaluate_clusters([cid], now=NOW)[cid]["pillars"]["margin"].available and len(asked) == 1


@pytest.mark.parametrize("items", [[{"foo": 1}], [{"type": "imageResult", "status": "RISK_CONTROL"}]])
def test_1688_bad_output_is_not_cached(radar_dir, monkeypatch, items):
    monkeypatch.setattr(s1688.apify_adapter, "run_actor", lambda *a, **k: items)
    assert s1688.search_by_image("https://img/y.jpg", CFG["source_1688"], fetch=True) is None
    assert s1688.search_by_image("https://img/y.jpg", CFG["source_1688"], fetch=False) is None


# ── final score, gates, ranking ──────────────────────────────────────────────

def _pillars(velocity=80.0, trend=60.0, margin=40.0, saturation=20.0, **overrides):
    values = {"velocity": velocity, "trend": trend, "margin": margin, "saturation": saturation, "ads": None}
    pillars = {k: ws.PillarResult(score=v, available=v is not None) for k, v in values.items()}
    pillars.update(overrides)
    return pillars


def test_final_score_is_weighted_mean_minus_saturation():
    out = ws.final_score(_pillars(), CFG)
    assert out["final"] == pytest.approx(0.4 * 80 + 0.25 * 60 + 0.35 * 40 - 0.5 * 20)
    assert out["confidence"] == 1.0
    assert out["rank_key"] == out["final"]


def test_missing_pillar_renormalises_and_lowers_confidence():
    out = ws.final_score(_pillars(trend=None, saturation=None), CFG)
    assert out["final"] == pytest.approx((0.4 * 80 + 0.35 * 40) / 0.75, abs=0.05)
    assert out["confidence"] == pytest.approx(0.75)
    assert out["rank_key"] < out["final"]


def test_stale_pillar_lowers_confidence_only():
    stale = ws.PillarResult(score=80.0, available=True, stale=True)
    out = ws.final_score({**_pillars(), "velocity": stale}, CFG)
    assert out["final"] == ws.final_score(_pillars(), CFG)["final"]
    assert out["confidence"] == pytest.approx(0.8)


def test_no_positive_pillar_scores_zero():
    out = ws.final_score(_pillars(velocity=None, trend=None, margin=None), CFG)
    assert out == {"final": 0.0, "confidence": 0.0, "rank_key": 0.0}


def test_gates():
    assert ws.gate_reasons("Manual Vegetable Chopper", _pillars(), ["jbl"]) == []
    assert ws.gate_reasons("JBL Go 4 Speaker", _pillars(), ["jbl"]) == ["brendli məhsuldur (jbl)"]
    assert "satış sürəti datası yoxdur" in ws.gate_reasons("x", _pillars(velocity=None), [])
    low = ws.PillarResult(score=0.0, available=True, reject_reason="marja aşağıdır")
    assert ws.gate_reasons("x", {**_pillars(), "margin": low}, []) == ["marja aşağıdır"]


def test_licensed_terms_trademarks_and_brand_stores_are_gated():
    p = _pillars()
    assert ws.gate_reasons("Disney Princess Belle Dress", p, [], blocked_terms=["disney"]) == [
        "satışa uyğun olmayan məhsuldur (disney)"
    ]
    assert ws.gate_reasons("bella Fits-Anywhere™ Toaster", p, []) == ["brendli məhsuldur (®/™ işarəsi)"]
    assert ws.gate_reasons("Pour Over | Sage | 20oz", p, [], brand_store_only=True) == ["yalnız brend mağazasında satılır"]
    # whole words only, and a typographic apostrophe matches a plain one
    assert ws.gate_reasons("Fully Inflatable Pool", p, ["nfl"]) == []
    assert ws.gate_reasons("Burt’s Bees Lip Balm", p, ["burt's bees"]) == ["brendli məhsuldur (burt's bees)"]


def test_category_terms_apply_in_their_category_and_spare_tools():
    cfg = {"final": {
        "exclude_terms": ["disney"],
        "exclude_terms_by_category": {"beauty": ["foundation", "cream"]},
        "keep_terms_by_category": {"beauty": ["brush"]},
    }}
    assert ws._blocked_terms(cfg, "beauty", "Liquid Foundation SPF 30") == ["disney", "foundation", "cream"]
    assert ws._blocked_terms(cfg, "beauty", "Kabuki Foundation Brush") == ["disney"]
    assert ws._blocked_terms(cfg, "kitchen", "Ice Cream Maker") == ["disney"]


def test_brands_marked_on_the_approval_screen_join_the_brand_gate(radar_dir):
    assert bb.add_term(" HydroJug ", added_by="u1", example="HydroJug Traveler 32oz") == "hydrojug"
    assert bb.add_term("HYDROJUG") == "hydrojug"  # once
    assert bb.load_terms() == ["hydrojug"]
    assert "hydrojug" in ws._blocked_brands(ws.load_scoring_config())


def test_clusters_seen_only_in_brand_stores_are_gated(radar_dir, monkeypatch):
    def shop(origin, title, days_ago):
        url = f"https://{origin}/products/{title.split()[-1].lower()}"
        return {
            "source": "shopify", "item_key": url, "observed_at": (NOW - timedelta(days=days_ago)).isoformat(),
            "origin": origin, "best_rank": 3, "available": 1, "title": title, "url": url, "price": 35.0,
        }

    monkeypatch.setattr(rc, "load_radar_config", lambda: {"shopify": {"dropship_stores": ["Drop-Shop.com"]}})
    rh.add_observations([
        _amazon(7, 25, price=26.0), _amazon(0, 8, price=26.0),
        shop("brand.com", "Linen Shower Curtain", 7), shop("brand.com", "Linen Shower Curtain", 0),
        shop("drop-shop.com", "Electric Lint Remover", 7), shop("drop-shop.com", "Electric Lint Remover", 0),
        shop("brand2.com", "Bamboo Bath Mat", 7), shop("brand2.com", "Bamboo Bath Mat", 0),
        {"source": "meta_ad", "item_key": "https://ads-shop.com/products/bath-mat", "observed_at": NOW.isoformat(),
         "origin": "ads-shop.com", "title": "Bamboo Bath Mat", "price": 35.0, "views": 4},
    ])
    pc.update_clusters()
    with rh.connect() as conn:
        ids = {r["title"]: r["cluster_id"] for r in conn.execute("SELECT cluster_id, title FROM clusters")}
    out = ws.score_clusters(list(ids.values()), now=NOW)
    gate = "yalnız brend mağazasında satılır"
    assert gate in out[ids["Linen Shower Curtain"]]["reject_reasons"]
    assert gate not in out[ids["Electric Lint Remover"]]["reject_reasons"]
    assert gate not in out[ids["Manual Vegetable Chopper"]]["reject_reasons"]
    assert gate not in out[ids["Bamboo Bath Mat"]]["reject_reasons"]  # also advertised on Facebook/Instagram


class _Response:
    status_code = 200
    headers = {"content-type": "application/json"}

    def json(self):
        return {"products": []}


class _Http:
    def __init__(self):
        self.urls = []

    def get(self, url):
        self.urls.append(url)
        return _Response()


def test_best_selling_order_is_read_for_dropship_stores_only():
    http = _Http()
    cfg = {"try_best_selling_rank": False, "dropship_stores": ["Drop-Shop.com"]}
    assert st.fetch_store("drop-shop.com", http, cfg)["ok"]
    assert st.fetch_store("brand.com", http, cfg)["ok"]
    assert [u for u in http.urls if "best-selling" in u] == [
        "https://drop-shop.com/collections/all/products.json?limit=50&sort_by=best-selling"
    ]


def _cand(cid, query, *, title=None, margin=True, final=60.0, confidence=0.75, unfetched=(), reasons=()):
    """A scored candidate as ``score_clusters`` returns it."""
    pillars = _pillars()
    if not margin:
        pillars["margin"] = ws.PillarResult(details={"missing": "supplier"})
    return {
        "cluster_id": cid, "title": title or query.title(), "query": query, "pillars": pillars,
        "final": final, "confidence": confidence, "rank_key": final, "reject_reasons": list(reasons),
        "unfetched": list(unfetched),
    }


def test_quality_reasons():
    assert ws.quality_reasons(_cand("1", "baking mat"), CFG) == []
    no_retail = _cand("2", "baking mat", margin=False)
    no_retail["pillars"]["margin"].details["missing"] = "retail"
    assert ws.quality_reasons(no_retail, CFG) == ["satış qiyməti tapılmadı"]
    assert ws.quality_reasons(_cand("3", "baking mat", margin=False), CFG) == ["tədarükçü tapılmadı (1688)"]
    not_checked = _cand("4", "baking mat", margin=False, unfetched=["1688"])
    assert ws.quality_reasons(not_checked, CFG) == ["tədarükçü yoxlanılmayıb (1688 datası yoxdur)"]
    weak = _cand("5", "baking mat", final=25.0, confidence=0.55)
    assert ws.quality_reasons(weak, CFG) == ["bal aşağıdır (25 < 30)"]


def test_select_candidates_is_diverse_and_skips_rejected(monkeypatch):
    ranked = [
        _cand("1", "spice jars", title="Glass Spice Jars"),
        _cand("2", "spice jar", title="Bamboo Spice Jar"),
        _cand("3", "splash pitcher"),
        _cand("4", "baking mat", title="Silicone Baking Mat"),
        _cand("5", "jbl speaker", reasons=["brendli məhsuldur"]),
    ]
    monkeypatch.setattr(ws, "rank_candidates", lambda *a, **k: ranked)
    monkeypatch.setattr(ws, "score_clusters", lambda *a, **k: pytest.fail("everything is cached"))
    sel = ws.select_candidates("kitchen")
    assert [r["cluster_id"] for r in sel.picked] == ["1", "3", "4"]
    assert sel.gated == 1 and sel.fetched == 0
    seen = [{"name": "Splash Pitcher", "english_name": "Splash Pitcher"}]
    sel = ws.select_candidates("kitchen", excluded=seen)
    assert [r["cluster_id"] for r in sel.picked] == ["1", "4"] and sel.seen == 1


@pytest.fixture
def twelve_unchecked(monkeypatch):
    """12 candidates with nothing cached; ``passing`` decides which have a margin once fetched."""
    ranked = [_cand(f"c{i}", f"kitchen tool{i}", margin=False, unfetched=["1688"]) for i in range(12)]
    state = {"calls": [], "passing": set()}

    def fake_score(ids, *, enrich=False, now=None, country="US", fetch_ads=None):
        assert enrich and fetch_ads is False  # the ad check waits for the trend and the margin
        state["calls"].append(list(ids))
        return {cid: _cand(cid, f"kitchen tool{cid[1:]}", margin=cid in state["passing"]) for cid in ids}

    monkeypatch.setattr(ws, "rank_candidates", lambda *a, **k: ranked)
    monkeypatch.setattr(ws, "score_clusters", fake_score)
    return state


def test_lazy_batches_stop_once_three_pass(twelve_unchecked):
    twelve_unchecked["passing"] = {"c2", "c5", "c8", "c11"}
    sel = ws.select_candidates("kitchen")
    assert twelve_unchecked["calls"] == [["c0", "c1", "c2"], ["c3", "c4", "c5"], ["c6", "c7", "c8"]]
    assert [r["cluster_id"] for r in sel.picked] == ["c2", "c5", "c8"]
    assert sel.fetched == 9 and sel.reason_counts() == {"tədarükçü tapılmadı": 6}


def test_lazy_batches_stop_at_the_fetch_limit(twelve_unchecked):
    twelve_unchecked["passing"] = {"c10"}  # would pass, but only 9 candidates are fetched
    sel = ws.select_candidates("kitchen")
    assert len(twelve_unchecked["calls"]) == 3 and sel.fetched == 9
    assert sel.picked == [] and sel.unchecked == 3
    assert "3 namizəd limitə görə yoxlanılmadı" in sel.summary()


def test_cached_candidates_do_not_use_the_fetch_limit(monkeypatch):
    ranked = [_cand(f"c{i}", f"kitchen tool{i}", margin=False) for i in range(10)]  # known: no supplier
    ranked.append(_cand("c10", "kitchen tool10", margin=False, unfetched=["1688"]))
    calls = []
    monkeypatch.setattr(ws, "rank_candidates", lambda *a, **k: ranked)
    monkeypatch.setattr(ws, "score_clusters", lambda ids, **k: calls.append(ids) or {"c10": _cand("c10", "kitchen tool10")})
    sel = ws.select_candidates("kitchen")
    assert calls == [["c10"]] and [r["cluster_id"] for r in sel.picked] == ["c10"]
    assert sel.judged == 11 and sel.fetched == 1


def test_pool_ids_go_before_the_ranked_radar(monkeypatch):
    ranked = [_cand("a", "garlic press", final=90.0), _cand("b", "herb scissors")]
    outside = _cand("p", "oil sprayer")  # an older pool product, no longer in the ranked window
    monkeypatch.setattr(ws, "rank_candidates", lambda *a, **k: ranked)
    monkeypatch.setattr(ws, "score_clusters", lambda ids, **k: {"p": outside} if ids == ["p"] else {})
    sel = ws.select_candidates("kitchen", limit=2, first=["p", "b"])
    assert [r["cluster_id"] for r in sel.picked] == ["b", "p"]


def test_best_case_score_fills_only_the_missing_pillars():
    r = _cand("a", "garlic press", margin=False)
    full = ws.final_score(_pillars(margin=100.0, ads=ws.PillarResult(score=100.0, available=True)), CFG)["final"]
    assert ws.best_case_score(r, CFG) == full
    # known pillars stay as they are: only the missing ad check counts as full points
    known = ws.final_score(_pillars(ads=ws.PillarResult(score=100.0, available=True)), CFG)["final"]
    assert ws.best_case_score(_cand("b", "garlic press"), CFG) == known < full


def test_a_candidate_that_cannot_reach_the_bar_is_not_paid_for(monkeypatch):
    slow = _cand("slow", "garlic press", margin=False, unfetched=["1688"])
    slow["pillars"].update(velocity=ws.PillarResult(score=5.0, available=True),
                           saturation=ws.PillarResult(score=100.0, available=True))
    ranked = [slow, _cand("ok", "herb scissors", margin=False, unfetched=["1688"])]
    calls = []
    monkeypatch.setattr(ws, "rank_candidates", lambda *a, **k: ranked)
    monkeypatch.setattr(ws, "score_clusters", lambda ids, **k: calls.append(list(ids)) or {"ok": _cand("ok", "herb scissors")})
    sel = ws.select_candidates("kitchen")
    assert calls == [["ok"]] and sel.fetched == 1 and [r["cluster_id"] for r in sel.picked] == ["ok"]
    assert sel.dropped[0]["cluster_id"] == "slow" and sel.dropped[0]["reasons"][0].startswith("bal aşağıdır (ən yaxşı halda")


def test_the_ad_check_comes_last_and_only_where_it_can_still_lift(monkeypatch):
    def scored(cid, final, velocity):
        r = _cand(cid, f"tool {cid}", final=final, unfetched=["ads"])
        r["pillars"]["velocity"] = ws.PillarResult(score=velocity, available=True)
        return r

    first = {"high": scored("high", 50.0, 80.0), "hopeless": scored("hopeless", 5.0, 1.0)}
    first["hopeless"]["pillars"].update(trend=ws.PillarResult(score=0.0, available=True),
                                        margin=ws.PillarResult(score=0.0, available=True),
                                        saturation=ws.PillarResult(score=100.0, available=True))
    first["rejected"] = scored("rejected", 60.0, 90.0)
    first["rejected"]["reject_reasons"] = ["doymuş məhsul siyahısındadır"]
    calls = []

    def fake_score(ids, *, enrich=False, fetch_ads=None, now=None, country="US"):
        calls.append((list(ids), enrich, fetch_ads))
        return {cid: first[cid] for cid in ids} if enrich else {cid: _cand(cid, f"tool {cid}") for cid in ids}

    monkeypatch.setattr(ws, "score_clusters", fake_score)
    out = ws.enrich_clusters(["high", "hopeless", "rejected"])
    assert calls == [(["high", "hopeless", "rejected"], True, False), (["high"], False, True)]
    assert out["high"]["unfetched"] == [] and out["hopeless"]["unfetched"] == ["ads"]


def test_cache_only_selection_makes_no_lookup(monkeypatch):
    ranked = [_cand("a", "garlic press", margin=False, unfetched=["1688"]), _cand("b", "herb scissors")]
    monkeypatch.setattr(ws, "rank_candidates", lambda *a, **k: ranked)
    monkeypatch.setattr(ws, "score_clusters", lambda *a, **k: pytest.fail("no lookup without enrich"))
    sel = ws.select_candidates("kitchen", enrich=False)
    assert [r["cluster_id"] for r in sel.picked] == ["b"] and sel.fetched == 0 and sel.unchecked == 0
    assert sel.dropped[0]["reasons"] == ["tədarükçü yoxlanılmayıb (1688 datası yoxdur)"]


def test_cli_reports_empty_radar(radar_dir, capsys):
    assert ws.main(["--category", "kitchen"]) == 1
    assert "radar skanı lazımdır" in capsys.readouterr().out


# ── daily enrichment (scheduler) ─────────────────────────────────────────────

def test_enrichment_is_off_by_default(radar_dir, monkeypatch):
    monkeypatch.setattr(ws, "rank_candidates", lambda *a, **k: pytest.fail("must not run"))
    assert ws.enrich_category_if_due("kitchen") is None


def test_enrichment_runs_once_per_day_per_category(radar_dir, monkeypatch):
    monkeypatch.setattr(rc, "load_radar_config", lambda: {"scoring": {"scheduler": {"enabled": True}}})
    calls = []

    def fake_rank(category, **kwargs):
        calls.append((category, kwargs["enrich"]))
        return [{"pillars": {"margin": ws.PillarResult(available=True)}}]

    monkeypatch.setattr(ws, "rank_candidates", fake_rank)
    assert ws.enrich_category_if_due("kitchen", NOW) == 1
    assert ws.enrich_category_if_due("kitchen", NOW + timedelta(hours=1)) is None
    assert ws.enrich_category_if_due("general", NOW) is None  # not one of the 10 categories
    assert ws.enrich_category_if_due("kitchen", NOW + timedelta(days=1)) == 1
    assert calls == [("kitchen", 10), ("kitchen", 10)]


def test_sourcing_query_survives_fullwidth_punctuation():
    title = "Bearwind Electric Hand Warmers Rechargeable 2 Pack，Floral Art Design Magnetic Hand Warmers，Safe＆Fast Heating"
    assert sd.sourcing_query(title) == "hand warmers rechargeable"


# ── cache reads and the users already shown a product ─────────────────────────

def test_cache_is_read_in_one_go_and_1688_buys_only_what_is_not_cached(radar_dir, monkeypatch):
    fresh, old = "2026-12-04T10:00:00+00:00", "2026-11-01T10:00:00+00:00"
    sd._cache_put("cj_cache", "1688:https://img/a.jpg", [{"offer_id": "1"}], fresh)
    sd._cache_put("cj_cache", "1688:https://img/b.jpg", [], old)  # expired
    keys = [f"k{i}" for i in range(1200)]  # more than one IN (...) chunk
    for k in keys[::400]:
        sd._cache_put("trend_cache", k, [1.0], fresh)
    assert set(sd._cache_get_many("trend_cache", keys + ["k0"])) == {"k0", "k400", "k800"}
    assert sd._cache_get("trend_cache", "k1") is None

    monkeypatch.setattr(sd, "_fresh", lambda at, hours: at == fresh)
    monkeypatch.setattr(s1688, "_fresh", lambda at, hours: at == fresh)
    bought = []
    monkeypatch.setattr(s1688, "search_by_image", lambda url, cfg, fetch: bought.append(url) or {"candidates": []})
    images = {"c1": "https://img/a.jpg", "c2": "https://img/b.jpg", "c3": "https://img/a.jpg", "c4": ""}
    out = ws._search_1688(images, {"parallel_runs": 3}, fetch=False)
    assert out["c1"]["candidates"] == [{"offer_id": "1"}] and out["c3"] == out["c1"]
    assert out["c2"] is None and out["c4"] is None and bought == []  # cache only: nothing bought
    ws._search_1688(images, {"parallel_runs": 3}, fetch=True)
    assert sorted(bought) == ["", "https://img/b.jpg"]  # the cached photo is not searched again


def test_users_shown_counts_distinct_users_with_a_matching_product(monkeypatch):
    import sqlite3

    import tools.discovery_pool as dp

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE user_product_history (user_id TEXT, english_name TEXT)")
    conn.executemany("INSERT INTO user_product_history VALUES (?, ?)", [
        ("u1", "Electric Oil Dispenser Bottle"), ("u2", "Automatic Oil Dispenser Bottle, 500ml"),
        ("u1", "Oil Dispenser Bottle"), ("u3", "Silicone Garlic Peeler"),
    ])
    monkeypatch.setattr(dp, "_get_conn", lambda: conn)
    counts = sd.count_users_shown(["Electric Oil Dispenser Bottle for Kitchen", "Christmas Tree Skirt"])
    assert counts == {"Electric Oil Dispenser Bottle for Kitchen": 2, "Christmas Tree Skirt": 0}
