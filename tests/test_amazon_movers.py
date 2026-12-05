"""Amazon Movers & Shakers via Apify: row mapping, cache/TTL, movement analysis, budget guard. No network."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tools.amazon_movers as am
import tools.amazon_tracker as at
import tools.apify_adapter as aa
import tools.radar_common as rc
import tools.trend_tools as tt


def _row(asin: str, position: int, title: str = "Silicone Garlic Peeler Tube") -> dict:
    return {
        "asin": asin, "position": position, "title": title, "price": {"value": 19.99, "currency": "$"},
        "stars": 4.6, "reviewsCount": 80, "thumbnailImage": "https://m.media-amazon.com/images/I/x.jpg",
        "listType": "movers", "categoryName": "Movers & Shakers",
    }


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path)
    monkeypatch.setattr(rc, "load_radar_config", lambda: {})
    monkeypatch.setattr(aa, "get_token", lambda: "test-token")
    batches: list = []
    calls: list = []

    def fake_run(actor_id, run_input, **kw):
        calls.append(run_input)
        batch = batches.pop(0)
        if isinstance(batch, Exception):
            raise batch
        return batch

    monkeypatch.setattr(aa, "run_actor", fake_run)
    return tmp_path, batches, calls


def _age_snapshot(tmp_path: Path, hours: float, key: str = "kitchen__movers-and-shakers") -> None:
    path = tmp_path / "amazon" / f"{key}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    old = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    data["fetched_at"] = data["last_attempt_at"] = old
    path.write_text(json.dumps(data), encoding="utf-8")


def test_normalise_row():
    item = am.normalise_row(_row("B0AAAAAAA1", 4), "https://www.amazon.com")
    assert item["rank"] == 4 and item["price"] == 19.99 and item["pct_change"] is None
    assert item["url"] == "https://www.amazon.com/dp/B0AAAAAAA1"
    assert am.normalise_row({"asin": "bad", "title": "x"}, "m") is None
    fallback = {**_row("B0AAAAAAA1", 1), "listType": "bestseller", "categoryName": "Best Sellers in Kitchen"}
    assert am.normalise_row(fallback, "m") is None


def test_cache_then_movement_analysis(env):
    tmp_path, batches, calls = env
    batches.append([_row("B0AAAAAAA1", 1), _row("B0BBBBBBB2", 9)])
    first = am.get_movers("kitchen")
    assert first["ok"] and first["previous_items"] is None
    assert calls[0]["startUrls"] == [{"url": "https://www.amazon.com/gp/movers-and-shakers/kitchen"}]
    assert not any(m["is_new_entry"] for m in am.analyze(first))  # baseline has no "new" entries

    assert am.get_movers("kitchen")["fresh_fetch"] is False and len(calls) == 1  # within TTL: no charge

    _age_snapshot(tmp_path, 25)
    batches.append([_row("B0BBBBBBB2", 2), _row("B0CCCCCCC3", 5)])
    moved = {m["asin"]: m for m in am.analyze(am.get_movers("kitchen"))}
    assert moved["B0BBBBBBB2"]["rank_change"] == 7
    assert moved["B0BBBBBBB2"]["previous_movers_rank"] == 9
    assert moved["B0CCCCCCC3"]["is_new_entry"] is True
    assert len(calls) == 2


def test_failure_serves_recent_cache_and_backs_off(env):
    tmp_path, batches, calls = env
    batches.append([_row("B0AAAAAAA1", 1)])
    am.get_movers("kitchen")
    _age_snapshot(tmp_path, 25)
    batches.append(aa.ApifyError("boom"))
    res = am.get_movers("kitchen")
    assert res["ok"] and res["error"] == "boom"
    am.get_movers("kitchen")
    assert len(calls) == 2  # retry_after_hours: not paid again

    _age_snapshot(tmp_path, 100)  # beyond max_stale_hours, and backoff expired
    batches.append(aa.ApifyError("boom again"))
    assert am.get_movers("kitchen")["ok"] is False


def test_not_configured_makes_no_call(env, monkeypatch):
    _, _, calls = env
    monkeypatch.setattr(aa, "get_token", lambda: "")
    res = am.get_movers("kitchen")
    assert res["ok"] is False and res["error"] == "apify_not_configured" and calls == []


def test_tracker_uses_actor_for_movers(env, monkeypatch):
    _, batches, _ = env
    monkeypatch.setattr(at, "load_radar_config", lambda: {})
    scraped: list = []

    def fake_page(category, list_type, http, marketplace="https://www.amazon.com"):
        scraped.append(list_type)
        return {"ok": False, "items": [], "error": "skip"}

    monkeypatch.setattr(at, "fetch_category_list", fake_page)
    batches.append([_row("B0AAAAAAA1", 3)])
    rep = at.run_scan(categories=["kitchen"], top_n=10)
    assert scraped == ["bestsellers", "new-releases"]  # movers is not scraped
    assert rep["signals"][0]["origin"] == "amazon:kitchen:movers-and-shakers"
    assert any("Movers" in r for r in rep["signals"][0]["reasons"])


def test_agent_tool_includes_movers(env, monkeypatch):
    _, batches, calls = env
    monkeypatch.setattr(tt, "REPORTS_DIR", env[0] / "reports")
    monkeypatch.setattr(tt, "AMAZON_SNAPSHOT_DIR", env[0] / "amazon")
    batches.append([_row("B0AAAAAAA1", 1), _row("B0BBBBBBB2", 2, "Ninja Blender Pro")])
    monkeypatch.setattr(tt, "load_radar_config", lambda: {"amazon": {"exclude_brands": ["ninja"]}})
    data = json.loads(tt.search_amazon_bestsellers("kitchen gadgets cooking tools"))
    assert [m["asin"] for m in data["movers_and_shakers"]] == ["B0AAAAAAA1"]
    # a generic request only reads cached lists
    json.loads(tt.search_amazon_bestsellers("viral trending products"))
    assert len(calls) == 1


def test_budget_guard_and_ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path)
    monkeypatch.setattr(rc, "load_radar_config", lambda: {"apify": {"monthly_budget_usd": 0.05}})
    monkeypatch.setattr(aa, "get_token", lambda: "secret-token")
    seen: dict = {}

    class _Resp:
        status_code = 201
        text = ""

        def json(self):
            return [{}] * 30

    def fake_post(url, **kw):
        seen.update(url=url, **kw)
        return _Resp()

    monkeypatch.setattr(aa.httpx, "post", fake_post)
    kw = dict(max_charge_usd=0.031, start_usd=0.001, per_result_usd=0.001)
    aa.run_actor("u~a", {}, **kw)
    assert "secret-token" not in seen["url"] and seen["headers"]["Authorization"] == "Bearer secret-token"
    assert aa.spent_this_month() == pytest.approx(0.031)
    with pytest.raises(aa.ApifyError):
        aa.run_actor("u~a", {}, **kw)  # 0.031 + 0.031 > 0.05
