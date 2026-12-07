"""
Agent 1 end to end over every source: observations of Amazon, Shopify, TikTok Shop, TikTok and
Instagram posts and Meta ads -> clusters -> scores with paid lookups -> the product card.
Apify is faked; nothing leaves the machine.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import agents.product_research as pr
import tools.apify_adapter as aa
import tools.economics_config as ec
import tools.product_clusters as pc
import tools.radar_common as rc
import tools.radar_history as rh
import tools.scoring_data as sd
import tools.shopify_store_validator as ssv
import tools.source_1688 as s1688
import tools.winning_score as ws
from workflows.pipeline import _score_lines

NOW = datetime.now(timezone.utc).replace(microsecond=0)
BRAND_GATE = "yalnız brend mağazasında satılır"


def _at(days_ago: float) -> str:
    return (NOW - timedelta(days=days_ago)).isoformat()


def _amazon(days_ago, rank):
    return {"source": "amazon", "item_key": "B0CHOPPER1", "list_type": "bestsellers", "observed_at": _at(days_ago),
            "origin": "amazon:kitchen:bestsellers", "category": "kitchen", "rank": rank, "reviews": 160, "price": 26.0,
            "title": "Manual Vegetable Chopper", "url": "https://www.amazon.com/dp/B0CHOPPER1", "image": "https://img/amz.jpg"}


def _post(source, key, title, views, creator, posted_days_ago, days_ago=0, **extra):
    return {"source": source, "item_key": key, "observed_at": _at(days_ago), "category": "kitchen", "title": title,
            "views": views, "origin": creator, "posted_at": _at(posted_days_ago), "url": f"https://social/{key}", **extra}


def _shop(store, title, days_ago):
    url = f"https://{store}/products/{title.split()[-1].lower()}"
    return {"source": "shopify", "item_key": url, "observed_at": _at(days_ago), "origin": store, "category": "home",
            "best_rank": 3, "available": 1, "title": title, "url": url, "price": 35.0}


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path)
    monkeypatch.setattr(ec, "ECONOMICS_PATH", tmp_path / "no_economics.json")
    monkeypatch.setattr(rc, "load_radar_config", lambda: {"scoring": {"ads": {"enabled": True, "weight": 0.15}}})
    monkeypatch.setattr(sd, "count_users_shown", lambda titles: {t: 0 for t in titles})
    monkeypatch.setattr(sd.time, "sleep", lambda s: None)
    monkeypatch.setattr(s1688, "_fx_cny_per_usd", lambda: 7.0)
    runs = []

    def fake_run(actor, run_input, **kw):
        runs.append((kw["purpose"], run_input))
        if kw["purpose"] == "trends":
            series = [{"time": str(i), "value": [10 + i]} for i in range(60)]
            return [{"searchTerm": t, "interestOverTime_timelineData": series} for t in run_input["searchTerms"]]
        if kw["purpose"] == "1688":
            return [{"type": "imageResult", "status": "OK", "results": [
                {"offerId": str(i), "priceYuan": p, "moq": 2, "title": "切菜器"} for i, p in enumerate((14, 21, 28))]}]
        return []  # the Meta Ad Library check: no other ads for the keyword

    monkeypatch.setattr(aa, "run_actor", fake_run)

    # a dropship store the Meta discovery found and the validator kept
    ssv._save({"stores": {"found-drop.com": {"category": "home", "last_ad_seen": _at(1)}}, "rejected": {}})
    rh.add_observations([
        # the chopper: Amazon best seller, TikTok Shop best seller, two viral posts, an advertised store page
        _amazon(7, 25), _amazon(0, 8),
        {"source": "tiktok_shop", "item_key": "1729", "list_type": "top_7d", "observed_at": _at(1), "category": "kitchen",
         "origin": "Swift Birch", "rank": 4, "price": 19.99, "sold": 4210, "pct_change": 120,
         "title": "Manual Vegetable Chopper", "posted_at": _at(40), "url": "https://shop.tiktok.com/us/pdp/1729"},
        _post("tiktok_video", "v1", "manual vegetable chopper", 1_200_000, "@cook", 3),
        _post("instagram_post", "r1", "manual vegetable chopper", 90_000, "@home", 5),
        {"source": "meta_ad", "item_key": "https://drop.com/products/chopper", "observed_at": _at(0), "category": "kitchen",
         "origin": "drop.com", "title": "Manual Vegetable Chopper", "price": 29.99, "views": 4, "posted_at": _at(45),
         "url": "https://drop.com/products/chopper", "image": "https://cdn.shopify.com/chopper.jpg"},
        # only on TikTok: attention without a price
        _post("tiktok_video", "v2", "meatball maker mold", 1_700_000, "@a", 4),
        _post("tiktok_video", "v3", "meatball maker mold", 400_000, "@b", 9),
        # Shopify only: a brand's own shop, a discovered dropship store, a brand shop that also goes viral
        _shop("brand.com", "Linen Shower Curtain", 7), _shop("brand.com", "Linen Shower Curtain", 0),
        _shop("found-drop.com", "Electric Lint Remover", 7), _shop("found-drop.com", "Electric Lint Remover", 0),
        _shop("brand2.com", "Bamboo Bath Mat", 7), _shop("brand2.com", "Bamboo Bath Mat", 0),
        _post("instagram_post", "r2", "bamboo bath mat", 250_000, "@spa", 2),
    ])
    pc.update_clusters()
    with rh.connect() as conn:
        ids = {r["core_title"]: r["cluster_id"] for r in conn.execute("SELECT cluster_id, core_title FROM clusters")}
    return {"runs": runs, "ids": {k: ids[pc.core_title(k)] for k in (
        "Manual Vegetable Chopper", "meatball maker mold", "Linen Shower Curtain", "Electric Lint Remover", "Bamboo Bath Mat",
    )}}


def test_every_source_joins_one_cluster_and_reaches_the_card(world):
    chopper = world["ids"]["Manual Vegetable Chopper"]
    assert {o["source"] for o in pc.cluster_observations(chopper)} == {
        "amazon", "tiktok_shop", "tiktok_video", "instagram_post", "meta_ad"}

    out = ws.score_clusters(list(world["ids"].values()), enrich=True, now=NOW)
    r = out[chopper]
    velocity, margin = r["pillars"]["velocity"], r["pillars"]["margin"]
    assert velocity.details["cross_platform"] and r["unfetched"] == []
    assert [e["source"] for e in velocity.evidence] == ["amazon", "tiktok_shop", "tiktok_video", "instagram_post", "meta_ad"]
    # the advertised store's own price is the retail price; 1688 searches the Amazon photo first
    assert margin.details["retail_source"] == "store_landing" and margin.details["retail_price_usd"] == 29.99
    assert [i["imageUrls"] for p, i in world["runs"] if p == "1688"] == [["https://img/amz.jpg"]]

    product = pr._score_fields(r)
    assert [b["label"] for b in product["source_badges"]] == ["Amazon", "TikTok Shop", "TikTok", "Instagram", "Meta"]
    lines = _score_lines(product)
    assert "🧭 Mənbələr: Amazon · TikTok Shop · TikTok · Instagram · Meta" in lines
    assert any("satış qiyməti reklam/post linkindəki mağazadan" in line for line in lines)
    assert "🔗 tiktok_video: https://social/v1" in lines


def test_a_product_seen_only_in_posts_costs_nothing_and_is_not_offered(world):
    meatball = world["ids"]["meatball maker mold"]
    out = ws.score_clusters(list(world["ids"].values()), enrich=True, now=NOW)
    r = out[meatball]
    assert r["pillars"]["velocity"].available and r["pillars"]["margin"].details.get("missing") == "retail"
    assert r["unfetched"] == []  # nothing left to buy for it
    # no paid lookup for it: no 1688 photo, no trend keyword, no Meta keyword
    terms = [t for p, i in world["runs"] if p == "trends" for t in i["searchTerms"]]
    meta = [str(i) for p, i in world["runs"] if p == "meta_ads_check"]
    assert terms and meta  # the lookups did run, for the products with a margin
    assert r["query"] not in terms and not any(r["query"] in m for m in meta)
    assert all("meatball" not in str(i).lower() for p, i in world["runs"])
    assert r["quality_reasons"] == ["satış qiyməti tapılmadı"]  # so Agent 1 does not offer it


def test_social_proof_moves_a_product_up_without_changing_its_score(world):
    ids = world["ids"]
    out = ws.score_clusters([ids["Manual Vegetable Chopper"], ids["Linen Shower Curtain"]], now=NOW)
    chopper, curtain = out[ids["Manual Vegetable Chopper"]], out[ids["Linen Shower Curtain"]]
    assert chopper["social_proof"] and not curtain["social_proof"]
    plain = ws.final_score(chopper["pillars"], ws.load_scoring_config())
    assert chopper["final"] == plain["final"]  # the score shown stays the pillars' own
    assert chopper["rank_key"] == round(plain["rank_key"] + ws.DEFAULTS["final"]["social_proof_bonus"], 1)
    assert curtain["rank_key"] == ws.final_score(curtain["pillars"], ws.load_scoring_config())["rank_key"]


def test_brand_gate_spares_discovered_stores_and_products_seen_elsewhere(world):
    ids = world["ids"]
    out = ws.score_clusters([ids["Linen Shower Curtain"], ids["Electric Lint Remover"], ids["Bamboo Bath Mat"]], now=NOW)
    assert BRAND_GATE in out[ids["Linen Shower Curtain"]]["reject_reasons"]
    assert BRAND_GATE not in out[ids["Electric Lint Remover"]]["reject_reasons"]  # found in the Meta Ad Library
    assert BRAND_GATE not in out[ids["Bamboo Bath Mat"]]["reject_reasons"]  # also viral on Instagram
