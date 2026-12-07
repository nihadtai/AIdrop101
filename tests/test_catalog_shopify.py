"""tools/catalog/shopify_discovery.py, shopify_crawler.py and worker.py. No network: the Tranco list,
the DNS answers and the stores are faked; a temporary catalogue (``conftest.catalog_dir``)."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime, timedelta, timezone

import pytest

from tools.catalog import db, settings, shopify_crawler as crawler, shopify_discovery as discovery, worker

NOW = datetime.now(timezone.utc).replace(microsecond=0)  # the list file's age is measured from the clock


@pytest.fixture(autouse=True)
def default_settings(tmp_path, monkeypatch):
    """The defaults of tools/catalog/settings.py, whatever the project's config file says."""
    monkeypatch.setattr(settings, "CONFIG_PATH", tmp_path / "no_config.json")


def _cfg(**over):
    return {**settings.DEFAULTS["shopify"], **over}


# ──────────────────────────── DISCOVERY ──────────────────────────────────────

def _zip(domains) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("top-1m.csv", "".join(f"{i},{d}\r\n" for i, d in enumerate(domains, 1)))
    return buf.getvalue()


def _write_list(domains) -> None:
    path = discovery.list_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_zip(domains))


DNS = {
    "shop-a.com": ["23.227.38.65"],
    "shop-b.com": ["93.184.216.34"], "www.shop-b.com": ["2620:127:f00f:5::"],
    "plain.com": ["93.184.216.34", "2606:2800:220:1::"],
    "shop-c.com": ["23.227.38.74"],
    "known-shop.com": ["23.227.38.65"],
    "shop-d.com": ["23.227.38.1"],
    "odd.com": ["not-an-address", "fe80::1%eth0"],
}


class _Resolver:
    def __init__(self):
        self.asked = []

    def __call__(self, host):
        self.asked.append(host)
        return DNS.get(host, [])


def test_a_shopify_host_is_one_whose_address_is_in_shopifys_network():
    nets = discovery.networks(settings.DEFAULTS["discovery"])
    resolver = _Resolver()
    assert discovery.shopify_host("shop-a.com", nets, resolver) == "shop-a.com"
    assert discovery.shopify_host("shop-b.com", nets, resolver) == "www.shop-b.com"  # IPv6, the www only
    assert discovery.shopify_host("plain.com", nets, resolver) is None
    assert discovery.shopify_host("odd.com", nets, resolver) is None
    assert discovery.shopify_host("nowhere.com", nets, resolver) is None
    assert resolver.asked[:2] == ["shop-a.com", "shop-b.com"]


def test_the_list_is_walked_in_runs_and_known_stores_are_skipped():
    _write_list(["google.com", "shop-a.com", "amazon.com", "www.shop-b.com", "known-shop.com",
                 "agency.gov", "plain.com", "shop-c.com"])
    db.add_stores([{"domain": "known-shop.com", "status": "radar"}])
    assert discovery.is_due(NOW)

    resolver = _Resolver()
    res = discovery.run(limit=5, now=NOW, resolver=resolver)
    assert (res["domains"], res["looked_up"], res["shopify"], res["new"], res["position"], res["done"]) == (
        5, 2, 2, 2, 5, False)
    assert res["dns_lookups"] == 3 and "known-shop.com" not in resolver.asked and "google.com" not in resolver.asked
    a, b = db.get_store("shop-a.com"), db.get_store("shop-b.com")
    assert (a["status"], a["discovered_via"], a["info"]) == ("new", "tranco", {"tranco_rank": 2, "host": "shop-a.com"})
    assert b["info"] == {"tranco_rank": 4, "host": "www.shop-b.com"}
    assert not discovery.is_due(NOW + timedelta(hours=1)) and discovery.is_due(NOW + timedelta(hours=25))

    res = discovery.run(limit=5, now=NOW, resolver=resolver)  # the rest of the list: .gov is skipped
    assert (res["domains"], res["looked_up"], res["new"], res["position"], res["done"]) == (3, 2, 1, 8, True)
    assert db.get_store("shop-c.com")["status"] == "new" and db.get_store("plain.com") is None
    assert discovery.run(limit=5, now=NOW, resolver=resolver) == {
        "ran": False, "reason": "list_done", "list_at": db.get_state("discovery", "tranco")["list_at"]}
    run = db.last_runs(source="discovery")[0]
    assert (run["items"], run["new_items"], run["requests"]) == (3, 1, 3)


