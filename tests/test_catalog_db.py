"""tools/catalog/db.py: products, history, stores, state, runs, maintenance. A temporary database
(``conftest.catalog_dir``), no network."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from tools.catalog import db

NOW = datetime(2026, 12, 7, 12, tzinfo=timezone.utc)


def _at(day: int, month: int = 12) -> str:
    return f"2026-{month:02d}-{day:02d}T08:00:00+00:00"


def _search(query: str) -> list:
    with db.read() as conn:
        return [r["item_key"] for r in conn.execute(
            "SELECT p.item_key FROM products_fts f JOIN products p ON p.id = f.rowid "
            "WHERE products_fts MATCH ? ORDER BY p.item_key", (query,))]


# ──────────────────────────── PRODUCTS ───────────────────────────────────────

def test_upsert_counts_new_and_updated_and_keeps_what_a_record_leaves_out():
    res = db.upsert_products([
        {"source": "Shopify", "item_key": "shop.com/1", "store": "Shop.com", "title": " Kitchen Garlic Peeler ",
         "price": "9.99", "compare_at": 19.99, "image": "https://img/1.jpg", "url": "https://shop.com/products/a",
         "category": "Kitchen", "currency": "usd"},
        {"source": "shopify", "item_key": "shop.com/2", "title": "Slow Feeder Dog Bowl"},
        {"source": "shopify", "item_key": "shop.com/3", "title": "  "},  # no title: skipped
        {"source": "", "item_key": "x", "title": "No source"},
    ], seen_at=_at(1))
    assert res == {"items": 2, "new": 2, "updated": 0, "metric_rows": 1}  # history: only the one with a price

    p = db.get_product("shopify", "shop.com/1")
    assert (p["title"], p["store"], p["category"], p["currency"], p["price"], p["public"]) == (
        "Kitchen Garlic Peeler", "shop.com", "kitchen", "USD", 9.99, 1)
    assert p["core_sig"] == db.core_sig("Kitchen Garlic Peeler") and p["core_sig"]

    # a later record without the optional fields keeps them; seen times only widen
    res = db.upsert_products([{"source": "shopify", "item_key": "shop.com/1", "title": "Kitchen Garlic Peeler",
                               "image": "", "url": None, "first_seen": _at(20, 11)}], seen_at=_at(3))
    assert res == {"items": 1, "new": 0, "updated": 1, "metric_rows": 0}
    p = db.get_product("shopify", "shop.com/1")
    assert (p["price"], p["compare_at"], p["image"], p["url"]) == (
        9.99, 19.99, "https://img/1.jpg", "https://shop.com/products/a")
    assert (p["first_seen"], p["last_seen"]) == (_at(20, 11), _at(3))
    db.upsert_products([{"source": "shopify", "item_key": "shop.com/1", "title": "Kitchen Garlic Peeler"}],
                       seen_at=_at(2))
    assert db.get_product("shopify", "shop.com/1")["last_seen"] == _at(3)  # an older record does not move it back

    # a new price without a compare-at price ends the sale
    db.upsert_products([{"source": "shopify", "item_key": "shop.com/1", "title": "Kitchen Garlic Peeler",
                         "price": 8.5}], seen_at=_at(4))
    p = db.get_product("shopify", "shop.com/1")
    assert (p["price"], p["compare_at"]) == (8.5, None)


def test_history_rows_only_when_a_number_or_the_price_changes():
    def seen(day, price, rank, reviews=None):
        return db.upsert_products([{
            "source": "amazon", "item_key": "B0AAAAAAA1", "title": "Garlic Peeler Tube", "price": price,
            "metrics": {"rank": rank, "reviews": reviews},
        }], seen_at=_at(day))["metric_rows"]

    assert seen(1, 9.0, 5) == 1
    assert seen(2, 9.0, 5) == 0  # nothing changed
    assert seen(3, 9.0, 3) == 1  # the rank moved
    assert seen(4, 8.5, 3) == 1  # the price moved
    assert seen(5, None, 3, reviews=40) == 1  # no price keeps the stored one; the reviews moved
    assert seen(5, None, 2, reviews=40) == 1  # the same day again: its row is rewritten

    p = db.get_product("amazon", "B0AAAAAAA1")
    assert (p["public"], p["rank"], p["reviews"], p["price"], p["metrics_at"]) == (0, 2, 40, 8.5, _at(5))
    history = db.product_history(p["id"])
    assert [h["day"] for h in history] == ["2026-12-01", "2026-12-03", "2026-12-04", "2026-12-05"]
    assert (history[0]["rank"], history[0]["price"]) == (5, 9.0)
    assert (history[-1]["rank"], history[-1]["reviews"], history[-1]["price"]) == (2, 40, 8.5)


def test_a_record_without_metrics_keeps_the_stored_numbers():
    db.upsert_products([{"source": "shopify", "item_key": "a.com/1", "title": "Garlic Press",
                         "metrics": {"rank": 4}}], seen_at=_at(1))
    assert db.upsert_products([{"source": "shopify", "item_key": "a.com/1", "title": "Garlic Press"}],
                              seen_at=_at(2))["metric_rows"] == 0
    assert db.get_product("shopify", "a.com/1")["rank"] == 4


def test_update_metrics_sets_some_numbers_and_skips_unknown_products():
    db.upsert_products([{"source": "tiktok", "item_key": "17", "title": "Slow Feeder Dog Bowl",
                         "metrics": {"rank": 2, "sold_7d": 900, "rating": 4.6}}], seen_at=_at(1))
    rows = db.update_metrics(
        "TikTok", {"17": {"rank": None, "sold_7d": None, "bogus": 1}, "404": {"rank": 1}}, seen_at=_at(8))
    assert rows == 1
    p = db.get_product("tiktok", "17")
    assert (p["rank"], p["sold_7d"], p["rating"], p["public"]) == (None, None, 4.6, 0)
    assert db.get_product("tiktok", "404") is None
    assert db.update_metrics("tiktok", {"17": {"bogus": 1}}) == 0
    assert db.keys_with("tiktok", "rank") == []
    assert db.keys_with("tiktok", "rating") == ["17"]
    with pytest.raises(ValueError):
        db.keys_with("tiktok", "title")


def test_keys_with_narrows_to_a_store_and_a_category():
    db.upsert_products([
        {"source": "shopify", "item_key": "a.com/1", "store": "a.com", "title": "Garlic Press", "category": "kitchen",
         "metrics": {"rank": 1}},
        {"source": "shopify", "item_key": "a.com/2", "store": "a.com", "title": "Dog Bowl", "category": "pet",
         "metrics": {"rank": 2}},
        {"source": "shopify", "item_key": "b.com/1", "store": "b.com", "title": "Garlic Press", "category": "kitchen",
         "metrics": {"rank": 1}},
    ])
    assert sorted(db.keys_with("shopify", "rank", store="A.com")) == ["a.com/1", "a.com/2"]
    assert sorted(db.keys_with("shopify", "rank", category="kitchen")) == ["a.com/1", "b.com/1"]
    assert db.keys_with("shopify", "rank", store="a.com", category="pet") == ["a.com/2"]


def test_public_follows_the_source_unless_a_record_says():
    db.upsert_products([
        {"source": "shopify", "item_key": "a.com/1", "title": "Garlic Press"},
        {"source": "cj", "item_key": "cj1", "title": "Garlic Press"},
        {"source": "aliexpress", "item_key": "ae1", "title": "Garlic Press"},
        {"source": "amazon", "item_key": "B01", "title": "Garlic Press"},
        {"source": "tiktok", "item_key": "t1", "title": "Garlic Press"},
        {"source": "keepa", "item_key": "B02", "title": "Garlic Press"},
        {"source": "shopify", "item_key": "a.com/2", "title": "Garlic Press", "public": 0},
    ])
    with db.read() as conn:
        public = {(r["source"], r["item_key"]): r["public"] for r in conn.execute("SELECT * FROM products")}
    assert public == {
        ("shopify", "a.com/1"): 1, ("cj", "cj1"): 1, ("aliexpress", "ae1"): 1, ("amazon", "B01"): 0,
        ("tiktok", "t1"): 0, ("keepa", "B02"): 0, ("shopify", "a.com/2"): 0,
    }


def test_core_signature_ignores_word_order_and_needs_two_words():
    assert db.core_sig("Silicone Garlic Peeler, 2 Pack") == db.core_sig("garlic peelers silicone")
    assert db.core_sig("Garlic Peeler") != db.core_sig("Garlic Press")
    assert db.core_sig("Peeler") is None


def test_full_text_search_follows_the_title():
    db.upsert_products([
        {"source": "shopify", "item_key": "a.com/1", "title": "Silicone Garlic Peeler", "vendor": "Chefly"},
        {"source": "shopify", "item_key": "a.com/2", "title": "Pet Hair Remover", "product_type": "Grooming"},
    ])
    assert _search("peelers") == ["a.com/1"]  # porter stemming
    assert _search("chefly") == ["a.com/1"]
    assert _search("grooming") == ["a.com/2"]

    db.upsert_products([{"source": "shopify", "item_key": "a.com/1", "title": "Stainless Garlic Press"}])
    assert _search("peeler") == []
    assert _search("press") == ["a.com/1"]
    assert _search("chefly") == ["a.com/1"]  # the vendor was kept
    with db.read() as conn:  # the index agrees with the table
        conn.execute("INSERT INTO products_fts (products_fts, rank) VALUES ('integrity-check', 1)")


# ──────────────────────────── STORES ─────────────────────────────────────────

def test_stores_keep_their_data_and_come_due_by_priority():
    now = "2026-12-07T00:00:00+00:00"
    assert db.add_stores([
        {"domain": "A.com", "category": "kitchen", "discovered_via": "tranco"},
        {"domain": "b.com", "priority": 5},
        {"domain": "c.com", "next_crawl": "2026-12-10T00:00:00+00:00"},
        {"domain": "d.com"},
        {"domain": " "},
    ], now=now) == 4
    assert db.add_stores([{"domain": "a.com", "category": "pet", "currency": "USD", "status": "radar",
                           "discovered_via": "radar"}], now=now) == 0
    a = db.get_store("a.com")
    assert (a["category"], a["currency"], a["status"], a["discovered_via"], a["first_seen"]) == (
        "kitchen", "USD", "new", "tranco", now)

    db.update_store("A.com", status="active", products=120, info={"country": "US"},
                    next_crawl="2026-12-06T00:00:00+00:00")
    a = db.get_store("a.com")
    assert (a["status"], a["products"], a["info"]) == ("active", 120, {"country": "US"})
    with pytest.raises(ValueError):
        db.update_store("a.com", bogus=1)

    # highest priority first, then never read, then the longest waiting; c.com is not due yet
    assert [s["domain"] for s in db.due_stores(["new", "active"], 10, now=now)] == ["b.com", "d.com", "a.com"]
    later = "2026-12-11T00:00:00+00:00"
    assert [s["domain"] for s in db.due_stores(["new"], 3, now=later)] == ["b.com", "d.com", "c.com"]
    assert [s["domain"] for s in db.due_stores(["new"], 1, now=later)] == ["b.com"]
    assert db.due_stores(["new"], 0, now=now) == [] and db.due_stores([], 5, now=now) == []

    db.update_store("radar-shop.com", status="radar")  # an unknown store is added
    assert db.get_store("radar-shop.com")["status"] == "radar"
    assert db.store_domains(["radar"]) == {"radar-shop.com"}
    assert db.store_domains() == {"a.com", "b.com", "c.com", "d.com", "radar-shop.com"}


# ──────────────────────────── STATE, RUNS, MAINTENANCE ───────────────────────

def test_state_and_runs():
    assert db.get_state("shopify", "cursor", 0) == 0
    db.set_state("shopify", "cursor", {"offset": 5000})
    db.set_state("shopify", "cursor", {"offset": 7000})
    assert db.get_state("shopify", "cursor") == {"offset": 7000}

    run = db.start_run("shopify", note="test")
    db.finish_run(run, items=10, new=4, updated=6, requests=12, cost_usd=0.01234, errors=["x.com: timeout"])
    db.finish_run(db.start_run("tiktok"), items=1, errors=[])
    last = db.last_runs(source="shopify")[0]
    assert (last["items"], last["new_items"], last["updated_items"], last["requests"], last["cost_usd"],
            last["note"]) == (10, 4, 6, 12, 0.0123, "test")
    assert json.loads(last["errors"]) == ["x.com: timeout"] and last["finished_at"]
    assert db.last_runs(source="tiktok")[0]["errors"] is None
    assert [r["source"] for r in db.last_runs()] == ["tiktok", "shopify"]


def test_stale_products_leave_the_catalogue_and_are_deleted_later():
    for key, day, month in (("old", 1, 5), ("quiet", 1, 9), ("fresh", 6, 12)):
        db.upsert_products([{"source": "shopify", "item_key": f"a.com/{key}", "title": f"Garlic Peeler {key}",
                             "price": 9.0}], seen_at=_at(day, month))
    assert db.deactivate_stale(60, now=NOW) == 2
    assert db.deactivate_stale(60, now=NOW) == 0
    assert db.prune(180, now=NOW) == {"products": 1, "metric_rows": 1}
    assert db.get_product("shopify", "a.com/old") is None
    assert _search("old") == []
    assert db.get_product("shopify", "a.com/quiet")["active"] == 0

    db.upsert_products([{"source": "shopify", "item_key": "a.com/quiet", "title": "Garlic Peeler quiet"}],
                       seen_at=_at(7))
    assert db.get_product("shopify", "a.com/quiet")["active"] == 1  # seen again: back in the catalogue


def test_stats_counts_sources_categories_stores_and_runs():
    db.upsert_products([
        {"source": "shopify", "item_key": "a.com/1", "title": "Garlic Peeler", "category": "kitchen", "price": 9},
        {"source": "shopify", "item_key": "a.com/2", "title": "Dog Bowl", "category": "pet"},
        {"source": "amazon", "item_key": "B01", "title": "Garlic Press", "category": "kitchen"},
    ], seen_at="2026-12-07T06:00:00+00:00")
    db.upsert_products([{"source": "shopify", "item_key": "a.com/3", "title": "Old Thing"}], seen_at=_at(1, 11))
    db.add_stores([{"domain": "a.com", "kind": "dropship", "products": 3}, {"domain": "b.com"}])
    db.finish_run(db.start_run("shopify"), items=3, new=3)

    s = db.stats(now=NOW)
    assert (s["products"], s["public"], s["metric_rows"]) == (4, 3, 1)
    by_source = {r["source"]: r for r in s["sources"]}
    assert (by_source["shopify"]["total"], by_source["shopify"]["public"], by_source["shopify"]["new_24h"]) == (3, 3, 2)
    assert (by_source["amazon"]["public"], by_source["amazon"]["new_24h"]) == (0, 1)
    assert {r["category"]: r["products"] for r in s["categories"]} == {"kitchen": 2, "pet": 1, "": 1}
    assert {(r["kind"], r["stores"], r["products"]) for r in s["stores"]} == {("dropship", 1, 3), ("unknown", 1, 0)}
    assert [r["source"] for r in s["last_runs"]] == ["shopify"]

    from tools.catalog import stats as stats_cli

    text = stats_cli.render(s)
    assert "Məhsul: 4" in text and "shopify" in text and "kitchen" in text
