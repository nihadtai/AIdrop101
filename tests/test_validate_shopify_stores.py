"""scripts/validate_shopify_stores.py on fake store responses. No network."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import validate_shopify_stores as vs  # noqa: E402

NOW = datetime(2026, 12, 4, tzinfo=timezone.utc)


class _Response:
    def __init__(self, status, products):
        self.status_code = status
        self.headers = {"content-type": "application/json"}
        self._products = products

    def json(self):
        return {"products": self._products}


class _Http:
    def __init__(self, products, best_selling_status=200):
        self.products, self.best_selling_status = products, best_selling_status

    def get(self, url):
        if "best-selling" in url:
            return _Response(self.best_selling_status, self.products[:50])
        return _Response(200, self.products)


def _product(title, price, updated="2026-11-20T10:00:00Z", vendor="CJdropshipping"):
    return {"title": title, "vendor": vendor, "updated_at": updated, "created_at": "2025-01-01T00:00:00Z",
            "variants": [{"price": str(price)}, {"price": str(price + 5)}]}


def test_a_dropshipping_catalogue_passes():
    products = [_product(f"Portable Electric Lint Remover Model {i}", 29.99) for i in range(25)]
    res = vs.check_store("gadget-drop.com", _Http(products), now=NOW)
    assert res["verdict"] == "ok", res["checks"]
    assert res["price_share"] == 1.0 and res["supplier_share"] == 1.0 and res["recent_30d"] == 25


def test_a_brand_shop_fails_on_short_branded_titles_and_rate_limits():
    products = [_product(f"Glowly Tote {i}", 120, vendor="Glowly") for i in range(25)]
    res = vs.check_store("glowly.com", _Http(products, best_selling_status=429), now=NOW)
    assert res["verdict"] == "fail"
    assert not res["checks"]["best_selling"] and not res["checks"]["price"] and not res["checks"]["generic"]


def test_a_quiet_or_small_store_fails():
    old = [_product(f"Silicone Garlic Peeler Tube Set {i}", 19.0, updated="2025-06-01T00:00:00Z") for i in range(25)]
    assert not vs.check_store("quiet.com", _Http(old), now=NOW)["checks"]["active"]
    assert not vs.check_store("tiny.com", _Http(old[:5]), now=NOW)["checks"]["catalogue"]
