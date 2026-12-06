"""Product clustering: conservative matching, stable ids, store counting. No network."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tools.product_clusters as pc
import tools.radar_common as rc
import tools.radar_history as rh


def _iso(days_ago: float = 0) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).replace(microsecond=0).isoformat()


@pytest.fixture
def radar_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path)
    monkeypatch.setattr(rc, "load_radar_config", lambda: {"amazon": {"exclude_brands": ["ninja"]}})
    return tmp_path


def _score(a: str, b: str, pa=None, pb=None) -> float:
    return pc.match_score(pc.core_title(a), pc.core_title(b), pa, pb)


def test_core_title():
    assert pc.core_title("Accolade Sweat Short - White") == "accolade sweat short"
    assert pc.core_title("Electric Oil Dispenser Bottle for Kitchen, 500ml") == "electric oil dispenser bottle"


@pytest.mark.parametrize("a, b", [
    ("Electric Oil Dispenser Bottle", "Automatic Oil Dispenser Bottle, 500ml"),
    ("Accolade Sweat Short - White", "Accolade Sweat Short - Black"),
    ("Silicone Garlic Peeler", "Silicone Garlic Peelers (2 Pack)"),
])
def test_same_product_matches(a, b):
    assert _score(a, b) > 0


@pytest.mark.parametrize("a, b", [
    ("Manual Vegetable Chopper", "8-Cup Food Processor Vegetable Chopper Appliance"),
    ("Silicone Garlic Peeler", "Silicone Pot Lid Holder"),
    ("Christmas Pillow Covers", "Christmas Tree Skirt"),
])
def test_different_products_do_not_match(a, b):
    assert _score(a, b) == 0


def test_price_gap_blocks_match():
    assert _score("Oil Dispenser Bottle", "Oil Dispenser Bottle", 10, 29) > 0
    assert _score("Oil Dispenser Bottle", "Oil Dispenser Bottle", 10, 45) == 0


def _obs(source: str, key: str, title: str, price: float, category: str, days: float = 1) -> dict:
    return {"source": source, "item_key": key, "title": title, "price": price,
            "category": category, "observed_at": _iso(days)}


def test_update_clusters_merges_across_sources_with_stable_ids(radar_dir):
    rh.add_observations([
        _obs("amazon", "B0AAAAAAA1", "Electric Oil Dispenser Bottle, 500ml", 15.0, "home-garden", 5),
        _obs("shopify", "https://s.com/products/oil", "Automatic Oil Dispenser Bottle", 29.0, "home", 3),
        _obs("amazon", "B0BBBBBBB2", "Ninja Blender Bottle Pro", 40.0, "kitchen"),
        _obs("shopify", "https://s.com/products/hat", "Beanie", 20.0, "fashion"),
    ])
    first = pc.update_clusters()
    assert first == {"new_members": 2, "new_clusters": 1, "clusters_total": 1}
    with rh.connect() as conn:
        cluster = dict(conn.execute("SELECT * FROM clusters").fetchone())
    assert cluster["category"] == "home"  # amazon slug mapped back to the dashboard category
    assert {o["source"] for o in pc.cluster_observations(cluster["cluster_id"])} == {"amazon", "shopify"}

    rh.add_observations([_obs("amazon", "B0AAAAAAA1", "Electric Oil Dispenser Bottle, 500ml", 15.0, "home-garden", 0)])
    assert pc.update_clusters() == {"new_members": 0, "new_clusters": 0, "clusters_total": 1}
    with rh.connect() as conn:
        after = dict(conn.execute("SELECT * FROM clusters").fetchone())
    assert after["cluster_id"] == cluster["cluster_id"] and after["last_seen"] > cluster["last_seen"]


def test_social_and_ad_items_join_clusters_and_keep_their_category(radar_dir, monkeypatch):
    monkeypatch.setattr(rc, "load_radar_config", lambda: {
        "amazon": {"exclude_brands": ["snoopy"]}, "shopify": {"exclude_terms": ["mystery box"]},
    })
    rh.add_observations([
        _obs("amazon", "B0AAAAAAA1", "Electric Oil Dispenser Bottle, 500ml", 15.0, "home-garden", 5),
        _obs("tiktok_video", "7715862382739754271", "electric oil dispenser bottle", None, "kitchen", 3),
        _obs("instagram_post", "DQx1", "oil dispenser bottle", None, "kitchen", 2),
        _obs("tiktok_shop", "17293", "Pet Hair Remover Roller", 12.0, "pet", 2),
        _obs("meta_ad", "https://drop.com/products/lint", "Reusable Pet Hair Remover Roller", 24.0, "pet", 1),
        # Amazon's brand list and Shopify's terms both apply to TikTok, Instagram and Meta titles
        _obs("tiktok_video", "1", "snoopy peanuts coffee mug", None, "kitchen"),
        _obs("instagram_post", "2", "pet mystery box toys", None, "pet"),
    ])
    assert pc.update_clusters() == {"new_members": 5, "new_clusters": 2, "clusters_total": 2}
    with rh.connect() as conn:
        clusters = {r["title"]: dict(r) for r in conn.execute("SELECT * FROM clusters")}
    oil, lint = clusters["Electric Oil Dispenser Bottle, 500ml"], clusters["Pet Hair Remover Roller"]
    assert {o["source"] for o in pc.cluster_observations(oil["cluster_id"])} == {"amazon", "tiktok_video", "instagram_post"}
    assert {o["source"] for o in pc.cluster_observations(lint["cluster_id"])} == {"tiktok_shop", "meta_ad"}
    assert lint["category"] == "pet"  # written by the adapter in the dashboard's terms, not an Amazon slug


def test_same_words_far_price_get_distinct_ids(radar_dir):
    rh.add_observations([
        _obs("amazon", "B0AAAAAAA1", "Oil Dispenser Bottle", 8.0, "kitchen", 2),
        _obs("amazon", "B0BBBBBBB2", "Oil Dispenser Bottle", 90.0, "kitchen", 1),
    ])
    assert pc.update_clusters()["clusters_total"] == 2


def test_catalog_index_counts_distinct_stores(radar_dir):
    rows = [{"store": f"s{i}.com", "product_id": "1", "title": "Silicone Garlic Peeler", "seen_at": _iso()}
            for i in range(3)]
    rows.append({"store": "s0.com", "product_id": "2", "title": "Silicone Garlic Peelers", "seen_at": _iso()})
    rows.append({"store": "other.com", "product_id": "1", "title": "Silicone Pot Lid Holder", "seen_at": _iso()})
    rh.upsert_catalog(rows)
    index = pc.CatalogIndex()
    assert index.stores_selling("Silicone Garlic Peeler (Pack of 2)") == ["s0.com", "s1.com", "s2.com"]
    assert index.stores_selling("Beanie") == []


def test_unpriced_first_member_takes_the_first_known_price(radar_dir):
    rh.add_observations([
        _obs("amazon", "B0AAAAAAA1", "Oil Dispenser Bottle", None, "kitchen", 3),
        _obs("amazon", "B0BBBBBBB2", "Oil Dispenser Bottle", 10.0, "kitchen", 2),
        _obs("amazon", "B0CCCCCCC3", "Oil Dispenser Bottle", 90.0, "kitchen", 1),
    ])
    assert pc.update_clusters()["clusters_total"] == 2
