"""The paid catalogue sources: TikTok Shop through api.sh and Amazon through Keepa (fake web, no calls)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from tools import radar_common
from tools.catalog import db, feed, keepa_amazon, settings, tiktok_api, worker

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def config(tmp_path, monkeypatch):
    """Defaults only, unless a test writes its own sections."""
    path = tmp_path / "catalog_sources.json"
    monkeypatch.setattr(settings, "CONFIG_PATH", path)

    def write(**sections):
        path.write_text(json.dumps(sections), encoding="utf-8")

    return write


class Resp:
    def __init__(self, status, body, headers=None):
        self.status_code, self.body, self.headers = status, body, headers or {}

    def json(self):
        if self.body is None:
            raise ValueError("no JSON")
        return self.body


# ──────────────────────────── TIKTOK (api.sh) ────────────────────────────────

def prod(pid, title, sold, seller=("s1", "Seller One"), price=10.0, original=None, rating=4.5, reviews=10):
    return {"id": pid, "title": title, "price": price, "original_price": original, "currency": "USD",
            "rating": rating, "review_count": reviews, "sold": sold, "image": f"https://img/{pid}.webp",
            "url": f"https://shop.tiktok.com/us/pdp/x/{pid}", "seller": {"id": seller[0], "name": seller[1]}}


class ApiSh:
    def __init__(self, searches=None, stores=None, credits=500, status=None):
        self.searches, self.stores = searches or {}, stores or {}
        self.credits, self.status = credits, status or {}
        self.calls = []

    def __call__(self, url, params=None, headers=None, timeout=None):
        assert headers == {"x-api-key": "test-key"} and params["raw"] == "0"
        what = params.get("q") or params.get("url")
        self.calls.append((url.rsplit("/", 1)[1], what))
        if what in self.status:
            return Resp(self.status[what], {"success": False, "error": "refused"})
        if self.credits <= 0:
            return Resp(402, {"success": False, "error": "not enough credits"})
        self.credits -= 1
        head = {"x-credits-remaining": str(self.credits), "x-credits-used": "1"}
        if url.endswith("/search"):
            products, shops = self.searches.get(what, ([], []))
            return Resp(200, {"query": what, "count": len(products), "products": products, "shops": shops}, head)
        if what not in self.stores:
            return Resp(404, {"success": False, "error": "not found"}, head)
        products, shop = self.stores[what]
        return Resp(200, {"shop": shop, "count": len(products), "products": products}, head)


@pytest.fixture
def tiktok(tmp_path, config, monkeypatch):
    """Two keywords (home, pet) and the api.sh key."""
    words = tmp_path / "keywords.json"
    words.write_text(json.dumps({"_comment": "x", "home": ["storage box"], "pet": ["dog leash"]}), encoding="utf-8")
    monkeypatch.setenv("APISH_API_KEY", "test-key")

    def setup(**values):
        config(tiktok={"keywords_file": str(words), "workers": 1, **values})

    setup()
    return setup


def test_keywords_take_turns_and_the_project_file_is_valid(tmp_path):
    path = tmp_path / "k.json"
    path.write_text(json.dumps({"_comment": "x", "home": ["a", "b", "A"], "pet": ["c"]}), encoding="utf-8")
    assert tiktok_api.keywords(str(path)) == [("a", "home"), ("c", "pet"), ("b", "home")]

    words = tiktok_api.keywords()  # the project's config/tiktok_shop_keywords.json
    assert len(words) >= 200
    assert {cat for _, cat in words} == set(radar_common.CATEGORY_KEYWORDS)
    assert words[0][1] != words[1][1]  # categories take turns


def test_keywords_are_cleaned_and_one_that_finds_nothing_twice_is_dropped(tiktok):
    assert tiktok_api.clean_keyword("Dog & Cat  Grooming") == "Dog Cat Grooming"
    assert tiktok_api.clean_keyword("Women’s Tops") == "Womens Tops"
    web = ApiSh(searches={"dog leash": ([prod("4", "Dog Leash", 100)], [])})   # "storage box" finds nothing
    for days in (0, 15, 30):
        tiktok_api.run(now=NOW + timedelta(days=days), http_get=web)
    asked = [what for kind, what in web.calls if kind == "search"]
    assert asked.count("storage box") == 2 and asked.count("dog leash") == 3
    assert db.get_state(tiktok_api.STATE, "kw:storage box")["empty"] == 2


def test_the_lowest_credit_count_is_the_latest():
    client = tiktok_api.Client("k", None, 1, keep_credits=50)
    for left in ("90", "88", "89"):   # three calls answering out of order
        client.http_get = lambda *a, left=left, **kw: Resp(200, {}, {"x-credits-remaining": left})
        client.get("search", q="x")
    assert client.remaining == 88 and client.charged == 3 and client.stop is None


def test_the_calls_are_spread_over_the_month():
    cfg = settings.section("tiktok")  # 900 a month, at most 40 a run
    assert tiktok_api.calls_allowed(NOW, cfg) == 36            # 900 over the 25 days left of December
    tiktok_api._count_calls(NOW, 30)
    assert tiktok_api.calls_allowed(NOW, cfg) == 6             # today's share is nearly used
    tomorrow = NOW + timedelta(days=1)
    assert tiktok_api.calls_allowed(tomorrow, cfg) == 37       # (900 - 30) over 24 days, rounded up
    tiktok_api._count_calls(tomorrow, 870)
    assert tiktok_api.calls_allowed(tomorrow + timedelta(days=1), cfg) == 0


def test_a_run_saves_products_and_follows_the_sellers_that_sell_much(tiktok):
    web = ApiSh(searches={
        "storage box": ([prod("1", "Foldable Storage Box", 4000, ("big", "Big Seller"), price=12.5, original=20),
                         prod("2", "Stackable Storage Box", 2500, ("big", "Big Seller")),
                         prod("3", "Small Box", 40, ("small", "Small Seller"), rating=0, reviews=0)],
                        [{"id": "big", "url": "https://shop.tiktok.com/us/store/big-seller/big"}]),
        "dog leash": ([prod("4", "Reflective Dog Leash", 100)], []),
    })
    out = tiktok_api.run(now=NOW, http_get=web)

    assert out["ran"] and out["calls"] == 2 and out["keywords"] == 2 and out["new"] == 4
    assert out["shops_found"] == 1 and out["cost_usd"] == 0.004
    p = db.get_product("tiktok", "1")
    assert p["public"] == 0 and p["sold"] == 4000 and p["rating"] == 4.5 and p["reviews"] == 10
    assert p["category"] == "home" and p["store"] == "big seller" and p["compare_at"] == 20 and p["price"] == 12.5
    assert db.get_product("tiktok", "3")["rating"] is None      # 0 stars with no reviews: not rated yet
    assert db.get_product("tiktok", "4")["category"] == "pet"
    shops = db.get_states(tiktok_api.STATE, "shop:")
    assert list(shops) == ["shop:big"] and shops["shop:big"]["sold"] == 6500
    run = db.last_runs(1, "tiktok_api")[0]
    assert run["requests"] == 2 and run["cost_usd"] == 0.004 and "1 new stores" in run["note"]

    # a day later: the keywords are not due for 14 days, the store is read
    web.stores["https://shop.tiktok.com/us/store/big-seller/big"] = (
        [prod("1", "Foldable Storage Box", 4100, ("big", "Big Seller")),
         prod("5", "Dog Leash Clip", 900, ("big", "Big Seller"))],
        {"id": "big", "name": "Big Seller", "sold": 50000, "products": 30, "rating": 4.6, "followers": 1000})
    later = NOW + timedelta(days=1)
    out = tiktok_api.run(now=later, http_get=web)
    assert out["shops"] == 1 and out["keywords"] == 0 and out["new"] == 1 and out["updated"] == 1
    assert db.get_product("tiktok", "1")["sold"] == 4100
    assert len(db.product_history(db.get_product("tiktok", "1")["id"])) == 2   # the sales speed
    assert db.get_product("tiktok", "5")["category"] == "pet"   # a store's product: its title decides
    shop = db.get_state(tiktok_api.STATE, "shop:big")
    assert shop["at"] and shop["shop_sold"] == 50000 and shop["listed"] == 30
    assert db.get_state(tiktok_api.STATE, "credits_remaining") == 497


def test_the_radar_top_list_numbers_of_a_product_stay(tiktok):
    db.upsert_products([{"source": "tiktok", "item_key": "1", "title": "Foldable Storage Box", "public": 0,
                         "metrics": {"rank": 3, "sold_7d": 500}}])
    tiktok_api.run(now=NOW, http_get=ApiSh(searches={"storage box": ([prod("1", "Foldable Storage Box", 4000)], [])}))
    p = db.get_product("tiktok", "1")
    assert (p["rank"], p["sold_7d"], p["sold"]) == (3, 500, 4000)


def test_a_store_api_sh_does_not_know_is_not_asked_again(tiktok):
    db.set_state(tiktok_api.STATE, "shop:gone1", {"name": "Gone Shop", "sold": 9000})
    web = ApiSh()
    out = tiktok_api.run(now=NOW, http_get=web)
    assert out["shops"] == 1 and web.calls[0] == ("products", tiktok_api.shop_url("gone1", "Gone Shop"))
    assert tiktok_api.shop_url("gone1", "Gone Shop") == "https://shop.tiktok.com/us/store/gone-shop/gone1"
    assert db.get_state(tiktok_api.STATE, "shop:gone1")["gone"] is True
    out = tiktok_api.run(now=NOW + timedelta(days=8), http_get=web)
    assert out["shops"] == 0


def test_the_credits_running_out_stop_the_run_and_alert(tiktok):
    tiktok(keywords_file=None, keep_credits=-1)  # the project's keywords: many; no margin kept
    web = ApiSh(credits=1)
    out = tiktok_api.run(5, now=NOW, http_get=web)
    assert out["stopped"] == "out_of_credits" and out["calls"] == 1 and len(web.calls) == 2
    assert worker.failed("tiktok", out) is True
    assert db.get_state(tiktok_api.STATE, f"calls:{NOW:%Y-%m}") == 1


def test_the_run_stops_when_the_account_reaches_keep_credits(tiktok):
    tiktok(keywords_file=None, keep_credits=50)
    web = ApiSh(credits=52)
    out = tiktok_api.run(10, now=NOW, http_get=web)
    assert out["calls"] == 2 and out["stopped"] == "keep_credits" and out["credits_remaining"] == 50
    assert worker.failed("tiktok", out) is False


def test_a_failed_call_is_free_and_comes_again(tiktok):
    web = ApiSh(searches={"dog leash": ([prod("4", "Dog Leash", 100)], [])}, status={"storage box": 502})
    out = tiktok_api.run(now=NOW, http_get=web)
    assert out["calls"] == 1 and list(out["errors"]) == ["kw:storage box"]
    assert worker.failed("tiktok", out) is False
    assert db.get_state(tiktok_api.STATE, "kw:storage box") is None    # due again next run
    out = tiktok_api.run(now=NOW + timedelta(hours=7), http_get=web)
    assert web.calls[-1] == ("search", "storage box")


def test_a_refused_key_is_an_error_and_no_key_no_run(tiktok, monkeypatch):
    out = tiktok_api.run(now=NOW, http_get=ApiSh(status={"storage box": 401, "dog leash": 401}))
    assert out["reason"] == "error" and out["stopped"] == "key_refused"
    assert worker.failed("tiktok", out) is True

    monkeypatch.delenv("APISH_API_KEY")
    out = tiktok_api.run(now=NOW, http_get=ApiSh())
    assert out == {"ran": False, "reason": "no_key"} and worker.failed("tiktok", out) is None


def test_the_worker_runs_tiktok_every_few_hours(tiktok, monkeypatch):
    monkeypatch.setattr(tiktok_api, "run", lambda calls=None, now=None: {"ran": True, "calls": calls})
    assert tiktok_api.is_due(NOW)
    assert worker.run_source("tiktok", now=NOW)["ran"]
    db.set_state(tiktok_api.STATE, "last_run_at", NOW.isoformat())
    assert worker.run_source("tiktok", now=NOW + timedelta(hours=1)) == {"ran": False, "reason": "not_due"}
    assert worker.run_source("tiktok", calls=3, now=NOW, force=True) == {"ran": True, "calls": 3}


# ──────────────────────────── AMAZON (Keepa) ─────────────────────────────────

def kp(asin, title, sales=1500, new=1999, list_price=2999, rating=45, reviews=1200, sold=300):
    current = [-1] * 18
    current[keepa_amazon.NEW], current[keepa_amazon.SALES] = new, sales
    current[keepa_amazon.LISTPRICE] = list_price
    current[keepa_amazon.RATING], current[keepa_amazon.COUNT_REVIEWS] = rating, reviews
    return {"asin": asin, "title": title, "productType": 0, "brand": "Acme", "images": [{"l": f"{asin}.jpg"}],
            "monthlySold": sold, "listedSince": 7_000_000, "stats": {"current": current, "buyBoxPrice": -2}}


CATS = {
    "100": {"catId": 100, "name": "Pet Supplies", "children": [101, 102]},
    "101": {"catId": 101, "name": "Dogs", "productCount": 500},
    "102": {"catId": 102, "name": "Cats", "productCount": 900},
    "200": {"catId": 200, "name": "Kitchen & Dining", "children": []},
}


class KeepaWeb:
    def __init__(self, tokens=1000, lists=None, products=None, status=None):
        self.tokens, self.lists, self.status = tokens, lists or {}, status or {}
        self.products = products or {}
        self.calls = []

    def _answer(self, cost, body, status=200):
        self.tokens -= cost
        return Resp(status, {**body, "tokensLeft": self.tokens, "refillRate": 20, "tokensConsumed": cost})

    def __call__(self, url, params=None, timeout=None):
        path = url.rsplit("/", 1)[1]
        assert params["key"] == "keepa-key"
        self.calls.append((path, dict(params)))
        if path in self.status:
            return Resp(self.status[path], {"error": {"type": "x", "message": "refused"}})
        if path == "token":
            return self._answer(0, {"refillIn": 1000})
        assert params["domain"] == 1
        if path == "category":
            return self._answer(1, {"categories": {c: CATS[c] for c in params["category"].split(",") if c in CATS}})
        if path == "bestsellers":
            return self._answer(50, {"bestSellersList": {"categoryId": params["category"],
                                                         "asinList": self.lists.get(params["category"], [])}})
        if path == "product":
            asins = params["asin"].split(",")
            assert params["stats"] == 90 and params["history"] == 0 and params["rating"] == 1
            return self._answer(len(asins), {"products": [self.products[a] for a in asins if a in self.products]})
        raise AssertionError(path)


@pytest.fixture
def keepa(config, monkeypatch):
    monkeypatch.setenv("KEEPA_API_KEY", "keepa-key")

    def setup(**values):
        config(keepa={"categories": {"pet": [100], "kitchen": [200]}, "children_per_root": 1, "top_per_list": 3,
                      "max_lists_per_run": 5, **values})

    setup()
    return setup


LISTS = {100: ["A1", "A2", "A3", "A4"], 102: ["A3", "A5"], 200: ["K1"]}
PRODUCTS = {a: kp(a, f"Product {a}") for a in ("A1", "A2", "A3", "A4", "A5", "A6", "K1", "K2")}


def test_keepa_reads_lists_then_the_listed_products(keepa):
    web = KeepaWeb(lists=dict(LISTS), products=PRODUCTS)
    out = keepa_amazon.run(now=NOW, http_get=web)

    assert out["ran"] and out["lookups"] == 2 and out["lists"] == 3 and out["new"] == 5 and not out["stopped"]
    assert [c[1]["category"] for c in web.calls if c[0] == "bestsellers"] == [100, 200, 102]  # roots, then the larger child
    p = db.get_product("amazon", "A1")
    assert p["public"] == 0 and p["rank"] == 1 and p["sales_rank"] == 1500 and p["sold_30d"] == 300
    assert p["rating"] == 4.5 and p["reviews"] == 1200 and p["price"] == 19.99 and p["compare_at"] == 29.99
    assert p["image"] == keepa_amazon.IMAGE_BASE + "A1.jpg" and p["url"] == "https://www.amazon.com/dp/A1"
    assert p["vendor"] == "Acme" and p["category"] == "pet" and p["published_at"].startswith("2024-")
    assert db.get_product("amazon", "A3")["rank"] == 1           # 3rd on Pet Supplies, 1st on Cats: the best
    assert db.get_product("amazon", "A4") is None                 # beyond top_per_list
    assert db.get_product("amazon", "K1")["category"] == "kitchen"
    assert out["tokens_left"] == 1000 - 2 - 150 - 5
    run = db.last_runs(1, "keepa")[0]
    assert run["requests"] == 7 and "3 lists, 5 ASINs" in run["note"]   # token, 2 lookups, 3 lists, 1 product


def test_a_list_read_again_moves_the_places_without_asking_the_products_again(keepa):
    web = KeepaWeb(lists=dict(LISTS), products=PRODUCTS)
    keepa_amazon.run(now=NOW, http_get=web)
    keepa(product_refresh_days=30)
    web.lists.update({100: ["A2", "A1", "A6"], 200: ["K2"]})
    web.calls.clear()
    out = keepa_amazon.run(now=NOW + timedelta(days=8), http_get=web)

    assert out["lists"] == 3 and out["asked"] == 2                 # only the new A6 and K2
    assert [c[1]["asin"] for c in web.calls if c[0] == "product"] == ["K2,A6"]   # best places first
    assert db.get_product("amazon", "A2")["rank"] == 1 and db.get_product("amazon", "A1")["rank"] == 2
    assert db.get_product("amazon", "A3")["rank"] == 1           # left Pet Supplies, still 1st on Cats
    assert db.get_product("amazon", "K1")["rank"] is None         # left every list
    assert db.get_product("amazon", "A6")["rank"] == 3

    web.lists[200] = []                                           # an empty answer takes no place away
    out = keepa_amazon.run(now=NOW + timedelta(days=16), http_get=web)
    assert out["empty_lists"] == 1 and db.get_product("amazon", "K2")["rank"] == 1


def test_keepa_waits_for_tokens(keepa):
    web = KeepaWeb(tokens=40, lists=dict(LISTS), products=PRODUCTS)
    out = keepa_amazon.run(now=NOW, http_get=web)
    assert out["stopped"] == "tokens" and out["lists"] == 0 and out["requests"] == 3   # token, 2 lookups
    assert worker.failed("keepa", out) is False

    web = KeepaWeb(lists=dict(LISTS), products=PRODUCTS, status={"product": 429})
    out = keepa_amazon.run(now=NOW, http_get=web)
    assert out["stopped"] == "tokens" and "reason" not in out


def test_keepa_refused_is_an_error_and_no_key_no_run(keepa, monkeypatch):
    out = keepa_amazon.run(now=NOW, http_get=KeepaWeb(status={"token": 402}))
    assert out["reason"] == "error" and "refused" in out["error"]
    assert worker.failed("keepa", out) is True

    monkeypatch.delenv("KEEPA_API_KEY")
    out = worker.run_source("keepa", now=NOW)
    assert out == {"ran": False, "reason": "no_key"} and worker.failed("keepa", out) is None


def test_keepa_products_without_data_are_kept_plain():
    bare = {"asin": "B1", "title": "Plain", "imagesCSV": "x.jpg,y.jpg", "stats": {"current": [2500, -1]}}
    rec = keepa_amazon.product_record(bare)
    assert rec["price"] == 25.0 and rec["image"] == keepa_amazon.IMAGE_BASE + "x.jpg"
    assert rec["metrics"] == {"rank": None, "sales_rank": None, "sold_30d": None}
    assert keepa_amazon.product_record({"asin": "E1", "title": "Ebook", "productType": 2}) is None
    assert keepa_amazon.keepa_time(0) is None


def test_the_worker_knows_the_paid_sources():
    assert {"tiktok", "keepa"} <= set(worker.SOURCES) and {"tiktok", "keepa"} <= set(worker.HINTS)
    assert worker.run_source("tiktok", now=NOW, force=True) == {"ran": False, "reason": "no_key"}
    assert worker.run_source("keepa", now=NOW) == {"ran": False, "reason": "no_key"}
    assert feed  # the Keepa places use the feed's list bookkeeping
