"""tools/meta_ads_library.py on a real (trimmed) actor output. No network, no paid calls."""

from __future__ import annotations

import json
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tools.apify_adapter as aa
import tools.meta_ads_library as mal
import tools.radar_common as rc
import tools.radar_history as rh
import tools.shopify_store_validator as ssv

FIXTURE = Path(__file__).parent / "fixtures" / "apify" / "curious_coder_facebook-ads-library-scraper.json"
NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)


def _rows():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


class _Response:
    def __init__(self, status, payload):
        self.status_code, self._payload = status, payload
        self.headers = {"content-type": "application/json"}

    def json(self):
        return self._payload


class _Http:
    """Shopify product pages of the fixture's advertisers; everything else is not Shopify."""

    def __init__(self, products):
        self.products, self.urls = products, []

    def get(self, url):
        self.urls.append(url)
        for key, product in self.products.items():
            if key in url:
                return _Response(200, {"product": product})
        return _Response(404, {})


PRODUCTS = {
    "livowish.com/products/portable-mini-food-chopper.json": {
        "title": "Portable Mini Food Chopper", "variants": [{"price": "24.99"}, {"price": "29.99"}],
        "images": ["//cdn.shopify.com/chopper.jpg"],  # some stores send plain strings
    },
    "theograce.com/products/charming-heart-necklace": {
        "title": "Charming Heart Necklace", "variants": [{"price": "59.00"}], "image": {"src": "https://cdn/necklace.jpg"},
    },
}


@pytest.fixture
def meta(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path)
    monkeypatch.setattr(rc, "load_radar_config", lambda: {"meta": {"discovery": {
        "queries": {"kitchen": ["kitchen gadget", "kitchen tool", "viral kitchen gadget"]}, "ads_per_query": 10,
    }}})
    monkeypatch.setattr(aa, "get_token", lambda: "tok")
    state = {"runs": [], "rows": _rows(), "candidates": []}

    def fake_run(actor, run_input, **kw):
        state["runs"].append((actor, run_input, kw))
        if isinstance(state["rows"], Exception):
            raise state["rows"]
        return state["rows"]

    def fake_consider(candidates, http=None, now=None):
        state["candidates"] = list(candidates)
        return {"candidates": len(state["candidates"]), "added": []}

    monkeypatch.setattr(aa, "run_actor", fake_run)
    monkeypatch.setattr(ssv, "consider_candidates", fake_consider)
    return state


def test_normalise_keeps_active_fb_ig_ads_with_a_landing_domain():
    ads = [mal.normalise_ad(r) for r in _rows()]
    assert ads[-1] is None  # no link, no caption
    chopper = ads[1]
    assert chopper["domain"] == "livowish.com" and chopper["handle"] == "portable-mini-food-chopper"
    assert chopper["platforms"] == ["facebook", "instagram"]
    assert chopper["started"] == "2026-03-19T07:00:00+00:00"
    assert ads[0]["domain"] == "theograce.com" and ads[0]["variations"] == 2
    assert ads[2]["domain"] == "amazon.com" and ads[2]["handle"] == ""
    assert mal.normalise_ad({**_rows()[1], "is_active": False}) is None


def test_ads_of_one_product_are_merged():
    ad = mal.normalise_ad(_rows()[1])
    later = {**ad, "ad_id": "2", "started": "2026-11-01T00:00:00+00:00", "variations": 3, "page_name": "Chef Pick"}
    groups = mal.group_products([ad, later, ad])  # the same ad twice counts once
    g = groups["https://livowish.com/products/portable-mini-food-chopper"]
    assert g["ads"] == 4 and g["oldest_start"] == ad["started"] and g["pages"] == {"LivoWish", "Chef Pick"}


def test_shopify_product_page_with_string_images():
    http = _Http(PRODUCTS)
    p = mal.fetch_shopify_product("livowish.com", "portable-mini-food-chopper", http)
    assert p == {"title": "Portable Mini Food Chopper", "price": 24.99, "image": "https://cdn.shopify.com/chopper.jpg"}
    assert mal.fetch_shopify_product("not-shopify.com", "x", http) is None


