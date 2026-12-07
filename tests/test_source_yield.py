"""tools/source_yield.py: each source's spend against what it brought Agent 1. No network."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tools.discovery_pool as dp
import tools.product_clusters as pc
import tools.radar_common as rc
import tools.radar_history as rh
import tools.score_calibration as sc
import tools.source_yield as sy
import tools.winning_score as ws

NOW = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
STATUS = {"cycle_start": "2026-12-06", "by_purpose": {"tiktok_shop": 1.2, "meta_ads_discovery": 0.4,
                                                       "instagram_hashtag": 0.3, "1688": 0.9, "trends": 0.1}}


def _obs(source, key, title, day=8):
    return {"source": source, "item_key": key, "observed_at": f"2026-12-{day:02d}T10:00:00+00:00", "category": "kitchen",
            "title": title, "price": 30.0, "url": f"https://x/{key}"}


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path)
    monkeypatch.setattr(rc, "load_radar_config", lambda: {})
    monkeypatch.setattr(dp, "mark_products_for_user", lambda *a, **k: None)
    rh.add_observations([
        _obs("tiktok_shop", "t1", "Manual Vegetable Chopper Slicer"),
        _obs("meta_ad", "https://drop.com/products/chopper", "Manual Vegetable Chopper Slicer"),
        _obs("amazon", "B0TABLE", "Fitted Black Tablecloth Rectangle"),
        _obs("amazon", "B0TABLE", "Fitted Black Tablecloth Rectangle", day=9),
        _obs("instagram_post", "r1", "Silicone Garlic Peeler Roller"),
        _obs("tiktok_shop", "t0", "Old Spinning Mop Bucket", day=1),  # before the cycle: not counted
    ])
    pc.update_clusters()
    with rh.connect() as conn:
        ids = {r["title"]: r["cluster_id"] for r in conn.execute("SELECT cluster_id, title FROM clusters")}
    chopper = ids["Manual Vegetable Chopper Slicer"]
    key = sc.record_shown([{"radar_cluster_id": chopper, "name": "Chopper"}], user_id="u")[0]
    sc.record_decisions({key: "approved"})

    def fake_score(cluster_ids, **k):
        out = {}
        for cid in cluster_ids:
            title = next(t for t, i in ids.items() if i == cid)
            margin = ws.PillarResult(score=60.0, available=True) if "Chopper" in title else ws.PillarResult()
            out[cid] = {"reject_reasons": ["brend"] if "Tablecloth" in title else [], "pillars": {"margin": margin}}
        return out

    monkeypatch.setattr(ws, "score_clusters", fake_score)
    return ids


def test_the_yield_of_each_source_since_the_cycle_started(world):
    rep = sy.report(now=NOW, status=STATUS)
    assert rep["since"] == "2026-12-06T00:00:00+00:00" and rep["spent_usd"] == 2.9
    rows = {r["source"]: r for r in rep["rows"]}
    shop = rows["tiktok_shop"]
    assert (shop["observations"], shop["clusters"], shop["passing"], shop["with_margin"]) == (1, 1, 1, 1)  # no mop
    assert shop["offered"] == shop["approved"] == 1 and shop["usd_per_passing"] == 1.2
    assert rows["meta_ad"]["approved"] == 1 and rows["meta_ad"]["usd_per_passing"] == 0.4  # the same chopper
    amazon = rows["amazon"]
    assert not amazon["paid"] and (amazon["observations"], amazon["items"], amazon["passing"]) == (2, 1, 0)
    assert rows["instagram_post"]["passing"] == 1 and rows["instagram_post"]["with_margin"] == 0
    assert rows["tiktok_video"]["clusters"] == 0 and rows["tiktok_video"]["usd_per_passing"] is None
    assert [x["spent_usd"] for x in rep["lookups"]] == [0.9, 0.1, 0.0]
    assert (rep["offered"], rep["approved"]) == (1, 1)

    table = sy.format_table(rep)
    assert "TikTok Shop" in table and "pulsuz" in table and "1688 şəkil axtarışı $0.90" in table


def test_without_a_cycle_the_last_30_days(world):
    rep = sy.report(now=NOW, status={"by_purpose": {}})
    assert rep["since"] == "2026-11-10T12:00:00+00:00"
    assert {r["source"]: r["observations"] for r in rep["rows"]}["tiktok_shop"] == 2  # the mop too


def test_the_endpoint_keeps_the_table_for_ten_minutes(monkeypatch):
    from fastapi.testclient import TestClient

    import webapp

    calls = []
    monkeypatch.setattr(sy, "report", lambda: calls.append(1) or {"since": "2026-12-06", "rows": []})
    monkeypatch.setattr(webapp, "_SOURCE_YIELD_CACHE", {})
    client = TestClient(webapp.app)
    assert client.get("/api/radar/source-yield").json() == {"success": True, "since": "2026-12-06", "rows": []}
    client.get("/api/radar/source-yield")
    assert len(calls) == 1
    client.get("/api/radar/source-yield?refresh=true")
    assert len(calls) == 2
