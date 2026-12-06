"""The Meta Ad Library check of a candidate (tools/meta_ads_library.get_ad_checks) and the ads parts of
the score, on real (trimmed) actor rows. No network, no paid calls."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tools.apify_adapter as aa
import tools.meta_ads_library as mal
import tools.product_clusters as pc
import tools.radar_common as rc
import tools.radar_history as rh
import tools.scoring_data as sd
import tools.source_1688 as s1688
import tools.winning_score as ws

FIXTURE = Path(__file__).parent / "fixtures" / "apify" / "curious_coder_facebook-ads-library-scraper_check.json"
NOW = datetime(2026, 12, 6, 18, tzinfo=timezone.utc)
CHECK = {**mal.CHECK_DEFAULTS}
ADS = ws.DEFAULTS["ads"]


def _rows():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _rows_of(keyword):
    return [r for r in _rows() if mal._query_of(r) == keyword]


@pytest.fixture
def meta(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path)
    monkeypatch.setattr(rc, "load_radar_config", lambda: {})
    monkeypatch.setattr(aa, "get_token", lambda: "tok")
    state = {"runs": [], "rows": _rows()}

    def fake_run(actor, run_input, **kw):
        state["runs"].append((actor, run_input, kw))
        if isinstance(state["rows"], Exception):
            raise state["rows"]
        return state["rows"]

    monkeypatch.setattr(aa, "run_actor", fake_run)
    return state


# ── one search ───────────────────────────────────────────────────────────────

def test_a_search_gives_ads_advertisers_and_ages():
    s = mal.summarise_ads(_rows_of("vegetable chopper"), NOW, CHECK)
    assert s["active_ads"] == 243 and s["sampled"] == 6 and s["advertisers"] == 6  # total of the search, first page
    assert s["long_running"] == 4 and s["new_ads"] == 2 and s["median_age_days"] == 24.4 and s["oldest_days"] == 137
    assert s["platforms"] == ["facebook", "instagram"]
    assert "siennaandstone.co" in s["domains"]

    young = mal.summarise_ads(_rows_of("flying saucer ball"), NOW, CHECK)
    assert young["active_ads"] == 266 and young["advertisers"] == 2 and young["long_running"] == 0 and young["new_ads"] == 5
    assert young["top_advertisers"][0] == "Heyideer"

    assert mal.summarise_ads([], NOW, CHECK)["active_ads"] == 0


def test_inactive_and_messenger_only_ads_are_left_out():
    rows = _rows_of("vegetable chopper")
    rows[0]["is_active"] = False
    rows[1]["publisher_platform"] = ["MESSENGER"]
    s = mal.summarise_ads(rows, NOW, CHECK)
    assert s["sampled"] == 4


# ── fetching and the cache ───────────────────────────────────────────────────

def test_missing_keywords_are_searched_once_and_cached(meta):
    checks = mal.get_ad_checks(["Vegetable Chopper", "flying saucer ball", "ufo lamp"], fetch=True, now=NOW)
    (actor, run_input, kw), = meta["runs"]
    assert actor == "curious_coder~facebook-ads-library-scraper" and kw["purpose"] == "meta_ads_check"
    # the actor passes the per-URL limit by up to a page of 30: the run's item limit leaves room for it
    assert run_input["count"] == 120 and run_input["limitPerSource"] == 10
    assert all("search_type=keyword_unordered" in u["url"] and "active_status=active" in u["url"] for u in run_input["urls"])
    assert kw["max_charge_usd"] == pytest.approx(0.00005 + 120 * 0.00075)

    assert checks["vegetable chopper"]["active_ads"] == 243
    assert checks["ufo lamp"]["active_ads"] == 0  # the run was not cut short: no ads at all
    assert "q=vegetable%20chopper" in checks["vegetable chopper"]["url"]

    again = mal.get_ad_checks(["vegetable chopper", "ufo lamp"], fetch=True, now=NOW + timedelta(hours=10))
    assert len(meta["runs"]) == 1 and again["vegetable chopper"]["fetched_at"] == NOW.isoformat()
    assert mal.missing_ad_checks(["vegetable chopper", "ufo lamp"], now=NOW + timedelta(hours=10)) == []
    assert mal.missing_ad_checks(["vegetable chopper"], now=NOW + timedelta(hours=73)) == ["vegetable chopper"]


def test_a_run_stopped_at_its_limit_leaves_unanswered_keywords_missing(meta):
    meta["rows"] = _rows() * 10  # 120 items: the run's limit for 3 keywords
    cfg = CHECK
    checks = mal.get_ad_checks(["vegetable chopper", "flying saucer ball", "ufo lamp"], fetch=True, cfg=cfg, now=NOW)
    assert "ufo lamp" not in checks and set(checks) == {"vegetable chopper", "flying saucer ball"}
    assert mal.missing_ad_checks(["ufo lamp"], cfg, NOW) == ["ufo lamp"]


def test_an_apify_failure_caches_nothing(meta):
    meta["rows"] = aa.ApifyError("Apify 'meta_ads_check' limiti dolub")
    assert mal.get_ad_checks(["vegetable chopper"], fetch=True, now=NOW) == {}
    assert mal.missing_ad_checks(["vegetable chopper"], now=NOW) == ["vegetable chopper"]


def test_a_disabled_check_neither_fetches_nor_waits(meta):
    cfg = {**CHECK, "enabled": False}
    assert mal.get_ad_checks(["vegetable chopper"], fetch=True, cfg=cfg, now=NOW) == {}
    assert mal.missing_ad_checks(["vegetable chopper"], cfg, NOW) == [] and not meta["runs"]


# ── the ads pillar ───────────────────────────────────────────────────────────

def _check(keyword):
    return {**mal.summarise_ads(_rows_of(keyword), NOW, CHECK), "fetched_at": NOW.isoformat(), "url": "https://fb/lib"}


def test_long_running_ads_of_many_advertisers_score_high():
    p = ws.ads_pillar(_check("vegetable chopper"), [], ADS, NOW)
    assert p.available and not p.partial and p.score == 52.2  # 14 long-running + 13.9 advertisers + 19.3 volume + 5 new
    assert "243 aktiv reklam" in p.evidence[0]["value"] and "ən uzunu 137 gün" in p.evidence[0]["value"]
    assert p.evidence[0]["source"] == "meta_ads" and p.evidence[0]["url"] == "https://fb/lib"


def test_a_new_product_scaled_by_one_advertiser_scores_lower():
    p = ws.ads_pillar(_check("flying saucer ball"), [], ADS, NOW)
    assert p.score == 34.9 and p.details["parts"]["long_running"] == 0 and p.details["parts"]["new"] == 12.5


def test_no_ads_is_a_zero_not_missing_data():
    p = ws.ads_pillar({**mal.summarise_ads([], NOW, CHECK), "fetched_at": "", "url": ""}, [], ADS, NOW)
    assert p.available and p.score == 0 and "aktiv reklam yoxdur" in p.evidence[0]["value"]


def _meta_obs(item, days_ago, ads, started_days_ago, origin="shop-a.com"):
    return {
        "source": "meta_ad", "item_key": f"https://{origin}/products/{item}",
        "observed_at": (NOW - timedelta(days=days_ago)).isoformat(), "origin": origin,
        "title": "Flying Saucer Dog Ball", "url": f"https://{origin}/products/{item}", "price": 24.0,
        "views": ads, "posted_at": (NOW - timedelta(days=started_days_ago)).isoformat(), "category": "pet",
    }


def test_without_a_check_the_discovery_ads_stand_in():
    obs = [_meta_obs("ball", 0, 6, 20), _meta_obs("ball-2", 1, 2, 3, origin="shop-b.com")]
    p = ws.ads_pillar(None, obs, ADS, NOW)
    assert p.available and p.partial and p.evidence[0]["source"] == "meta_ad"
    assert p.details["active_ads"] == 8 and p.details["long_running"] == 6 and p.details["advertisers"] == 2
    assert not ws.ads_pillar(None, [_meta_obs("ball", 20, 6, 30)], ADS, NOW).available  # too old
    assert not ws.ads_pillar(None, [], ADS, NOW).available


def test_many_active_ads_add_saturation():
    sat = ws.saturation_pillar(store_count=None, amazon_reviews=None, age_days=None, trend_score=None,
                               internal_users=None, known_saturated=False, cfg=ws.DEFAULTS["saturation"],
                               meta_ads=7620, meta_ads_steps=ADS["saturation_steps"])  # cat water fountain
    assert sat.score == 60 and "Meta-da 7,620 aktiv reklam" in sat.evidence[0]["value"]
    few = ws.saturation_pillar(store_count=None, amazon_reviews=None, age_days=None, trend_score=None,
                               internal_users=None, known_saturated=False, cfg=ws.DEFAULTS["saturation"],
                               meta_ads=None, meta_ads_steps=ADS["saturation_steps"])
    assert not few.available


# ── Meta discovery as a sales signal ─────────────────────────────────────────

def test_advertised_products_have_their_own_velocity():
    v = ws.velocity_pillar([_meta_obs("ball", 5, 6, 25), _meta_obs("ball", 0, 8, 30)], {}, False,
                           ws.DEFAULTS["velocity"], NOW)
    assert v.available and not v.partial and v.evidence[0]["source"] == "meta_ad"
    assert "8 aktiv reklam" in v.evidence[0]["value"] and "ən köhnəsi 30 gündür aktiv" in v.evidence[0]["value"]
    assert v.details["parts"] == {"ads": 31.1, "longevity": 30.0, "stores": 0.0, "persistence": 15.0}
    # a week-old discovery reading is not stale: a query comes round every ~8 days
    assert not ws.velocity_pillar([_meta_obs("ball", 7, 8, 30)], {}, False, ws.DEFAULTS["velocity"], NOW).stale


def test_advertised_and_amazon_get_the_cross_platform_bonus():
    amazon = {"source": "amazon", "item_key": "B0BALL", "list_type": "bestsellers", "observed_at": NOW.isoformat(),
              "origin": "amazon:pet:bestsellers", "rank": 10, "title": "Flying Saucer Dog Ball"}
    v = ws.velocity_pillar([amazon, _meta_obs("ball", 0, 8, 30)], {}, False, ws.DEFAULTS["velocity"], NOW)
    assert v.details["cross_platform"] and {e["source"] for e in v.evidence} == {"amazon", "meta_ad"}


# ── end to end ───────────────────────────────────────────────────────────────

def _block(prices):
    return {"type": "imageResult", "status": "OK", "results": [
        {"offerId": str(i), "priceYuan": p, "moq": 2, "title": "切菜器"} for i, p in enumerate(prices)
    ]}


def test_the_check_runs_after_the_margin_and_beside_the_trend(meta, monkeypatch):
    monkeypatch.setattr(rc, "load_radar_config", lambda: {"scoring": {"ads": {"enabled": True, "weight": 0.15}}})
    monkeypatch.setattr(sd, "count_users_shown", lambda titles: {t: 0 for t in titles})
    monkeypatch.setattr(s1688, "_fx_cny_per_usd", lambda: 7.0)
    now = NOW  # the fixture's ads are aged from it
    rh.add_observations([
        {"source": "amazon", "item_key": "B0CHOP", "list_type": "bestsellers", "observed_at": now.isoformat(),
         "origin": "amazon:kitchen:bestsellers", "category": "kitchen", "rank": 8, "reviews": 160, "price": 26.0,
         "title": "Manual Vegetable Chopper", "url": "https://www.amazon.com/dp/B0CHOP", "image": "https://img/c.jpg"},
    ])
    pc.update_clusters()
    with rh.connect() as conn:
        cid = conn.execute("SELECT cluster_id FROM clusters").fetchone()[0]

    def fake_run(actor, run_input, **kw):
        meta["runs"].append((actor, run_input, kw))
        if "trends" in actor:
            series = [{"time": str(i), "value": [10 + i]} for i in range(60)]
            return [{"searchTerm": t, "interestOverTime_timelineData": series} for t in run_input["searchTerms"]]
        if "facebook" in actor:  # the chopper's ads, answered for the cluster's own keyword
            return [{**r, "url": run_input["urls"][0]["url"]} for r in _rows_of("vegetable chopper")]
        return [_block([14, 21, 28])]

    monkeypatch.setattr(aa, "run_actor", fake_run)

    offline = ws.evaluate_clusters([cid], now=now)[cid]
    assert not offline["pillars"]["ads"].available and "ads" not in offline["unfetched"]  # no margin yet: not wanted

    out = ws.score_clusters([cid], enrich=True, now=now)[cid]
    purposes = [kw["purpose"] for _, _, kw in meta["runs"]]
    assert sorted(purposes) == ["1688", "meta_ads_check", "trends"]
    ads = out["pillars"]["ads"]
    assert ads.available and ads.score == 52.2 and out["unfetched"] == []
    assert out["pillars"]["saturation"].details["components"].get("meta_ads") == 0  # 243 ads: below 2,000

    cached = ws.score_clusters([cid], now=now)[cid]
    assert cached["pillars"]["ads"].score == 52.2 and len(meta["runs"]) == 3