def test_discover_records_products_and_offers_the_advertisers(meta):
    result = mal.discover("kitchen", http=_Http(PRODUCTS), now=NOW)
    assert result["ran"] and result["queries"] == ["kitchen gadget", "kitchen tool"] and result["products"] == 2
    actor, run_input, kw = meta["runs"][0]
    assert actor == "curious_coder~facebook-ads-library-scraper" and kw["purpose"] == "meta_ads_discovery"
    assert run_input["count"] == 20 and len(run_input["urls"]) == 2 and "active_status=active" in run_input["urls"][0]["url"]
    assert kw["max_charge_usd"] == pytest.approx(0.00005 + 20 * 0.00075)

    with rh.connect() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM observations WHERE source = 'meta_ad' ORDER BY title")]
    chopper = rows[1]
    assert chopper["item_key"] == "https://livowish.com/products/portable-mini-food-chopper"
    assert chopper["price"] == 24.99 and chopper["views"] == 1 and chopper["posted_at"] == "2026-03-19T07:00:00+00:00"
    assert chopper["category"] == "kitchen" and rows[0]["category"] == "fashion"  # a necklace found by a kitchen search

    # every advertiser is offered, longest-running first; the validator filters marketplaces itself
    assert [c["domain"] for c in meta["candidates"]][:2] == ["instagram.com", "livowish.com"]


def test_an_advertised_product_links_to_its_ad_not_its_store(meta):
    # the PhoneCaddy of 2026-12-07: "Meta" opened the store, the keyword search found no ad
    import tools.winning_score as ws

    mal.discover("kitchen", http=_Http(PRODUCTS), now=NOW)
    url = "https://livowish.com/products/portable-mini-food-chopper"
    assert mal.ad_link(url) == "https://www.facebook.com/ads/library/?id=1866561477329058"
    assert mal.ad_link("https://other.com/products/x") == ""
    with rh.connect() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM observations WHERE item_key = ?", (url,))]

    velocity = ws.velocity_pillar(rows, {}, False, ws.DEFAULTS["velocity"], NOW)
    assert ws.source_badges({"velocity": velocity})[0]["url"] == mal.ad_link(url)
    ads = ws.ads_pillar({"active_ads": 0, "url": "https://search"}, rows, ws.DEFAULTS["ads"], NOW)
    assert ads.available and ads.partial and ads.evidence[0]["url"] == mal.ad_link(url)  # its own ad counts

    # kept after the next search replaced the category's ads
    meta["rows"] = []
    mal.discover("kitchen", http=_Http(PRODUCTS), now=NOW + timedelta(hours=169))
    assert rc.SnapshotStore("meta_ads").load("kitchen")["last_ads"] == []
    assert mal.ad_link(url) == "https://www.facebook.com/ads/library/?id=1866561477329058"


def test_discover_waits_for_the_ttl_and_rotates_the_queries(meta):
    mal.discover("kitchen", http=_Http(PRODUCTS), now=NOW)
    assert mal.discover("kitchen", now=NOW + timedelta(hours=10)) == {"ran": False, "reason": "fresh", "category": "kitchen"}
    assert mal.discover("kitchen", now=NOW + timedelta(hours=100))["reason"] == "fresh"  # weekly
    again = mal.discover("kitchen", http=_Http(PRODUCTS), now=NOW + timedelta(hours=169))
    assert again["queries"] == ["viral kitchen gadget", "kitchen gadget"] and len(meta["runs"]) == 2


def test_a_failed_search_is_not_retried_at_once(meta):
    meta["rows"] = aa.ApifyError("Apify 'meta_ads_discovery' limiti dolub")
    first = mal.discover("kitchen", now=NOW)
    assert first["reason"] == "error" and "limiti dolub" in first["error"]
    assert mal.discover("kitchen", now=NOW + timedelta(hours=1))["reason"] == "retry_later"
    assert len(meta["runs"]) == 1


