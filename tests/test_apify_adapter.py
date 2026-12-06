"""Apify budget guard, run flow and ledger. No network: httpx is replaced by fakes."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tools.apify_adapter as aa
import tools.radar_common as rc

APIFY_CFG = {"monthly_budget_usd": 5.0, "reserve_usd": 0.5, "purpose_caps": {"1688": 3.0, "trends": 1.5, "movers": 0.0}}


class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload, self.status_code = payload, status
        self.text = json.dumps(payload)

    def json(self):
        return self.payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("bad", request=None, response=None)


def _limits(used, limit=5.0):
    return {"data": {
        "monthlyUsageCycle": {"startAt": "2026-11-06T00:00:00.000Z", "endAt": "2026-12-05T23:59:59.999Z"},
        "limits": {"maxMonthlyUsageUsd": limit},
        "current": {"monthlyUsageUsd": used},
    }}


@pytest.fixture
def apify(tmp_path, monkeypatch):
    """Token, config and data dir of a FREE account; ``state`` drives the fake API."""
    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path)
    monkeypatch.setattr(rc, "load_radar_config", lambda: {"apify": APIFY_CFG})
    monkeypatch.setattr(aa, "get_token", lambda: "tok")
    monkeypatch.setattr(aa, "_account_cache", {"at": 0.0, "data": None})
    state = {"used": 0.5, "limits_ok": True, "polls": [], "aborted": [], "items": [{"type": "x"}]}

    def fake_get(url, params=None, headers=None, timeout=None):
        assert headers == {"Authorization": "Bearer tok"}
        if url.endswith("/users/me"):
            return FakeResponse({"data": {"plan": {"id": "FREE"}}})
        if url.endswith("/users/me/limits"):
            if not state["limits_ok"]:
                raise httpx.ConnectError("down")
            return FakeResponse(_limits(state["used"]))
        if "/actor-runs/" in url:
            run = state["polls"].pop(0) if state["polls"] else {"id": "r", "status": "RUNNING"}
            return FakeResponse({"data": run})
        if "/datasets/" in url:
            return FakeResponse(state["items"])
        raise AssertionError(url)

    def fake_post(url, params=None, headers=None, json=None, timeout=None):
        assert headers == {"Authorization": "Bearer tok"} and "tok" not in url and "token" not in (params or {})
        if url.endswith("/abort"):
            state["aborted"].append(url)
            return FakeResponse({"data": {}})
        state["run_params"] = params
        return FakeResponse({"data": state["start"]})

    monkeypatch.setattr(aa.httpx, "get", fake_get)
    monkeypatch.setattr(aa.httpx, "post", fake_post)
    return state


def _ledger(tmp_dir):
    return json.loads((tmp_dir / "apify_usage.json").read_text(encoding="utf-8"))


def _run(**kw):
    args = dict(max_charge_usd=0.05, start_usd=0.01, per_result_usd=0.005, timeout_s=60, purpose="1688")
    args.update(kw)
    return aa.run_actor("crawleast~1688-image-search-scraper", {"imageUrls": ["u"]}, **args)


def test_run_records_the_real_cost_per_cycle_and_purpose(apify):
    apify["start"] = {"id": "r1", "status": "RUNNING"}
    apify["polls"] = [{"id": "r1", "status": "SUCCEEDED", "defaultDatasetId": "d1", "usageTotalUsd": 0.015}]
    assert _run() == [{"type": "x"}]
    assert apify["run_params"]["maxTotalChargeUsd"] == 0.05 and apify["run_params"]["waitForFinish"] == 60
    cycle = _ledger(rc.RADAR_DATA_DIR)["cycles"]["2026-11-06"]
    assert cycle == {"total": 0.015, "by_purpose": {"1688": 0.015}, "runs": 1, "end": "2026-12-05"}
    assert aa._account_cache["data"]["used"] == pytest.approx(0.515)  # counted until the next refresh


def test_charged_events_are_used_when_usage_is_not_final(apify):
    apify["start"] = {
        "id": "r2", "status": "SUCCEEDED", "defaultDatasetId": "d2", "usageTotalUsd": 0,
        "chargedEventCounts": {"apify-actor-start": 1, "apify-default-dataset-item": 3},
        "pricingInfo": {"pricingPerEvent": {"actorChargeEvents": {
            "apify-actor-start": {"eventPriceUsd": 0.00005},
            "apify-default-dataset-item": {"eventPriceUsd": 0.006},
        }}},
    }
    _run(purpose="trends")
    assert _ledger(rc.RADAR_DATA_DIR)["cycles"]["2026-11-06"]["by_purpose"]["trends"] == pytest.approx(0.01805)


def test_account_usage_blocks_a_run_over_budget(apify):
    apify["used"] = 4.47  # 4.47 + 0.05 > 5.00 - 0.50 reserve
    with pytest.raises(aa.ApifyError, match="büdcəsi dolub"):
        _run()


def test_purpose_cap_blocks_and_movers_is_off(apify):
    with pytest.raises(aa.ApifyError, match="'movers' limiti"):
        _run(purpose="movers", max_charge_usd=0.031)
    (rc.RADAR_DATA_DIR / "apify_usage.json").write_text(json.dumps(
        {"cycles": {"2026-11-06": {"total": 1.49, "by_purpose": {"trends": 1.49}, "runs": 9}}}), encoding="utf-8")
    with pytest.raises(aa.ApifyError, match="'trends' limiti"):
        _run(purpose="trends", max_charge_usd=0.02)


def test_ledger_stands_in_when_the_account_is_unreachable(apify):
    apify["limits_ok"] = False
    (rc.RADAR_DATA_DIR / "apify_usage.json").write_text(json.dumps({"2026-12": 0.13}), encoding="utf-8")  # old format
    status = aa.budget_status()
    assert status["source"] == "local_ledger" and status["used_usd"] == 0.0 and status["budget_usd"] == 5.0
    apify["start"] = {"id": "r3", "status": "SUCCEEDED", "defaultDatasetId": "d3", "usageTotalUsd": 0.015}
    _run()
    ledger = _ledger(rc.RADAR_DATA_DIR)
    assert ledger["legacy_months"] == {"2026-12": 0.13}
    assert sum(c["total"] for c in ledger["cycles"].values()) == 0.015


def test_a_run_that_does_not_finish_is_aborted_and_charged_at_the_cap(apify, monkeypatch):
    clock = iter(range(0, 10_000, 20))  # every look at the clock is 20 s later
    monkeypatch.setattr(aa.time, "monotonic", lambda: float(next(clock)))
    apify["start"] = {"id": "r4", "status": "RUNNING"}  # and every poll says RUNNING
    with pytest.raises(aa.ApifyError, match="vaxtı bitdi"):
        _run()
    assert apify["aborted"] and _ledger(rc.RADAR_DATA_DIR)["cycles"]["2026-11-06"]["total"] == 0.05


def test_failed_run_raises_and_records_its_cost(apify):
    apify["start"] = {"id": "r5", "status": "FAILED", "usageTotalUsd": 0.01}
    with pytest.raises(aa.ApifyError, match="FAILED"):
        _run()
    assert _ledger(rc.RADAR_DATA_DIR)["cycles"]["2026-11-06"]["total"] == 0.01


def test_no_token_means_no_run(apify, monkeypatch):
    monkeypatch.setattr(aa, "get_token", lambda: "")
    with pytest.raises(aa.ApifyError, match="APIFY_TOKEN"):
        _run()


def test_connection_check_shows_the_plan_the_cycle_and_the_caps(apify, monkeypatch):
    res = aa.connection_check()
    assert res["ok"] and res["plan"] == "FREE"
    assert "Apify planı: FREE · bu dövr $0.50 / $5.00 (ehtiyat $0.50)" in res["message"]
    assert "dövr 2026-11-06 – 2026-12-05" in res["message"] and "1688 $0.00/$3.00" in res["message"]

    apify["limits_ok"] = False  # wrong token or API down: the local ledger is shown, not ok
    monkeypatch.setattr(aa, "_account_cache", {"at": 0.0, "data": None})
    res = aa.connection_check()
    assert not res["ok"] and "cavab vermədi" in res["message"]

    monkeypatch.setattr(aa, "get_token", lambda: "")
    assert aa.connection_check() == {"ok": False, "message": "APIFY_TOKEN əskikdir."}


def test_a_run_reported_before_its_events_are_counted_is_charged_by_its_results(apify):
    # seen live: 61 ads billed $0.0443 while the finished run still said $0.0001 and one start event
    apify["start"] = {
        "id": "r3", "status": "SUCCEEDED", "defaultDatasetId": "d3", "usageTotalUsd": 0.0001,
        "chargedEventCounts": {"apify-actor-start": 1},
        "pricingInfo": {"pricingPerEvent": {"actorChargeEvents": {"apify-actor-start": {"eventPriceUsd": 0.00005}}}},
    }
    apify["items"] = [{"ad": i} for i in range(61)]
    _run(purpose="meta_ads_discovery", start_usd=0.00005, per_result_usd=0.00075)
    spent = _ledger(rc.RADAR_DATA_DIR)["cycles"]["2026-11-06"]["by_purpose"]["meta_ads_discovery"]
    assert spent == pytest.approx(0.00005 + 61 * 0.00075)
