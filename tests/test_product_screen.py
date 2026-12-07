"""Agent 1's dropship-fit screen (Gemini, faked here): answers, cache, examples, use in the selection."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tools.economics_config as ec
import tools.product_clusters as pc
import tools.product_screen as ps
import tools.radar_common as rc
import tools.radar_history as rh
import tools.score_calibration as sc
import tools.scoring_data as sd
import tools.source_1688 as s1688
import tools.winning_score as ws

NOW = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
CFG = ws.DEFAULTS["screen"]


@pytest.fixture
def radar_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path)
    monkeypatch.setattr(rc, "load_radar_config", lambda: {})
    monkeypatch.setattr(ec, "ECONOMICS_PATH", tmp_path / "no_economics.json")
    monkeypatch.setattr(sd, "count_users_shown", lambda titles: {t: 0 for t in titles})
    return tmp_path


def _cand(cid, title, *, unfetched=("1688",), price=34.0, source="amazon"):
    pillars = {k: ws.PillarResult() for k in ("velocity", "trend", "margin", "saturation", "ads")}
    pillars["velocity"] = ws.PillarResult(score=70.0, available=True, evidence=[{"source": source, "value": "x"}])
    pillars["margin"] = ws.PillarResult(details={"missing": "supplier", "retail_price_usd": price})
    return {"cluster_id": cid, "title": title, "category": "kitchen", "query": title.lower(), "pillars": pillars,
            "final": 70.0, "confidence": 0.5, "rank_key": 70.0, "reject_reasons": [], "unfetched": list(unfetched)}


class FakeLLM:
    def __init__(self, answers):
        self.answers, self.prompts = answers, []

    def __call__(self, prompt, system, schema):
        self.prompts.append(prompt)
        if isinstance(self.answers, Exception):
            raise self.answers
        ids = [json.loads(line)["id"] for line in prompt.split("\n") if line.startswith("{")]
        return json.dumps({"products": [{"id": i, **self.answers[i]} for i in ids if i in self.answers]})


GOOD = {"fit": 82, "flags": [], "name": "Manual Vegetable Chopper", "keyword": "Vegetable Chopper!"}
BAD = {"fit": 20, "flags": ["commodity", "brand_or_licensed", "made_up"], "name": "Tablecloth", "keyword": "tablecloth"}


def test_answers_are_cleaned_and_cached(radar_dir):
    llm = FakeLLM({"c1": GOOD, "c2": BAD})
    cands = [_cand("c1", "Manual Vegetable Chopper"), _cand("c2", "HOMEPEAK Black Tablecloth")]
    got = ps.screen(cands, CFG, llm=llm, examples={})
    assert got["c1"] == {"fit": 82, "flags": [], "name": "Manual Vegetable Chopper", "keyword": "vegetable chopper"}
    assert got["c2"]["flags"] == ["commodity", "brand_or_licensed"] and got["c2"]["keyword"] == ""  # one word: none
    line = json.loads(llm.prompts[0].split("\n")[1])
    assert line == {"id": "c1", "title": "Manual Vegetable Chopper", "category": "kitchen", "price_usd": 34.0,
                    "seen_on": ["Amazon"]}

    assert ps.screen(cands, CFG, llm=FakeLLM(RuntimeError("asked again")), examples={}) == got  # cached
    renamed = _cand("c1", "Electric Vegetable Chopper")  # a new title is a new question
    assert ps.screen([renamed], CFG, llm=FakeLLM({}), examples={}) == {}


def test_a_failed_batch_stays_unscreened(radar_dir):
    assert ps.screen([_cand("c1", "Chopper")], CFG, llm=FakeLLM(RuntimeError("quota")), examples={}) == {}
    assert ps.screen([_cand("c1", "Chopper")], CFG, llm=FakeLLM({"c1": GOOD}), examples={})["c1"]["fit"] == 82


def test_without_a_key_only_the_cache_is_used(radar_dir):
    # tests/conftest.py: no key and no Gemini
    assert ps.screen([_cand("c1", "Chopper")], CFG) == {}


def test_reject_reason():
    assert ps.reject_reason(None, 50) == "" and ps.reject_reason({"fit": 50, "flags": []}, 50) == ""
    assert ps.reject_reason({"fit": 20, "flags": ["commodity", "brand_or_licensed"]}, 50) == (
        "dropship üçün uyğun deyil (uyğunluq 20: adi məhsul, brend/lisenziya)")
    brand = {"fit": 65, "flags": ["brand_or_licensed"]}  # a well-liked tumbler is still someone's brand
    assert ps.reject_reason(brand, 50) == ""
    assert ps.reject_reason(brand, 50, ws.DEFAULTS["screen"]["drop_flags"]) == (
        "dropship üçün uyğun deyil (uyğunluq 65: brend/lisenziya)")
    assert ps.reject_reason({"fit": 65, "flags": ["regulated"]}, 50, ["brand_or_licensed", "adult"]) == ""


def test_examples_come_from_approvals_and_reasoned_rejections_only(radar_dir):
    shown = [{"radar_cluster_id": f"c{i}", "name": t} for i, t in enumerate(
        ["Pet Hair Remover", "Fitted Tablecloth", "Snoopy Mug", "Garlic Press", "Pee Pads"])]
    ids = sc.record_shown(shown, user_id="u")
    sc.record_decisions({ids[0]: "approved", ids[1]: "rejected", ids[2]: "brand", ids[3]: "rejected", ids[4]: "rejected"})
    sc.record_reasons({ids[1]: "commodity", ids[4]: "not_a_reason"})
    ex = sc.decision_examples()
    assert ex["good"] == ["Pet Hair Remover"]
    assert sorted(ex["bad"]) == [("Fitted Tablecloth", "commodity"), ("Snoopy Mug", "brand")]  # plain rejections: none

    llm = FakeLLM({"c9": GOOD})
    ps.screen([_cand("c9", "Chopper")], CFG, llm=llm)  # examples read from the decisions
    assert "- approved: Pet Hair Remover" in llm.prompts[0]
    assert "- rejected, an ordinary product sold everywhere: Fitted Tablecloth" in llm.prompts[0]
    assert "Garlic Press" not in llm.prompts[0]


def test_unfit_candidates_leave_the_queue_before_any_lookup(monkeypatch, radar_dir):
    ranked = [_cand("bad", "HOMEPEAK Black Tablecloth"), _cand("good", "Manual Vegetable Chopper"),
              _cand("brand", "BruMate Era Tumbler"), _cand("unseen", "Silicone Garlic Peeler")]
    llm = FakeLLM({"bad": BAD, "good": GOOD, "brand": {**GOOD, "fit": 70, "flags": ["brand_or_licensed"],
                                                      "keyword": "tumbler with handle"}})
    monkeypatch.setattr(ps, "is_available", lambda: True)
    monkeypatch.setattr(ps, "_default_llm", lambda model: llm)
    monkeypatch.setattr(ws, "rank_candidates", lambda *a, **k: ranked)
    fetched = []

    def fake_enrich(ids, **k):
        fetched.append(list(ids))
        return {cid: {**next(r for r in ranked if r["cluster_id"] == cid), "unfetched": [],
                      "pillars": {**next(r for r in ranked if r["cluster_id"] == cid)["pillars"],
                                  "margin": ws.PillarResult(score=60.0, available=True)}} for cid in ids}

    monkeypatch.setattr(ws, "enrich_clusters", fake_enrich)
    sel = ws.select_candidates("kitchen")
    assert fetched == [["good", "unseen"]]  # the tablecloth and the brand cost nothing
    assert [d["cluster_id"] for d in sel.dropped[:2]] == ["bad", "brand"]
    assert all(d["reasons"][0].startswith("dropship üçün uyğun deyil") for d in sel.dropped[:2])
    assert next(r for r in sel.picked if r["cluster_id"] == "good")["keyword"] == "vegetable chopper"


def _amazon(days_ago, rank):
    return {"source": "amazon", "item_key": "B0CHOPPER1", "list_type": "bestsellers", "category": "kitchen",
            "observed_at": (NOW - timedelta(days=days_ago)).isoformat(), "origin": "amazon:kitchen:bestsellers",
            "rank": rank, "reviews": 100, "price": 26.0, "title": "Kitchen Chopper Pro 2000 Slicer Dicer Set",
            "url": "https://www.amazon.com/dp/B0CHOPPER1", "image": "https://img/c.jpg"}


def test_the_trend_searches_the_screened_keyword(radar_dir, monkeypatch):
    rh.add_observations([_amazon(7, 25), _amazon(0, 8)])
    pc.update_clusters()
    with rh.connect() as conn:
        cid, title = conn.execute("SELECT cluster_id, title FROM clusters").fetchone()
    ps.screen([{**_cand(cid, title)}], CFG, llm=FakeLLM({cid: GOOD}), examples={})
    monkeypatch.setattr(s1688, "_fx_cny_per_usd", lambda: 7.0)
    terms = []

    def fake_run(actor, run_input, **kw):
        if "trends" in actor:
            terms.extend(run_input["searchTerms"])
            return [{"searchTerm": t, "interestOverTime_timelineData": []} for t in run_input["searchTerms"]]
        return [{"type": "imageResult", "status": "OK", "results": [
            {"offerId": str(i), "priceYuan": p, "moq": 2} for i, p in enumerate((14, 21, 28))]}]

    monkeypatch.setattr(sd.apify_adapter, "run_actor", fake_run)
    out = ws.score_clusters([cid], enrich=True, fetch_ads=False, now=NOW)[cid]
    assert terms == ["vegetable chopper"] and out["keyword"] == "vegetable chopper"
    assert out["query"] != "vegetable chopper"  # the supplier search keeps the title's words
    assert out["screen"]["fit"] == 82