def test_an_old_list_is_downloaded_again_and_walked_from_the_top():
    _write_list(["shop-a.com"])
    discovery.run(limit=10, now=NOW, resolver=_Resolver())
    asked = []

    class _Download:
        status_code, content = 200, _zip(["shop-a.com", "shop-d.com"])

        def raise_for_status(self):
            pass

    def http_get(url, timeout):
        asked.append(url)
        return _Download()

    later = NOW + timedelta(days=31)
    res = discovery.run(limit=10, now=later, resolver=_Resolver(), http_get=http_get)
    assert asked == [settings.DEFAULTS["discovery"]["tranco_url"]]
    assert (res["list_downloaded"], res["domains"], res["new"], res["done"]) == (True, 2, 1, True)
    assert db.get_store("shop-d.com")["discovered_via"] == "tranco"


def test_shopifys_own_sites_are_no_stores():
    _write_list(["myshopify.com", "shop.app", "help.shopify.com", "shop-a.com"])
    res = discovery.run(limit=10, now=NOW, resolver=_Resolver())
    assert (res["domains"], res["looked_up"], res["new"]) == (4, 1, 1)


def test_a_download_that_is_not_a_zip_is_refused():
    class _Page:
        status_code, content = 200, b"<html>maintenance</html>"

        def raise_for_status(self):
            pass

    with pytest.raises(ValueError):
        discovery.download_list("https://x/top-1m.csv.zip", max_age_days=30, now=NOW,
                                http_get=lambda url, timeout: _Page())
    assert not discovery.list_path().exists()


# ──────────────────────────── CRAWLER ────────────────────────────────────────

class _Resp:
    def __init__(self, status, data=None, content_type="application/json"):
        self.status_code, self._data = status, data
        self.headers = {"content-type": content_type}

    def json(self):
        return self._data


