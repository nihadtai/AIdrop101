"""tools/shopify_store_validator.py: discovered dropship stores. No network: stores are faked."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tools.radar_common as rc
import tools.shopify_store_validator as ssv
import tools.shopify_tracker as st

NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)


class _Response:
    def __init__(self, status, products):
        self.status_code, self._products = status, products
        self.headers = {"content-type": "application/json"}

    def json(self):
        return {"products": self._products}


class _Stores:
    """domain -> product list; an unknown domain answers 404."""

    def __init__(self, stores):
        self.stores, self.checked = stores, []

    def get(self, url):
        domain = url.split("/")[2]
        if "best-selling" not in url:
            self.checked.append(domain)
        products = self.stores.get(domain)
        return _Response(200, products[:50] if "best-selling" in url else products) if products else _Response(404, [])


def _product(title, price=24.99, vendor="CJdropshipping", updated="2026-11-30T10:00:00Z"):
    return {"title": title, "vendor": vendor, "updated_at": updated, "variants": [{"price": str(price)}]}


def _dropship(noun="Vegetable Chopper", n=25):
    return [_product(f"Portable Electric {noun} Model {i}") for i in range(n)]


@pytest.fixture
def radar(tmp_path, monkeypatch):
    cfg = {"shopify": {
        "stores": ["brand-shop.com"], "categories": {"kitchen": ["brand-shop.com"], "pet": []},
        "dropship_stores": ["Manual-Drop.com"],
        "discovery": {"max_discovered_per_category": 2, "max_checks_per_run": 5},
    }}
    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path)
    monkeypatch.setattr(rc, "load_radar_config", lambda: cfg)
    return cfg


def _cand(domain, category="kitchen"):
    return {"domain": domain, "category": category, "ad_started": "2026-10-01T00:00:00+00:00",
            "ad_url": f"https://{domain}/products/x", "page_name": domain}


def test_domain_rules():
    assert ssv.normalise_domain("https://www.Chop-Shop.com/products/x?y=1") == "chop-shop.com"
    assert ssv.normalise_domain("m.acssart.com") == "acssart.com"
    assert ssv.normalise_domain("not a host") == ""
    assert not ssv.is_candidate_domain("amazon.com") and not ssv.is_candidate_domain("smile.amazon.com")
    assert ssv.is_candidate_domain("fbshop.com") and ssv.is_candidate_domain("metalworks.com")


def test_category_guess_needs_matching_titles():
    kitchen = ["Garlic Press for Kitchen", "Coffee Mug Warmer", "Glass Water Bottle", "Throw Blanket"]
    assert ssv.guess_category(kitchen, "kitchen") == "kitchen"
    assert ssv.guess_category(kitchen, "pet") == "kitchen"  # the titles' clear leader
    assert ssv.guess_category(["Chocolate Chip Cookie Tin", "Brownie Gift Box"], "kitchen") == ""


def test_new_dropship_advertisers_are_kept_and_others_rejected(radar):
    stores = _Stores({
        "chop-drop.com": _dropship("Kitchen Chopper"),
        "glowly.com": [_product(f"Glowly Tote {i}", 120, vendor="Glowly") for i in range(25)],
    })
    out = ssv.consider_candidates(
        [_cand("chop-drop.com"), _cand("glowly.com"), _cand("amazon.com"), _cand("brand-shop.com"), _cand("chop-drop.com")],
        http=stores, now=NOW,
    )
    assert out["added"] == ["chop-drop.com"] and out["rejected"] == 1 and out["candidates"] == 2
    assert stores.checked == ["chop-drop.com", "glowly.com"]  # marketplaces and configured stores are not read
    data = ssv.load_discovered()
    assert data["stores"]["chop-drop.com"]["category"] == "kitchen"
    assert data["stores"]["chop-drop.com"]["validator"]["supplier_share"] == 1.0
    assert "price" in data["rejected"]["glowly.com"]["failed"]

    # a rejected store is not read again within revalidate_days; a kept one only gets its ad date moved
    again = ssv.consider_candidates([_cand("glowly.com"), _cand("chop-drop.com")], http=stores, now=NOW + timedelta(days=3))
    assert again["checked"] == 0 and stores.checked == ["chop-drop.com", "glowly.com"]
    assert ssv.load_discovered()["stores"]["chop-drop.com"]["last_ad_seen"].startswith("2026-12-09")


def test_category_limit(radar):
    stores = _Stores({f"drop{i}.com": _dropship("Kitchen Chopper") for i in range(3)})
    out = ssv.consider_candidates([_cand(f"drop{i}.com") for i in range(3)], http=stores, now=NOW)
    assert len(out["added"]) == 2 and out["skipped_full"] == 1
    assert ssv.discovered_domains("kitchen") == ["drop0.com", "drop1.com"]


def test_refresh_drops_stores_without_ads_or_failing_again(radar):
    stores = _Stores({d: _dropship("Kitchen Chopper") for d in ("a-drop.com", "b-drop.com", "c-drop.com")})
    radar["shopify"]["discovery"]["max_discovered_per_category"] = 5
    ssv.consider_candidates([_cand("a-drop.com"), _cand("b-drop.com")], http=stores, now=NOW)
    ssv.consider_candidates([_cand("c-drop.com")], http=stores, now=NOW + timedelta(days=20))
    stores.stores["b-drop.com"] = _dropship("Kitchen Chopper", n=5)  # shrank: fails the catalogue check

    out = ssv.refresh(http=stores, now=NOW + timedelta(days=31))
    # a-drop and b-drop: no ad for 31 days; c-drop: ad 11 days ago, checked 11 days ago
    assert sorted(out["removed"]) == ["a-drop.com", "b-drop.com"] and out["rechecked"] == 0
    assert ssv.discovered_domains() == ["c-drop.com"]
    assert ssv.load_discovered()["rejected"]["a-drop.com"]["failed"] == ["no_ads"]

    ssv.consider_candidates([_cand("c-drop.com")], http=stores, now=NOW + timedelta(days=45))
    stores.stores["c-drop.com"] = _dropship("Kitchen Chopper", n=5)
    out = ssv.refresh(http=stores, now=NOW + timedelta(days=51))
    assert out == {"removed": ["c-drop.com"], "rechecked": 1}


def test_discovered_stores_are_scanned_as_dropship_stores(radar, monkeypatch):
    stores = _Stores({"chop-drop.com": _dropship("Kitchen Chopper")})
    ssv.consider_candidates([_cand("chop-drop.com")], http=stores, now=NOW)
    assert ssv.dropship_domains() == {"manual-drop.com", "chop-drop.com"}

    seen = {}

    def fake_fetch(domain, http, cfg):
        seen[domain] = set(cfg["dropship_stores"])
        return {"domain": domain, "ok": False, "error": "offline", "products": [], "best_selling_ids": []}

    monkeypatch.setattr(st, "load_radar_config", lambda: radar)
    monkeypatch.setattr(st, "fetch_store", fake_fetch)
    monkeypatch.setattr(st, "write_report", lambda source, report: Path("x"))
    st.run_scan(category="kitchen")
    assert set(seen) == {"brand-shop.com", "chop-drop.com"}
    assert "chop-drop.com" in seen["chop-drop.com"]

    assert ssv.remove("chop-drop.com") and ssv.discovered_domains() == []
    assert json.loads((rc.RADAR_DATA_DIR / "discovered_stores.json").read_text(encoding="utf-8"))["rejected"][
        "chop-drop.com"]["failed"] == ["removed_by_user"]
