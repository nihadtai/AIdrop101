"""tools/catalog/feed.py and tools/catalog/importer.py: the radar's scans and history into the
product catalogue. Temporary radar and catalogue databases, no network."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

import tools.amazon_tracker as at
import tools.apify_adapter as aa
import tools.radar_common as rc
import tools.radar_history as rh
import tools.shopify_tracker as st
import tools.tiktok_shop_tracker as tts
from tools.catalog import db, feed, importer

AT = "2026-12-07T08:00:00+00:00"


def _at(day: int) -> str:
    return f"2026-12-{day:02d}T08:00:00+00:00"


def _shop_product(pid, title, price=12.5, compare="20.00", handle=None):
    """A product as ``shopify_tracker._normalise_product`` gives it."""
    return {
        "id": str(pid), "title": title, "handle": handle or f"p{pid}", "vendor": "Chefly", "product_type": "Kitchen",
        "published_at": "2026-11-01T00:00:00Z", "price": price,
        "compare_at_price": float(compare) if compare else None, "available": True,
        "image": f"https://cdn.shop/{pid}.jpg", "url": f"https://shop.com/products/{handle or f'p{pid}'}",
    }


def _amazon_items(n, start=1):
    return [{"asin": f"B0{i:08d}", "rank": i, "title": f"Kitchen Gadget {i}", "price": 10.0 + i, "rating": 4.5,
             "reviews": 100 + i, "image": "", "url": f"https://www.amazon.com/dp/B0{i:08d}"}
            for i in range(start, start + n)]


def _tiktok(pid, rank, category="pet", sold=500):
    return {"source": "tiktok_shop", "item_key": pid, "list_type": "top_7d", "observed_at": AT, "origin": "Yipetor",
            "category": category, "rank": rank, "price": 12.0, "compare_at": 20.0, "reviews": 50, "rating": 4.7,
            "title": f"Slow Feeder Dog Bowl {pid}", "image": "https://img/t.jpeg", "url": f"https://tiktok/{pid}",
            "sold": sold, "posted_at": "2026-10-01T00:00:00+00:00"}


# ──────────────────────────── RECORDS ────────────────────────────────────────

def test_store_names_are_the_validators():
    assert feed.store_domain("https://www.Shop.COM/products/x") == "shop.com"
    assert feed.store_domain("Brand-Shop.com") == "brand-shop.com"


def test_shopify_records_take_places_only_when_the_order_was_read():
    products = [_shop_product(11, "Kitchen Garlic Peeler"), _shop_product(12, "Slow Feeder Dog Bowl", compare=None),
                {"id": "13", "title": " "}, {"id": "", "title": "No id"}]
    recs = feed.shopify_records("www.Shop.COM", products, currency="USD", ranks={"11": 1})
    assert [r["item_key"] for r in recs] == ["shop.com/11", "shop.com/12"]
    assert [r["metrics"] for r in recs] == [{"rank": 1}, {"rank": None}]
    assert [r["category"] for r in recs] == ["kitchen", "pet"]  # guessed from the title
    assert (recs[0]["compare_at"], recs[0]["url"], recs[0]["vendor"], recs[0]["currency"]) == (
        20.0, "https://shop.com/products/p11", "Chefly", "USD")
    assert all("metrics" not in r for r in feed.shopify_records("shop.com", products, category="home"))
    assert {r["category"] for r in feed.shopify_records("shop.com", products, category="home")} == {"home"}


def test_a_radar_store_scan_keeps_places_current():
    products = [_shop_product(1, "Kitchen Garlic Peeler"), _shop_product(2, "Garlic Press Tool")]
    res = feed.record_shopify_store("www.Shop.com", "general", products, {"1": 1, "2": 2}, _at(1), dropship=True)
    assert (res["items"], res["new"]) == (2, 2)
    p1 = db.get_product("shopify", "shop.com/1")
    assert (p1["rank"], p1["store"], p1["category"], p1["public"], p1["image"]) == (
        1, "shop.com", "kitchen", 1, "https://cdn.shop/1.jpg")
    store = db.get_store("shop.com")
    assert (store["status"], store["kind"], store["products"], store["last_crawl"]) == ("radar", "dropship", 2, _at(1))

    # a scan without the best-selling order keeps the places
    feed.record_shopify_store("shop.com", "kitchen", products, None, _at(2), dropship=True)
    assert db.get_product("shopify", "shop.com/1")["rank"] == 1

    # product 2 leaves the list, product 1 moves; product 3 is on it, product 4 beyond the pages read
    db.upsert_products([{"source": "shopify", "item_key": "shop.com/4", "store": "shop.com", "title": "Herb Stripper",
                         "metrics": {"rank": 9}}], seen_at=_at(2))
    res = feed.record_shopify_store("shop.com", "kitchen", products + [_shop_product(3, "Oil Sprayer")],
                                    {"3": 1, "1": 2}, _at(3), dropship=False)
    ranks = {k: db.get_product("shopify", f"shop.com/{k}")["rank"] for k in (1, 2, 3, 4)}
    assert ranks == {1: 2, 2: None, 3: 1, 4: None}
    assert res["ranks_outside"] == 1
    assert db.get_store("shop.com")["kind"] == "brand"


def test_amazon_lists_hold_places_only_on_best_sellers():
    feed.record_amazon_list("kitchen", "bestsellers", _amazon_items(20), _at(1))
    feed.record_amazon_list("kitchen", "new-releases", [{**_amazon_items(1, start=50)[0], "rank": 3}], _at(1))
    first = db.get_product("amazon", "B000000001")
    assert (first["rank"], first["reviews"], first["public"]) == (1, 101, 0)
    assert first["category"] == at.amazon_category_for_slug("kitchen")
    assert db.get_product("amazon", "B000000050")["rank"] is None  # a New Releases place is not a rank

    res = feed.record_amazon_list("kitchen", "bestsellers", _amazon_items(20, start=2), _at(2))
    assert res["left_list"] == 1
    gone = db.get_product("amazon", "B000000001")
    assert (gone["rank"], gone["reviews"]) == (None, 101)  # it left the list and keeps its reviews

    # a list read in part takes no place away
    res = feed.record_amazon_list("kitchen", "bestsellers", _amazon_items(5, start=10), _at(3))
    assert res["left_list"] == 0 and db.get_product("amazon", "B000000002")["rank"] == 2


def test_two_amazon_lists_of_one_category_keep_their_own_places():
    feed.record_amazon_list("slug-a", "bestsellers", _amazon_items(20), _at(1))
    feed.record_amazon_list("slug-b", "bestsellers", _amazon_items(20, start=101), _at(1))
    with db.connect() as conn:
        conn.execute("UPDATE products SET category = 'fitness'")  # both lists in one radar category
    feed.record_amazon_list("slug-a", "bestsellers", _amazon_items(20), _at(2))
    assert db.get_product("amazon", "B000000101")["rank"] == 101  # slug-b's products keep theirs

    # a product on both lists keeps its place while one of them still holds it
    both = _amazon_items(20, start=101)[:19] + _amazon_items(1, start=5)
    feed.record_amazon_list("slug-b", "bestsellers", both, _at(3))
    feed.record_amazon_list("slug-a", "bestsellers", _amazon_items(20, start=200), _at(4))
    assert db.get_product("amazon", "B000000005")["rank"] == 5
    assert db.get_product("amazon", "B000000006")["rank"] is None


def test_tiktok_top_lists_are_internal_and_clear_products_that_left():
    res = feed.record_tiktok_shop([_tiktok("1", 1), _tiktok("2", 2), _tiktok("3", 1, category="kitchen"),
                                   {"source": "amazon", "item_key": "x"}], _at(1))
    assert res["items"] == 3
    p = db.get_product("tiktok", "1")
    assert (p["public"], p["rank"], p["sold_7d"], p["store"], p["published_at"], p["compare_at"]) == (
        0, 1, 500, "yipetor", "2026-10-01T00:00:00+00:00", 20.0)

    res = feed.record_tiktok_shop([_tiktok("2", 1, sold=900)], _at(8))
    assert res["left_list"] == 1
    gone = db.get_product("tiktok", "1")
    assert (gone["rank"], gone["sold_7d"], gone["rating"]) == (None, None, 4.7)
    assert (db.get_product("tiktok", "2")["rank"], db.get_product("tiktok", "2")["sold_7d"]) == (1, 900)
    assert db.get_product("tiktok", "3")["rank"] == 1  # its category's list was not read this time
    assert len(db.product_history(gone["id"])) == 2


def test_the_feed_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(feed, "enabled", lambda: False)
    assert feed.record_shopify_store("a.com", "kitchen", [_shop_product(1, "Garlic Peeler")], None, AT,
                                     dropship=False) == {}
    assert feed.record_amazon_list("kitchen", "bestsellers", _amazon_items(3), AT) == {}
    assert feed.record_tiktok_shop([_tiktok("1", 1)], AT) == {}
    assert db.stats()["products"] == 0


def test_the_config_file_switches_the_feed(tmp_path, monkeypatch):
    from tools.catalog import settings

    path = tmp_path / "catalog_sources.json"
    monkeypatch.setattr(settings, "CONFIG_PATH", path)
    assert feed.enabled()  # no file: the defaults
    path.write_text(json.dumps({"_comment": "x", "feed": {"enabled": False, "_note": "y"}}), encoding="utf-8")
    assert not feed.enabled()
    assert settings.section("feed") == {"enabled": False}
    assert settings.section("shopify") == settings.DEFAULTS["shopify"]  # the defaults stay under the file's values
    path.write_text("{broken", encoding="utf-8")
    assert feed.enabled()


def test_the_projects_config_file_reads():
    from tools.catalog import settings

    raw = json.loads(settings.CONFIG_PATH.read_text(encoding="utf-8"))
    cfg = settings.load()
    for name, values in raw.items():
        if not name.startswith("_"):
            assert name in settings.DEFAULTS, name
            assert set(values) - set(settings.DEFAULTS[name]) <= {k for k in values if k.startswith("_")}, name
    assert cfg["feed"]["enabled"] is True


def test_a_failing_catalogue_never_breaks_a_scan(monkeypatch):
    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(feed.db, "upsert_products", broken)
    res = feed.record_shopify_store("a.com", "kitchen", [_shop_product(1, "Garlic Peeler")], None, AT, dropship=False)
    assert res["error"] == "OperationalError: disk I/O error"
    assert "error" in feed.record_amazon_list("kitchen", "bestsellers", _amazon_items(3), AT)
    assert "error" in feed.record_tiktok_shop([_tiktok("1", 1)], AT)


# ──────────────────────────── THE TRACKERS ───────────────────────────────────

@pytest.fixture
def radar(tmp_path, monkeypatch):
    cfg = {"shopify": {
        "stores": ["www.Brand-Shop.com", "drop-shop.com"],
        "categories": {"kitchen": ["www.Brand-Shop.com"], "pet": ["drop-shop.com"]},
        "dropship_stores": ["Drop-Shop.com", "manual-drop.com"],
    }}
    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path / "radar")
    monkeypatch.setattr(rc, "load_radar_config", lambda: cfg)
    monkeypatch.setattr(st, "load_radar_config", lambda: cfg)
    return cfg


def test_a_shopify_scan_feeds_the_catalogue(radar, monkeypatch):
    def fake_fetch(domain, http, cfg):
        dropship = domain == "drop-shop.com"
        products = [_shop_product(1, "Kitchen Garlic Peeler"), _shop_product(2, "Slow Feeder Dog Bowl")]
        return {"domain": domain, "ok": True, "status": 200, "products": products, "error": None,
                "best_selling_ids": ["2", "1"] if dropship else [], "best_selling_status": 200 if dropship else None}

    monkeypatch.setattr(st, "fetch_store", fake_fetch)
    monkeypatch.setattr(st, "write_report", lambda source, report: Path("x"))
    st.run_scan(category="all")

    brand, drop = db.get_store("brand-shop.com"), db.get_store("drop-shop.com")
    assert (brand["status"], brand["kind"], brand["category"]) == ("radar", "brand", "kitchen")
    assert (drop["status"], drop["kind"], drop["category"]) == ("radar", "dropship", "pet")
    assert db.get_product("shopify", "brand-shop.com/1")["rank"] is None  # the order was not read there
    assert db.get_product("shopify", "drop-shop.com/2")["rank"] == 1
    assert db.get_product("shopify", "drop-shop.com/1")["category"] == "pet"  # the store's category
    assert db.stats()["products"] == 4


def test_an_amazon_scan_feeds_the_catalogue(radar, monkeypatch):
    monkeypatch.setattr(at, "load_radar_config", lambda: {})
    monkeypatch.setattr(at.amazon_movers, "is_available", lambda: False)

    def fetch(category, list_type, http, marketplace="https://www.amazon.com"):
        return {"ok": True, "error": None, "items": [{
            "asin": "B0AAAAAAA1", "rank": 4, "title": "Garlic Peeler Tube", "price": 9.0,
            "rating": 4.5, "reviews": 10, "pct_change": None, "image": "", "url": "u",
        }]}

    monkeypatch.setattr(at, "fetch_category_list", fetch)
    at.run_scan(categories=["kitchen"])
    p = db.get_product("amazon", "B0AAAAAAA1")
    assert (p["rank"], p["reviews"], p["price"], p["public"]) == (4, 10, 9.0, 0)


def test_a_tiktok_shop_run_feeds_the_catalogue(tmp_path, monkeypatch):
    fixture = Path(__file__).parent / "fixtures" / "apify" / "lergassy_tiktok-shop-top-products-scraper.json"
    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path / "radar")
    monkeypatch.setattr(rc, "load_radar_config", lambda: {"tiktok": {"shop": {"categories": {
        "kitchen": ["Kitchenware"], "pet": ["Pet Supplies"]}}}})
    monkeypatch.setattr(aa, "get_token", lambda: "tok")
    monkeypatch.setattr(aa, "run_actor", lambda actor, run_input, **kw: json.loads(fixture.read_text(encoding="utf-8")))
    assert tts.run(force=True)["ran"]

    p = db.get_product("tiktok", "1732899237776757142")
    assert (p["public"], p["rank"], p["sold_7d"], p["category"]) == (0, 1, 15441, "pet")
    assert db.stats()["public"] == 0


# ──────────────────────────── THE IMPORTER ───────────────────────────────────

def _radar_history():
    rh.upsert_catalog([
        {"store": "www.Brand-Shop.com", "product_id": "1", "title": "Kitchen Garlic Peeler", "price": 12.5,
         "category": "kitchen", "published_at": "2026-10-01T00:00:00+00:00", "seen_at": _at(1)},
        {"store": "www.Brand-Shop.com", "product_id": "2", "title": "Oil Sprayer Bottle", "price": 15.0,
         "category": "kitchen", "published_at": None, "seen_at": _at(3)},
    ])
    rh.add_observations([
        {"source": "shopify", "item_key": "https://brand-shop.com/products/old", "observed_at": _at(1),
         "origin": "www.Brand-Shop.com", "title": "Kitchen Garlic Peeler", "price": 12.5,
         "url": "https://brand-shop.com/products/old", "image": "https://img/old.jpg"},
        {"source": "shopify", "item_key": "https://brand-shop.com/products/peeler", "observed_at": _at(2),
         "origin": "www.Brand-Shop.com", "title": "Kitchen Garlic Peeler", "price": 12.5, "compare_at": 19.9,
         "url": "https://brand-shop.com/products/peeler", "image": "https://img/peeler.jpg"},
    ])
    for day, start in ((1, 1), (2, 2)):  # B000000001 leaves the list on the 2nd
        rh.add_observations({"source": "amazon", "item_key": i["asin"], "list_type": "bestsellers",
                             "observed_at": _at(day), "origin": "amazon:kitchen:bestsellers", "category": "kitchen",
                             "rank": i["rank"], "price": i["price"], "reviews": i["reviews"], "rating": i["rating"],
                             "title": i["title"], "url": i["url"]} for i in _amazon_items(20, start=start))
    rh.add_observations([{**_tiktok("7", 3), "observed_at": _at(1)}])


def test_the_importer_brings_the_radar_history(radar):
    _radar_history()
    res = importer.import_radar()
    assert res["stores"] == {"radar": 2, "for_crawler": 1, "new": 3}
    assert (res["shopify"]["items"], res["shopify"]["new"], res["shopify"]["with_link"]) == (2, 2, 1)
    assert (res["amazon"]["readings"], res["amazon"]["new"], res["amazon"]["left_list"]) == (2, 21, 1)
    assert (res["tiktok"]["readings"], res["tiktok"]["new"]) == (1, 1)

    assert db.get_store("brand-shop.com")["status"] == "radar"
    assert (db.get_store("drop-shop.com")["status"], db.get_store("drop-shop.com")["kind"]) == ("radar", "dropship")
    assert (db.get_store("manual-drop.com")["status"], db.get_store("manual-drop.com")["kind"]) == ("new", "dropship")

    peeler = db.get_product("shopify", "brand-shop.com/1")
    assert (peeler["url"], peeler["image"], peeler["compare_at"]) == (
        "https://brand-shop.com/products/peeler", "https://img/peeler.jpg", 19.9)  # the latest observation
    assert (peeler["first_seen"], peeler["published_at"], peeler["category"]) == (
        _at(1), "2026-10-01T00:00:00+00:00", "kitchen")
    assert db.get_product("shopify", "brand-shop.com/2")["url"] is None

    left = db.get_product("amazon", "B000000001")
    assert (left["rank"], left["public"], left["first_seen"], left["last_seen"]) == (None, 0, _at(1), _at(1))
    assert [h["day"] for h in db.product_history(left["id"])] == ["2026-12-01", "2026-12-02"]
    assert db.get_product("tiktok", "7")["sold_7d"] == 500

    history_rows = db.stats()["metric_rows"]
    again = importer.import_radar()
    assert again["stores"]["new"] == 0 and again["shopify"]["new"] == 0
    assert again["amazon"]["readings"] == 0 and again["tiktok"]["readings"] == 0  # nothing replayed twice
    assert db.stats()["metric_rows"] == history_rows
    assert db.get_product("amazon", "B000000001")["rank"] is None
    assert db.get_product("amazon", "B000000002")["rank"] == 2

    assert [r["new_items"] for r in db.last_runs(source="radar_import")] == [0, 24]
    assert db.get_store("brand-shop.com")["products"] == 2

    # a reading the radar made after the import is fed by the next run
    rh.add_observations([{**_tiktok("8", 1), "observed_at": _at(8)}])
    assert importer.import_tiktok()["new"] == 1
    assert db.get_product("tiktok", "7")["rank"] is None  # it left the pet list


def test_a_store_the_radar_no_longer_scans_goes_to_the_crawler(radar):
    rh.upsert_catalog([{"store": "Old-Brand.com", "product_id": "9", "title": "Coffee Mug Warmer", "price": 20.0,
                        "category": "general", "published_at": None, "seen_at": _at(1)}])
    assert importer.import_shopify()["stores_for_crawler"] == 1
    store = db.get_store("old-brand.com")
    assert (store["status"], store["products"], store["discovered_via"]) == ("new", 1, "radar")
    assert db.get_product("shopify", "old-brand.com/9")["category"] == "kitchen"  # "general" is no category


def test_the_importer_keeps_the_crawlers_view_of_its_stores(radar):
    db.add_stores([{"domain": "manual-drop.com", "status": "active", "kind": "dropship"}])
    db.add_stores([{"domain": "brand-shop.com", "status": "active"}])
    importer.import_stores()
    assert db.get_store("manual-drop.com")["status"] == "active"
    assert db.get_store("brand-shop.com")["status"] == "radar"  # the radar scans it now
