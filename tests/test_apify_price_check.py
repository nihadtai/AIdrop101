"""scripts/apify_price_check.py: every paid actor in the config is checked; a changed price fails. No network."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import tools.apify_adapter as aa
import tools.radar_common as rc
from tools.winning_score import load_scoring_config

spec = importlib.util.spec_from_file_location("apify_price_check", ROOT / "scripts" / "apify_price_check.py")
apc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(apc)


def _actors(node) -> set:
    """Every actor id named in a config tree ("actor", "backup_actor")."""
    if isinstance(node, dict):
        found = {v for k, v in node.items() if k in ("actor", "backup_actor") and isinstance(v, str) and v}
        return found.union(*(_actors(v) for v in node.values())) if node else found
    if isinstance(node, list):
        return set().union(*(_actors(v) for v in node)) if node else set()
    return set()


def test_every_configured_actor_has_a_price_check():
    configured = _actors(rc.load_radar_config()) | _actors(load_scoring_config())
    checked = {actor for _, actor, _ in apc._checks() if actor}
    assert configured and configured <= checked, f"no price check for {sorted(configured - checked)}"


class _Resp:
    def __init__(self, data):
        self._data = data

    def json(self):
        return {"data": self._data}


@pytest.fixture
def apify(monkeypatch):
    """Apify answers with exactly the configured prices on the BRONZE tier; ``prices`` can be changed."""
    prices = {
        actor: {event: price for _, price, event in checks}
        for _, actor, checks in apc._checks() if actor
    }
    fetched = []

    def fake_get(url, **kw):
        if url.endswith("/users/me"):
            return _Resp({"plan": {"tier": "BRONZE"}})
        actor = url.rsplit("/acts/", 1)[1]
        fetched.append(actor)
        events = {e: {"eventTieredPricingUsd": {"BRONZE": {"tieredEventPriceUsd": p}}} for e, p in prices[actor].items()}
        return _Resp({"pricingInfos": [{"pricingModel": "PAY_PER_EVENT", "pricingPerEvent": {"actorChargeEvents": events}}]})

    monkeypatch.setattr(aa, "get_token", lambda: "token")
    monkeypatch.setattr(apc.httpx, "get", fake_get)
    return {"prices": prices, "fetched": fetched}


def test_matching_prices_pass_and_a_changed_one_fails(apify, capsys):
    assert apc.main() == 0
    assert set(apify["fetched"]) == set(apify["prices"])
    assert "Hamısı uyğundur." in capsys.readouterr().out

    tag = next(a for a in apify["prices"] if "tiktok-hashtag" in a)
    apify["prices"][tag]["result"] = 0.003
    assert apc.main() == 1
    out = capsys.readouterr().out
    assert "DIF tiktok.hashtag.per_result_usd: config 0.002 | Apify 0.003" in out and "1 qiymət fərqlidir" in out


def test_no_token_means_no_requests(monkeypatch):
    monkeypatch.setattr(aa, "get_token", lambda: "")
    monkeypatch.setattr(apc.httpx, "get", lambda *a, **k: pytest.fail("no request without a token"))
    assert apc.main() == 2