class _Web:
    """url -> response (or an exception to raise); any other url answers a 404 page."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def get(self, url, **kwargs):
        self.calls.append(url)
        answer = self.routes.get(url, _Resp(404, None, "text/html"))
        if isinstance(answer, Exception):
            raise answer
        return answer


def _raw(i, title="Electric Vegetable Chopper Kitchen Tool", price="24.99", vendor="CJdropshipping"):
    return {
        "id": 1000 + i, "title": f"{title} Model {i}", "handle": f"item-{i}", "vendor": vendor,
        "product_type": "Kitchen", "published_at": "2026-11-01T00:00:00Z", "created_at": "2026-11-01T00:00:00Z",
        "updated_at": (NOW - timedelta(days=2)).isoformat(),
        "variants": [{"price": price, "compare_at_price": "39.99", "available": True}],
        "images": [{"src": f"https://cdn.shop/{i}.jpg"}],
    }


def _products(domain, items, page=None):
    url = f"https://{domain}/products.json?limit=250" + (f"&page={page}" if page else "")
    return {url: _Resp(200, {"products": items})}


def _meta(domain, count, currency="USD", ships=("US", "CA")):
    return {f"https://{domain}/meta.json": _Resp(200, {
        "name": domain.split(".")[0].title(), "currency": currency, "country": "US",
        "ships_to_countries": list(ships), "published_products_count": count})}


def _best(domain, ids):
    return {f"https://{domain}/collections/all/products.json?limit=50&sort_by=best-selling":
            _Resp(200, {"products": [{"id": i} for i in ids]})}


def _store(domain, **fields):
    db.add_stores([{"domain": domain, **fields}])
    if fields:
        db.update_store(domain, **{k: v for k, v in fields.items() if k in db.STORE_FIELDS})
    return db.get_store(domain)


def test_the_kind_of_a_store_from_its_products():
    from tools import shopify_store_validator as ssv

    drop = [_raw(i, vendor="Chopify") for i in range(30)]
    assert ssv.classify_catalogue(drop, "chopify.com", NOW)["kind"] == "dropship"
    assert ssv.classify_catalogue(drop, "chopify.com", NOW, total=40000)["kind"] == "unknown"  # too big
    own_name = [_raw(i, title="Chopify Pro Chopper Kitchen Tool") for i in range(30)]
    assert ssv.classify_catalogue(own_name, "chopify.com", NOW)["kind"] == "brand"

    # a multi-brand retailer: many vendors, none with half the products ...
    retail = [_raw(i, vendor=f"Brand {i % 15}") for i in range(30)]
    m = ssv.classify_catalogue(retail, "megastore.com", NOW)
    assert (m["kind"], m["vendors"], m["multi_brand"], m["dropship_evidence"]) == ("unknown", 15, True, 0.0)
    # ... unless its products carry a supplier's marks: AliExpress variant ids or a "Ships From" option
    marked = [dict(p, variants=[{"price": "24.99", "sku": "14:350853#Black;5:100014064", "available": True}])
              for p in retail]
    assert ssv.classify_catalogue(marked, "megastore.com", NOW)["kind"] == "dropship"
    ships = [dict(p, options=[{"name": "Ships From", "values": ["China", "United States"]}]) for p in retail]
    assert ssv.classify_catalogue(ships, "megastore.com", NOW)["dropship_evidence"] == 1.0


def test_a_dropship_store_is_read_with_its_best_sellers():
    web = _Web({**_meta("drop.com", 30), **_products("drop.com", [_raw(i) for i in range(30)]),
                **_best("drop.com", [1005, 1001])})
    res = crawler.crawl_store(_store("drop.com"), web, _cfg(), NOW)
    assert (res["outcome"], res["kind"], res["products"], res["new"], res["requests"]) == ("ok", "dropship", 30, 30, 3)

    store = db.get_store("drop.com")
    assert (store["status"], store["kind"], store["currency"], store["country"], store["products"]) == (
        "active", "dropship", "USD", "US", 30)
    assert (store["category"], store["priority"], store["fail_count"]) == ("kitchen", 2, 0)
    assert store["next_crawl"] == (NOW + timedelta(days=3)).isoformat()
    assert store["info"]["ships_to_us"] is True and store["info"]["name"] == "Drop"

    top, second, other = (db.get_product("shopify", f"drop.com/{pid}") for pid in (1005, 1001, 1002))
    assert (top["rank"], second["rank"], other["rank"]) == (1, 2, None)
    assert (top["currency"], top["url"], top["image"], top["price"], top["compare_at"], top["category"]) == (
        "USD", "https://drop.com/products/item-5", "https://cdn.shop/5.jpg", 24.99, 39.99, "kitchen")

    # the next visit: no meta (the currency is known); a quiet brand store would wait longer
    web.calls.clear()
    res = crawler.crawl_store(db.get_store("drop.com"), web, _cfg(), NOW + timedelta(days=3))
    assert (res["outcome"], res["new"], res["updated"]) == ("ok", 0, 30)
    assert not any("meta.json" in u for u in web.calls)


def test_a_big_store_stays_big_when_its_meta_is_not_asked_again():
    web = _Web({**_meta("big.com", 40000), **_products("big.com", [_raw(i, vendor="Chopify") for i in range(30)])})
    assert crawler.crawl_store(_store("big.com"), web, _cfg(), NOW)["kind"] == "unknown"
    assert db.get_store("big.com")["products"] == 40000
    web.calls.clear()
    res = crawler.crawl_store(db.get_store("big.com"), web, _cfg(), NOW + timedelta(days=14))
    assert res["kind"] == "unknown" and not any("meta.json" in u for u in web.calls)


def test_a_brand_store_waits_longer_unless_it_adds_products():
    items = [_raw(i, title="Brand Classic Cotton Tee", price="30") for i in range(25)]
    web = _Web(_products("brand.com", items))
    res = crawler.crawl_store(_store("brand.com"), web, _cfg(), NOW)
    assert (res["outcome"], res["kind"], res["requests"]) == ("ok", "brand", 2)  # meta (404) and one page
    store = db.get_store("brand.com")
    assert (store["priority"], store["currency"], store["next_crawl"]) == (0, None, (NOW + timedelta(days=14)).isoformat())

    web.routes.update(_products("brand.com", items + [_raw(99, title="Brand Classic Cotton Hoodie", price="45")]))
    later = NOW + timedelta(days=14)
    res = crawler.crawl_store(db.get_store("brand.com"), web, _cfg(), later)
    assert res["new"] == 1
    assert db.get_store("brand.com")["next_crawl"] == (later + timedelta(days=3)).isoformat()


def test_stores_that_are_not_catalogues_are_skipped_for_a_while():
    web = _Web({**_meta("tiny.com", 3),
                "https://locked.com/products.json?limit=250": _Resp(200, None, "text/html"),
                **_products("few.com", [_raw(i) for i in range(4)])})  # few.com has no meta.json

    assert crawler.crawl_store(_store("tiny.com"), web, _cfg(), NOW)["outcome"] == "skip"
    assert not any("tiny.com/products.json" in u for u in web.calls)  # the meta said enough
    tiny = db.get_store("tiny.com")
    assert (tiny["status"], tiny["products"], tiny["info"]["reason"]) == ("skip", 3, "3 products")
    assert tiny["next_crawl"] == (NOW + timedelta(days=90)).isoformat()

    assert crawler.crawl_store(_store("locked.com"), web, _cfg(), NOW)["outcome"] == "skip"
    assert db.get_store("locked.com")["info"]["reason"] == "not a JSON catalogue"
    assert crawler.crawl_store(_store("few.com"), web, _cfg(), NOW)["outcome"] == "skip"
    assert db.get_store("few.com")["info"]["reason"] == "4 products"
    assert crawler.crawl_store(_store("gone.com"), web, _cfg(), NOW)["outcome"] == "skip"
    assert db.get_store("gone.com")["info"]["reason"] == "HTTP 404"
    assert db.stats()["products"] == 0


def test_failures_wait_longer_each_time_and_a_429_waits_a_day():
    web = _Web({"https://busy.com/meta.json": _Resp(429),
                "https://down.com/products.json?limit=250": ConnectionError("timed out"),
                "https://err.com/products.json?limit=250": _Resp(503, None, "text/html")})
    assert crawler.crawl_store(_store("busy.com"), web, _cfg(), NOW)["outcome"] == "rate_limited"
    busy = db.get_store("busy.com")
    assert (busy["status"], busy["fail_count"], busy["next_crawl"]) == ("new", 0, (NOW + timedelta(days=1)).isoformat())

    waits = []
    for i in range(3):
        at = NOW + timedelta(days=10 * i)
        res = crawler.crawl_store(_store("down.com") if i == 0 else db.get_store("down.com"), web, _cfg(), at)
        assert res["outcome"] == "failed" and "timed out" in res["error"]
        store = db.get_store("down.com")
        waits.append((store["status"], store["fail_count"],
                      (datetime.fromisoformat(store["next_crawl"]) - at).days))
    assert waits == [("new", 1, 1), ("new", 2, 3), ("dead", 3, 30)]

    assert crawler.crawl_store(_store("err.com"), web, _cfg(), NOW)["error"] == "ConnectionError: HTTP 503"


def test_a_run_reads_the_due_stores_and_never_the_radars():
    web = _Web({**_products("drop.com", [_raw(i) for i in range(30)]),
                **_products("radar.com", [_raw(i) for i in range(30)])})
    _store("drop.com")
    _store("radar.com", status="radar")
    _store("later.com", next_crawl=(NOW + timedelta(days=2)).isoformat())
    res = crawler.run(now=NOW, http=web)
    assert (res["stores"], res["ok"], res["products"], res["new"]) == (1, 1, 30, 30)
    assert not any("radar.com" in u or "later.com" in u for u in web.calls)
    last = db.last_runs(source="shopify")[0]
    assert (last["items"], last["new_items"], last["requests"]) == (30, 30, 3)
    assert crawler.run(now=NOW, http=web) == {"ran": False, "reason": "nothing_due"}

    # a named store is read at once, a radar store never
    res = crawler.run(domains=["https://www.Later.com/", "radar.com"], now=NOW, http=web)
    assert res["stores"] == 1 and res["skip"] == 1


def test_a_run_stops_after_429s_in_a_row_and_leaves_the_rest_due():
    settings.CONFIG_PATH.write_text(json.dumps({"shopify": {"workers": 1}}), encoding="utf-8")  # in order
    routes = {f"https://s{i}.com/meta.json": _Resp(429, None, "text/html") for i in range(8)}
    for i in range(8):
        _store(f"s{i}.com")
    res = crawler.run(now=NOW, http=_Web(routes))
    assert (res["stores"], res["rate_limited"], res["deferred"], res["stopped"], res["requests"]) == (8, 5, 3, True, 5)
    assert db.get_store("s4.com")["next_crawl"] == (NOW + timedelta(days=1)).isoformat()
    later = db.get_store("s5.com")
    assert later["next_crawl"] is None and "last_outcome" not in later["info"]  # still due
    assert worker.failed("shopify", res) is True


def test_never_read_stores_take_at_most_their_share_of_a_run():
    for i in range(3):
        _store(f"known{i}.com", status="active", next_crawl=(NOW - timedelta(days=1)).isoformat())
    for i in range(5):
        _store(f"new{i}.com")
    picked = [s["domain"] for s in crawler.pick_stores(4, 0.5, NOW.isoformat())]
    assert picked == ["known0.com", "known1.com", "new0.com", "new1.com"]
    picked = [s["domain"] for s in crawler.pick_stores(8, 0.25, NOW.isoformat())]
    assert len(picked) == 8 and sum(d.startswith("new") for d in picked) == 5  # the known ones left room


# ──────────────────────────── WORKER ─────────────────────────────────────────

def test_the_worker_runs_what_is_due_and_alerts_once_after_failures(monkeypatch):
    alerts = []
    monkeypatch.setattr(worker, "_send_alert", lambda text: alerts.append(text) or True)
    monkeypatch.setattr(worker, "radar_busy", lambda: False)
    monkeypatch.setattr(discovery, "is_due", lambda now=None: False)
    outcome = {"ran": True, "stores": 5, "ok": 0, "skip": 0, "failed": 5, "errors": {"a.com": "timed out"}}
    monkeypatch.setattr(crawler, "run", lambda stores=None, now=None: dict(outcome))

    for _ in range(4):
        turn = worker.run_turn(now=NOW)
    assert turn["sources"]["discovery"] == {"ran": False, "reason": "not_due"}
    assert turn["sources"]["maintenance"] == {"ran": False, "reason": "not_due"}  # once a day
    health = json.loads(worker.health_path().read_text(encoding="utf-8"))
    assert health["failures_in_row"]["shopify"] == 4 and len(alerts) == 1
    assert "shopify ardıcıl 3 dəfə" in alerts[0] and "a.com: timed out" in alerts[0]

    outcome.update(ok=5, failed=0)
    worker.run_turn(now=NOW)
    health = json.loads(worker.health_path().read_text(encoding="utf-8"))
    assert health["failures_in_row"]["shopify"] == 0 and health["alerted"]["shopify"] is False


def test_the_worker_maintains_the_catalogue_once_a_day(monkeypatch):
    monkeypatch.setattr(crawler, "run", lambda stores=None, now=None: {"ran": False, "reason": "nothing_due"})
    db.upsert_products([{"source": "shopify", "item_key": "a.com/1", "title": "Garlic Peeler"}],
                       seen_at=(NOW - timedelta(days=90)).isoformat())
    res = worker.run_source("maintenance", now=NOW)
    assert (res["ran"], res["deactivated"], res["deleted"]) == (True, 1, {"products": 0, "metric_rows": 0})
    assert worker.run_source("maintenance", now=NOW) == {"ran": False, "reason": "not_due"}
    assert worker.run_source("maintenance", now=NOW + timedelta(days=1))["ran"]
    assert worker.run_source("maintenance", now=NOW, force=True)["ran"]


def test_the_crawler_waits_while_the_radar_scans(monkeypatch):
    called = []
    monkeypatch.setattr(worker, "radar_busy", lambda: True)
    monkeypatch.setattr(crawler, "run", lambda stores=None, now=None: called.append(stores) or {"ran": True})
    assert worker.run_source("shopify", now=NOW) == {"ran": False, "reason": "radar_busy"}
    assert worker.run_source("shopify", stores=5, now=NOW, force=True) == {"ran": True} and called == [5]


def test_radar_busy_reads_the_radars_lock(tmp_path, monkeypatch):
    import tools.radar_common as rc
    from tools import radar_worker

    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path / "radar")
    assert not worker.radar_busy()
    with radar_worker.cycle_lock() as held:
        assert held and worker.radar_busy()
    assert not worker.radar_busy()


def test_a_failing_source_is_reported_not_raised(monkeypatch):
    def broken(stores=None, now=None):
        raise RuntimeError("database disk image is malformed")

    monkeypatch.setattr(crawler, "run", broken)
    turn = worker.run_turn("shopify", now=NOW)
    assert turn["sources"] == {"shopify": {"ran": False, "reason": "error",
                                           "error": "RuntimeError: database disk image is malformed"}}
    assert worker.failed("shopify", turn["sources"]["shopify"]) is True


def test_a_second_worker_is_kept_out():
    from tools.radar_worker import file_lock

    with file_lock(worker.lock_path()) as held:
        assert held
        assert worker.run_turn(now=NOW) == {"ran": False, "reason": "busy"}
