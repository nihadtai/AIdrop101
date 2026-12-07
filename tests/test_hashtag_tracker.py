"""TikTok/Instagram hashtags (tools/hashtag_tracker.py), product names from captions
(tools/social_product_extract.py) and the social parts of the score, on real (trimmed) actor rows.
No network, no paid calls, no Gemini."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tools.apify_adapter as aa
import tools.hashtag_tracker as ht
import tools.meta_ads_library as mal
import tools.radar_common as rc
import tools.radar_history as rh
import tools.radar_worker as rw
import tools.shopify_store_validator as ssv
import tools.social_product_extract as spe
import tools.winning_score as ws

FIXTURES = Path(__file__).parent / "fixtures" / "apify"
NOW = datetime(2026, 12, 6, 18, tzinfo=timezone.utc)
CFG = ws.DEFAULTS["velocity"]

# what the model answers, by a piece of the caption
NAMES = {
    "One twist. Four plug types": ("universal travel adapter", "electronics"),
    "Little kitchen tool": ("herb scissors", "kitchen"),
    "CUDDLE BUDDY": ("hugging patting pillow", "home"),
    "full-body umbrella": ("full body umbrella", "fashion"),
    "under-sink": ("under sink organizer", "home"),
}


def _rows(platform):
    name = "clockworks_tiktok-hashtag-scraper" if platform == "tiktok" else "apify_instagram-hashtag-scraper"
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


class FakeLLM:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def __call__(self, prompt, system, schema):
        posts = [json.loads(line) for line in prompt.splitlines()[1:]]
        self.calls.append([p["id"] for p in posts])
        if self.fail:
            raise RuntimeError("503 overloaded")
        out = []
        for p in posts:
            name, cat = next(((n, c) for k, (n, c) in NAMES.items() if k in p["caption"]), (None, None))
            out.append({"id": p["id"], "product": name, "category": cat})
        return json.dumps({"posts": out})


@pytest.fixture
def radar(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path)
    monkeypatch.setattr(rc, "load_radar_config", lambda: {
        "tiktok": {"hashtag": {"hashtags": ["gadgets", "kitchengadgets", "amazonfinds", "founditonamazon"]}},
        "instagram": {"hashtag": {"hashtags": ["tiktokmademebuyit", "amazonfinds", "founditonamazon"]}},
    })
    monkeypatch.setattr(aa, "get_token", lambda: "tok")
    monkeypatch.setattr(spe, "_api_key", lambda: "key")
    offered = []
    monkeypatch.setattr(ssv, "consider_candidates", lambda cands, **kw: offered.extend(cands) or {"candidates": len(cands)})
    state = {"runs": [], "rows": None, "offered": offered}

    def fake_run(actor, run_input, **kw):
        state["runs"].append((actor, run_input, kw))
        if isinstance(state["rows"], Exception):
            raise state["rows"]
        return state["rows"]

    monkeypatch.setattr(aa, "run_actor", fake_run)
    return state


def _observations(source):
    with rh.connect() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM observations WHERE source = ? ORDER BY item_key", (source,))]


# ── posts ────────────────────────────────────────────────────────────────────

def test_a_tiktok_row_becomes_a_post():
    post = ht._tiktok_post(_rows("tiktok")[1])
    assert post["id"] == "7715862382739754271" and post["views"] == 739400 and post["author"] == "leomtech"
    assert post["posted_at"] == "2026-12-05T16:47:01+00:00" and post["hashtag"] == "gadgets"
    assert post["url"].startswith("https://www.tiktok.com/@leomtech/video/") and post["image"].startswith("https://")


def test_an_instagram_row_becomes_a_post():
    reel, photo = ht._instagram_post(_rows("instagram")[0]), ht._instagram_post(_rows("instagram")[2])
    assert reel["views"] == 607159 and reel["likes"] == 10924 and reel["hashtag"] == "tiktokmademebuyit"
    assert reel["author"] == "dozydaikon" and reel["posted_at"] == "2026-11-17T21:42:53+00:00"
    assert photo["views"] is None and photo["likes"] == 186 and photo["hashtag"] == "amazonfinds"


def test_only_recent_and_popular_posts_are_kept():
    tiktok_cfg, ig_cfg = ht.PLATFORMS["tiktok"].defaults, ht.PLATFORMS["instagram"].defaults
    kept = [p["id"] for r in _rows("tiktok") if ht.keep_post(p := ht._tiktok_post(r), tiktok_cfg, NOW)]
    # door stopper: 4.5M plays but 73 days old; the 2022 top video; a list of 20 finds with 24k
    # plays; a TikTok Shop post with 42 plays
    assert kept == ["7715862382739754271", "7710934613866056973"]
    kept = [p["author"] for r in _rows("instagram") if ht.keep_post(p := ht._instagram_post(r), ig_cfg, NOW)]
    # a carousel with 186 likes and a 39-day-old reel are dropped; a reel without plays counts its likes
    assert kept == ["dozydaikon", "mayaonthecall", "maglara.home"]


# ── names ────────────────────────────────────────────────────────────────────

def test_store_links_are_found_in_captions():
    caption = _rows("instagram")[0]["caption"]
    assert spe.caption_links(caption) == ["https://dozydaikon.shop"]
    text = "Get it at ShopZipzo.com/products/Neck-Fan! not on amazon.com or linktr.ee/x, ask @shop.co or mr.beast"
    assert spe.caption_links(text) == ["https://ShopZipzo.com/products/Neck-Fan"]


def test_names_come_from_gemini_once_and_from_a_linked_product_page(radar, monkeypatch):
    linked = []
    monkeypatch.setattr(mal, "fetch_shopify_product", lambda domain, handle, http: linked.append((domain, handle)) or {
        "title": "Portable Neck Fan", "price": 29.95, "image": "https://cdn.shopify.com/neck.jpg",
    })
    posts = [
        {"id": "1", "caption": _rows("instagram")[0]["caption"]},
        {"id": "2", "caption": "My fave! shopzipzo.com/products/neck-fan"},
        {"id": "3", "caption": "20 VIRAL AMAZON FINDS"},
    ]
    llm = FakeLLM()
    got = spe.extract_products("instagram_post", posts, llm=llm, now=NOW)
    assert llm.calls == [["1", "3"]]  # the linked one needs no model
    assert got["products"]["1"] == {"product": "hugging patting pillow", "category": "home", "via": "gemini"}
    assert got["products"]["3"]["product"] is None
    assert got["products"]["2"]["via"] == "link" and got["products"]["2"]["price"] == 29.95
    assert got["products"]["2"]["url"] == "https://shopzipzo.com/products/neck-fan" and linked == [("shopzipzo.com", "neck-fan")]
    assert got["links"]["1"] == ["https://dozydaikon.shop"]

    again = spe.extract_products("instagram_post", posts, llm=llm, now=NOW)
    assert len(llm.calls) == 1 and again["asked"] == 0 and again["products"] == got["products"]  # cached
    # the cache is per platform: the same id on TikTok is another post
    spe.extract_products("tiktok_video", posts[:1], llm=llm, now=NOW)
    assert llm.calls[-1] == ["1"]


def test_a_failed_batch_is_not_cached_and_odd_answers_are_cleaned(radar):
    posts = [{"id": "a", "caption": "CUDDLE BUDDY pillow"}]
    failed = spe.extract_products("tiktok_video", posts, llm=FakeLLM(fail=True), now=NOW)
    assert failed["products"] == {} and failed["failed"] == 1

    def odd(prompt, system, schema):
        return json.dumps({"posts": [{"id": "a", "product": "Pillow", "category": "furniture"}, {"id": "zz", "product": "x y"}]})

    got = spe.extract_products("tiktok_video", posts, llm=odd, now=NOW)
    assert got["products"] == {"a": {"product": None, "category": None, "via": "gemini"}}  # one word, unknown category


def test_without_a_gemini_key_posts_stay_unnamed(radar, monkeypatch):
    monkeypatch.setattr(spe, "_api_key", lambda: "")
    got = spe.extract_products("tiktok_video", [{"id": "a", "caption": "CUDDLE BUDDY"}], now=NOW)
    assert got["products"] == {} and got["failed"] == 1


# ── runs ─────────────────────────────────────────────────────────────────────

def test_a_tiktok_run_records_the_named_videos(radar):
    radar["rows"] = _rows("tiktok")
    llm = FakeLLM()
    result = ht.run("tiktok", "pet", llm=llm, now=NOW)
    assert result["ran"] and result["kept"] == 2 and result["named"] == 2 and result["recorded"] == 2

    actor, run_input, kw = radar["runs"][0]
    assert actor == "clockworks~tiktok-hashtag-scraper" and kw["purpose"] == "tiktok_hashtag"
    assert run_input["hashtags"] == ["gadgets", "kitchengadgets", "amazonfinds"] and run_input["resultsPerPage"] == 30
    assert kw["max_charge_usd"] == pytest.approx(90 * 0.002 + 0.01)
    assert llm.calls == [["7715862382739754271", "7710934613866056973"]]  # only the kept posts are named

    obs = {o["title"]: o for o in _observations("tiktok_video")}
    adapter = obs["universal travel adapter"]
    assert adapter["item_key"] == "7715862382739754271" and adapter["list_type"] == "hashtag"
    assert adapter["views"] == 739400 and adapter["origin"] == "@leomtech" and adapter["category"] == "electronics"
    assert adapter["posted_at"] == "2026-12-05T16:47:01+00:00" and adapter["price"] is None
    assert obs["herb scissors"]["category"] == "kitchen"

    assert ht.run("tiktok", llm=llm, now=NOW + timedelta(hours=10))["reason"] == "fresh"
    ht.run("tiktok", llm=llm, now=NOW + timedelta(hours=73))
    assert radar["runs"][1][1]["hashtags"] == ["founditonamazon", "gadgets", "kitchengadgets"]  # the next ones in turn
    assert len(llm.calls) == 1  # the same videos again: names from the cache
    assert len(_observations("tiktok_video")) == 4  # seen twice: views can be followed


def test_posts_left_unnamed_are_named_in_the_next_run(radar):
    radar["rows"] = _rows("tiktok")
    first = ht.run("tiktok", llm=FakeLLM(fail=True), now=NOW)
    assert first["named"] == 0 and first["unnamed"] == 2 and _observations("tiktok_video") == []

    radar["rows"] = []  # nothing new: the pending posts are named without them
    second = ht.run("tiktok", force=True, llm=FakeLLM(), now=NOW + timedelta(hours=1))
    assert second["named"] == 2 and second["unnamed"] == 0


def test_an_instagram_run_offers_linked_stores(radar):
    radar["rows"] = _rows("instagram")
    result = ht.run("instagram", llm=FakeLLM(), now=NOW)
    assert result["named"] == 3 and radar["runs"][0][1] == {
        "hashtags": ["tiktokmademebuyit", "amazonfinds"], "resultsType": "posts", "resultsLimit": 30,
    }
    assert radar["runs"][0][2]["purpose"] == "instagram_hashtag"
    pillow = next(o for o in _observations("instagram_post") if o["origin"] == "@dozydaikon")
    assert pillow["title"] == "hugging patting pillow" and pillow["views"] == 607159
    shelf = next(o for o in _observations("instagram_post") if o["origin"] == "@maglara.home")
    assert shelf["views"] == 5737  # a reel without a play count: its likes
    assert radar["offered"] == [{
        "domain": "https://dozydaikon.shop", "category": "home", "ad_started": "2026-11-17T21:42:53+00:00",
        "ad_url": "https://dozydaikon.shop", "page_name": "@dozydaikon",
    }]


def test_no_paid_run_without_gemini_or_on_an_apify_error(radar, monkeypatch):
    monkeypatch.setattr(spe, "_api_key", lambda: "")
    assert ht.run("tiktok", now=NOW)["reason"] == "not_configured" and radar["runs"] == []

    monkeypatch.setattr(spe, "_api_key", lambda: "key")
    radar["rows"] = aa.ApifyError("budget")
    failed = ht.run("tiktok", llm=FakeLLM(), now=NOW)
    assert failed["reason"] == "error"
    assert ht.run("tiktok", llm=FakeLLM(), now=NOW + timedelta(hours=1))["reason"] == "retry_later"


def test_the_worker_runs_both_hashtag_sources():
    assert {"tiktok_hashtag", "instagram_hashtag"} <= set(rw.PAID_SOURCES)


# ── score ────────────────────────────────────────────────────────────────────

def _post(source, key, at, views, origin, posted_days_ago, **extra):
    return {"source": source, "item_key": key, "observed_at": at.isoformat(), "views": views, "origin": origin,
            "posted_at": (NOW - timedelta(days=posted_days_ago)).isoformat(), "url": f"https://x/{key}", **extra}


def test_social_velocity_counts_views_creators_and_freshness():
    rows = [
        _post("tiktok_video", "v1", NOW - timedelta(days=4), 300000, "@a", 6),
        _post("tiktok_video", "v1", NOW, 1200000, "@a", 6),
        _post("tiktok_video", "v2", NOW, 80000, "@b", 3),
    ]
    v = ws.velocity_pillar(rows, {}, False, CFG, NOW)
    assert v.details["parts"] == {"views": 35.0, "creators": 6.2, "fresh": 13.5, "persistence": 10.0}
    assert v.score == 64.8 and not v.partial and not v.stale and not v.details["cross_platform"]
    assert v.evidence[0]["source"] == "tiktok_video" and v.evidence[0]["url"] == "https://x/v1"
    assert v.evidence[0]["value"] == "TikTok: 2 video, ən çoxu 1.2M baxış, 2 yaradıcı, ən yenisi 3 gün əvvəl, 2 skanda görünüb"

    one = ws.velocity_pillar(rows[2:], {}, False, CFG, NOW)
    assert one.partial and one.details["parts"]["views"] == 15.8  # 80k plays: half way from 10k to 1M (log)
    assert not ws.velocity_pillar(rows[2:], {}, False, CFG, NOW + timedelta(days=8)).stale  # read weekly
    assert ws.velocity_pillar(rows[2:], {}, False, CFG, NOW + timedelta(days=9)).stale


def test_a_platform_counts_once_for_the_cross_platform_bonus():
    video = _post("tiktok_video", "v1", NOW, 500000, "@a", 2)
    shop = {"source": "tiktok_shop", "item_key": "p1", "observed_at": NOW.isoformat(), "sold": 5000, "rank": 3}
    reel = _post("instagram_post", "r1", NOW, 500000, "@b", 2)
    assert not ws.velocity_pillar([video, shop], {}, False, CFG, NOW).details["cross_platform"]  # both TikTok
    both = ws.velocity_pillar([video, reel], {}, False, CFG, NOW)
    assert both.details["cross_platform"] and [e["source"] for e in both.evidence] == ["tiktok_video", "instagram_post"]


def test_a_linked_store_price_and_photo_are_used(radar):
    catalog = type("Catalog", (), {"retail_price": lambda self, *a, **k: None})()
    linked = _post("instagram_post", "r1", NOW, 500000, "@b", 2, price=24.0, image="https://cdn.shopify.com/p.jpg")
    cover = _post("tiktok_video", "v1", NOW, 500000, "@a", 2, price=None, image="https://tiktokcdn.com/cover.jpg")
    amazon = {"source": "amazon", "item_key": "B1", "observed_at": NOW.isoformat(), "price": 12.0, "image": ""}
    retail = ws._retail_price([amazon, cover, linked], "neck fan", catalog, ws.DEFAULTS["margin"])
    assert retail["source"] == "store_landing" and retail["price"] == 24.0 and retail["amazon_price"] == 12.0
    assert ws._search_image([cover]) == ""  # a video cover is never searched on 1688
    assert ws._search_image([cover, linked]) == "https://cdn.shopify.com/p.jpg"