class _Store:
    """Stores' public catalogues (pages of products, an HTTP status, or None = not Shopify);
    every product page answers ``page_status``."""

    def __init__(self, catalogues, page_status=429):
        self.catalogues, self.page_status, self.urls = catalogues, page_status, []

    def get(self, url):
        self.urls.append(url)
        parts = urllib.parse.urlsplit(url)
        if parts.path != "/products.json":
            return _Response(self.page_status, {})
        pages = self.catalogues.get(parts.netloc)
        if pages is None or isinstance(pages, int):
            return _Response(pages or 404, {})
        page = int(dict(urllib.parse.parse_qsl(parts.query)).get("page", 1))
        return _Response(200, {"products": pages[page - 1] if page <= len(pages) else []})


def test_the_catalogue_names_a_product_whose_page_is_rate_limited(meta):
    filler = [{"handle": f"item-{i}", "title": f"Item {i}"} for i in range(250)]
    chopper = {"handle": "portable-mini-food-chopper", **PRODUCTS["livowish.com/products/portable-mini-food-chopper.json"]}
    http = _Store({"livowish.com": [filler, [chopper]], "theograce.com": 429})
    result = mal.discover("kitchen", http=http, now=NOW)
    assert result["products"] == 1 and result["from_catalogue"] == 1 and result["rate_limited"] == 1
    with rh.connect() as conn:
        row = conn.execute("SELECT title, price, image FROM observations WHERE source = 'meta_ad'").fetchone()
    assert tuple(row) == ("Portable Mini Food Chopper", 24.99, "https://cdn.shopify.com/chopper.jpg")
    # two catalogue pages of the chopper's store, one 429 of the other: no product page asked of either
    assert sorted(http.urls) == ["https://livowish.com/products.json?limit=250",
                                 "https://livowish.com/products.json?limit=250&page=2",
                                 "https://theograce.com/products.json?limit=250"]
    assert rc.SnapshotStore("meta_ads").load("kitchen")["rate_limited"] == ["theograce.com"]


def test_reread_records_the_products_of_the_last_search_for_free(meta):
    assert mal.reread("kitchen") == {"ran": False, "reason": "no_ads", "category": "kitchen"}
    first = mal.discover("kitchen", http=_Http({}), now=NOW)  # every product page refused
    assert first["products"] == 0 and len(meta["runs"]) == 1

    chopper = {"handle": "portable-mini-food-chopper", **PRODUCTS["livowish.com/products/portable-mini-food-chopper.json"]}
    again = mal.reread("kitchen", http=_Store({"livowish.com": [[chopper]]}))
    assert again["ran"] and again["products"] == again["recorded"] == 1 and len(meta["runs"]) == 1  # no new search
    with rh.connect() as conn:
        assert conn.execute("SELECT observed_at FROM observations").fetchone()[0] == NOW.isoformat()  # the search's time
    assert mal.reread("kitchen", http=_Store({"livowish.com": [[chopper]]}))["recorded"] == 0  # once only
    assert rc.SnapshotStore("meta_ads").load("kitchen")["products"][0]["title"] == "Portable Mini Food Chopper"


def test_a_store_answering_429_is_not_asked_again():
    http = _Store({"shop.com": None})  # no open catalogue, product pages rate limited
    reader = mal.ProductReader(http, pages=2)
    assert reader.read("shop.com", "a") is None and reader.read("shop.com", "b") is None
    assert http.urls == ["https://shop.com/products.json?limit=250", "https://shop.com/products/a.json"]
    assert reader.limited == {"shop.com"}


def test_the_catalogue_stops_at_a_short_page_or_a_refusal():
    short = _Store({"a.com": [[{"handle": "x"}, {"handle": "y"}]]})
    assert ssv.fetch_catalogue("a.com", short, pages=2) == (200, [{"handle": "x"}, {"handle": "y"}])
    assert len(short.urls) == 1  # fewer than 250: there is no second page
    assert ssv.fetch_catalogue("b.com", _Store({"b.com": 429}), pages=2) == (429, None)


def test_paid_ads_are_kept_when_reading_a_store_breaks(meta, monkeypatch):
    def broken(domain, handle, http, **k):
        raise ValueError("odd store")

    monkeypatch.setattr(mal, "fetch_shopify_product", broken)
    result = mal.discover("kitchen", http=_Http({}), now=NOW)
    assert result["ran"] and result["products"] == 0
    snap = rc.SnapshotStore("meta_ads").load("kitchen")
    assert len(snap["last_ads"]) == 4 and snap["fetched_at"]
