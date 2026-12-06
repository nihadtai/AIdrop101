"""Tests for Agent 1 (ProductResearchAgent) helpers, radar selection flow and the grounding gate. No network."""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import agents.product_research as pr
import tools.discovery_pool as dp
import tools.winning_score as ws
from agents.base import BaseAgent


# ── sourcing query / chinese keywords / video filter ──────────────────────────

@pytest.mark.parametrize(
    "english_name, raw_query, expected",
    [
        ("3-in-1 Foldable Wireless Charger", "", "Wireless Charger"),
        ("Magnetic Levitation Moon Lamp", "", "Levitation Moon Lamp"),
        ("Portable Neck Fan", "portable bladeless neck fan for summer travel", "neck fan"),
        ("Car Phone Holder with Wireless Charging", "", "Car Phone Holder"),
        ("LED/UV Nail Lamp", "", "Nail Lamp"),
        ("Wall-Mounted Electric Vegetable Chopper", "", "Vegetable Chopper"),
        ("Wireless Earbuds", "", "Wireless Earbuds"),
        ("Pet Hair Remover Roller", "pet hair remover", "pet hair remover"),
    ],
)
def test_extract_sourcing_query_keeps_head_noun(english_name, raw_query, expected):
    assert pr._extract_sourcing_query(english_name, raw_query) == expected


@pytest.mark.parametrize(
    "zh, en, expected",
    [
        ("便携式 迷你 榨汁杯 USB", "Portable Blender", "USB 榨汁杯"),
        ("磁吸无线充, 车载支架", "", "磁吸无线充 车载支架"),
        ("RGB 拾音灯", "", "RGB 拾音灯"),
        ("", "Electric Air Duster", "电动除尘枪"),
        ("magnetic charger", "wireless charger", "三合一无线充"),
        ("", "Garlic Press", ""),  # never send an English phrase to 1688
        ("便携式 迷你", "", ""),
    ],
)
def test_clean_chinese_keywords(zh, en, expected):
    assert pr._clean_chinese_keywords(zh, english_name=en) == expected


@pytest.mark.parametrize(
    "url, ok",
    [
        ("https://www.tiktok.com/@realshop/video/7351234567890", True),
        ("https://cdn.example.com/ad.mp4?sig=1", True),
        ("https://example.com/fake-page", False),
        ("https://www.tiktok.com/search?q=lamp", False),
        ("https://www.tiktok.com/@x/video/12", False),
        ("", False),
    ],
)
def test_is_direct_video_url(url, ok):
    assert pr._is_direct_video_url(url) is ok


def test_saturated_filter():
    assert pr._is_saturated({"english_name": "Magnetic Levitation Moon Lamp"})
    assert pr._is_saturated({"english_name": "Self-Stirring Coffee Mug"})
    assert pr._is_saturated({"english_name": "LED Light Therapy Face Mask"})
    assert not pr._is_saturated({"english_name": "Electric Oil Dispenser Bottle"})
    assert not pr._is_saturated({"english_name": "Face Mask Sheet"})


def test_saturated_and_viral_lists_come_from_config(monkeypatch):
    cfg = {
        "scoring": {"saturation": {"known_saturated": ["ice roller"]}},
        "agent1": {"viral_category_terms": {"ice roller": "冰敷滚轮"}},
    }
    monkeypatch.setattr(pr.radar_common, "load_radar_config", lambda: cfg)
    assert pr._is_saturated({"english_name": "Facial Ice Roller"})
    assert not pr._is_saturated({"english_name": "Magnetic Levitation Moon Lamp"})
    assert pr._clean_chinese_keywords("", english_name="Facial Ice Roller") == "冰敷滚轮"


@pytest.mark.parametrize("title, guess", [
    ("HydroJug Traveler - 32 oz Water Bottle", "HydroJug"),
    ("Crock-Pot® 7-Quart Slow Cooker", "Crock-Pot"),
    ("Dr. Elsey's Ultra Cat Litter", "Dr. Elsey's"),
    ("Sol de Janeiro Bum Bum Cream", "Sol de Janeiro"),
    ("LEVOIT Air Purifier for Home", "LEVOIT"),
    ("Portable Blender for Shakes", ""),
    ("2 Pack Silicone Lids", ""),
    ("Titanium Cutting Board", ""),
    ("Car Vacuum Cleaner Cordless", ""),
    ("", ""),
])
def test_brand_guess(title, guess):
    assert pr._brand_guess(title) == guess


# ── full run() with fake radar results, fake Gemini and an isolated pool DB ──

def _result(cid, title, query, score=60.0, multiple=4.0, reasons=(), confidence=0.75):
    evidence = [{"source": "amazon", "value": "rank 45->8", "url": f"https://amazon.com/dp/{cid}", "fetched_at": "t"}]
    pillars = {name: ws.PillarResult() for name in ("trend", "margin", "saturation", "ads")}
    pillars["velocity"] = ws.PillarResult(score=score, available=True, evidence=evidence)
    if multiple:
        pillars["margin"] = ws.PillarResult(score=80.0, available=True, details={
            "margin_multiple": multiple, "retail_price_usd": 39.99, "retail_source": "amazon_estimate",
            "cost_source": "1688", "landed_cost_usd": 6.0, "margin_verified": False,
        })
    else:
        pillars["margin"] = ws.PillarResult(details={"missing": "retail", "margin_verified": False})
    return {
        "cluster_id": cid, "title": title, "category": "kitchen", "query": query,
        "url": f"https://amazon.com/dp/{cid}", "image": f"https://img.example.com/{cid}.jpg", "pillars": pillars,
        "final": score, "confidence": confidence, "rank_key": score, "reject_reasons": list(reasons), "unfetched": [],
    }


def _copy(index, name, english_name):
    return {
        "index": index, "name": name, "english_name": english_name, "sourcing_search_query": english_name.lower(),
        "chinese_keywords": "便携式 测试器", "what_it_does": "Does x.", "wow_factor": "Wow y.", "description": "z",
        "target_audience": "home cooks",
    }


@pytest.fixture
def isolated_pool(tmp_path, monkeypatch):
    monkeypatch.setattr(dp, "POOL_DB_PATH", str(tmp_path / "pool.db"))
    monkeypatch.setattr(dp, "HISTORY_JSON_PATH", str(tmp_path / "history.json"))
    monkeypatch.setattr(pr.radar_common, "RADAR_DATA_DIR", tmp_path)  # calibration log
    # no network: no image search, no radar database
    monkeypatch.setattr(pr, "search_product_image", lambda *a, **k: "")
    monkeypatch.setattr(pr, "_is_reachable_image", lambda url: True)
    radar = [
        _result("cl_oil", "ACME Electric Oil Dispenser Bottle, 500ml", "oil dispenser bottle", 80, multiple=8.5),
        _result("cl_herb", "Herb Stripper Comb for Kale", "herb stripper comb", 70),
        _result("cl_lid", "Silicone Pot Lid Holder", "lid holder", 60),
    ]
    monkeypatch.setattr(ws, "rank_candidates", lambda category, **k: radar)
    monkeypatch.setattr(
        ws, "score_clusters", lambda ids, **k: {r["cluster_id"]: r for r in radar if r["cluster_id"] in ids}
    )
    return radar


def _make_agent(response) -> tuple[pr.ProductResearchAgent, list]:
    agent = pr.ProductResearchAgent(client=None, tools=[])
    calls: list = []

    async def fake_call(**kwargs):
        calls.append(kwargs)
        if isinstance(response, Exception):
            raise response
        return json.dumps(response)

    agent._call_gemini = fake_call  # type: ignore[assignment]
    return agent, calls


def _run(agent, user="u1"):
    return asyncio.run(agent.run({"user_id": user, "category": "kitchen", "rejected_products": []}))


def test_run_takes_radar_scores_and_llm_writes_only_copy(isolated_pool):
    agent, calls = _make_agent([
        _copy(1, "PourPerfect", "Electric Oil Dispenser"),
        _copy(2, "LeafOff", "Magnetic Moon Lamp"),  # drifted to another product
        _copy(3, "LidRest", "Pot Lid Holder"),
    ])
    first, second, third = _run(agent)["products"]
    assert len(calls) == 1 and calls[0]["use_google_search"] is False
    assert "score" not in json.dumps(calls[0]["response_schema"]["items"]["properties"])

    assert first["name"] == "PourPerfect" and first["winning_score"] == 80 and first["research_score"] == 80
    assert first["image_url"] == "https://img.example.com/cl_oil.jpg"
    assert first["estimated_margin_multiplier"] == 5.0 and first["margin_multiple"] == 8.5  # pricing is capped
    assert first["margin_source"] == "1688+amazon_estimate" and first["margin_verified"] is False
    assert "Herb" in second["english_name"] and second["name"] == "LeafOff"  # radar product keeps its identity
    assert second["estimated_margin_multiplier"] == 4.0 and second["radar_category"] == "kitchen"
    assert "trend_score" not in third

    # another user gets the same products from the pool without an LLM call
    agent2, calls2 = _make_agent([])
    res2 = _run(agent2, "u2")
    assert {p["radar_cluster_id"] for p in res2["products"]} == {"cl_oil", "cl_herb", "cl_lid"}
    assert calls2 == []


def test_llm_failure_falls_back_to_template(isolated_pool):
    res = _run(_make_agent(RuntimeError("quota"))[0])
    assert [p["copy_source"] for p in res["products"]] == ["template"] * 3
    assert res["products"][0]["name"] and res["products"][0]["what_it_does"]
    assert any("şablon" in log for log in res["logs"])


def test_fewer_candidates_are_not_filled_and_empty_radar_fails(isolated_pool):
    del isolated_pool[1:]
    res = _run(_make_agent([])[0])
    assert len(res["products"]) == 1
    assert any("yalnız 1" in log for log in res["logs"])
    # the same user has already seen the only candidate
    with pytest.raises(RuntimeError, match="radar skanı"):
        _run(_make_agent([])[0])


def test_candidates_without_a_margin_are_not_offered_and_the_log_says_why(isolated_pool):
    isolated_pool[1]["pillars"]["margin"] = ws.PillarResult(details={"missing": "retail"})
    isolated_pool[2]["final"] = 20.0  # below min_score
    res = _run(_make_agent([])[0])
    assert [p["radar_cluster_id"] for p in res["products"]] == ["cl_oil"]
    summary = next(log for log in res["logs"] if log.startswith("🔎"))
    assert "1 namizəddə satış qiyməti tapılmadı" in summary and "1 namizəddə bal aşağıdır" in summary
    assert any("marja 8.5x (təxmini)" in log for log in res["logs"])


def test_rejected_pool_items_are_dropped(isolated_pool):
    _run(_make_agent([])[0])
    for r in isolated_pool:
        r["reject_reasons"] = ["marja aşağıdır"]
    with pytest.raises(RuntimeError):
        _run(_make_agent([])[0], "u2")


def test_in_state_rejections_do_not_create_ledger_rows(isolated_pool):
    agent, _ = _make_agent([])
    asyncio.run(agent.run({"user_id": "u9", "category": "kitchen", "rejected_products": ["Köhnə AZ adı"]}))
    with dp._get_conn() as conn:
        rows = conn.execute("SELECT status FROM user_product_history WHERE user_id='u9'").fetchall()
    assert [r["status"] for r in rows] == ["shown"] * 3


def test_run_scores_for_the_users_market(isolated_pool, monkeypatch):
    seen = []
    for r in isolated_pool:
        r["market"] = "GB"
    monkeypatch.setattr(ws, "rank_candidates", lambda category, **k: seen.append(k.get("country")) or isolated_pool)
    agent, _ = _make_agent([])
    res = asyncio.run(agent.run({"user_id": "u1", "category": "kitchen", "target_country": "uk"}))
    assert seen == ["UK"]  # winning_score maps the UI code to ISO GB
    assert {p["market_country"] for p in res["products"]} == {"GB"}


def test_shown_products_go_to_the_calibration_log(isolated_pool):
    from tools import radar_history

    products = _run(_make_agent([])[0])["products"]
    assert all(len(p["score_decision_id"]) == 32 for p in products)
    with radar_history.connect() as conn:
        rows = conn.execute("SELECT cluster_id, position, final, decision FROM score_decisions ORDER BY position").fetchall()
    assert [tuple(r) for r in rows] == [("cl_oil", 1, 80.0, "shown"), ("cl_herb", 2, 70.0, "shown"), ("cl_lid", 3, 60.0, "shown")]


# ── approval message ─────────────────────────────────────────────────────────

def test_approval_message_shows_score_margin_and_links():
    from workflows.pipeline import _score_lines

    product = pr._score_fields(_result("cl_oil", "Oil Dispenser", "oil dispenser", 80, multiple=6.67, confidence=0.4))
    text = "\n".join(_score_lines(product))
    assert "Bal: 80/100" in text and "data əhatəsi: 40%" in text
    assert "Trend: data yoxdur" in text and "Reklam: data yoxdur" in text
    assert "satış $39.99 / maya $6.00 = 6.67x" in text and "təxmindir" in text
    assert "https://amazon.com/dp/cl_oil" in text
    assert _score_lines({"name": "old item"}) == ["📊 Bal: data yoxdur"]
    assert "🌍" not in text  # US market: nothing to say
    product["market_country"] = "GB"
    assert "🌍 Siqnal və qiymət: ABŞ · trend və çatdırılma: GB" in _score_lines(product)
    assert not any(line.startswith("📣") for line in _score_lines(product))

    product["pillars"]["ads"] = ws.PillarResult(score=92.0, available=True, evidence=[ws._ev(
        "meta_ads", "129 aktiv reklam (FB/IG), ən uzunu 87 gün", "https://www.facebook.com/ads/library/?q=oil")]).to_dict()
    lines = _score_lines(product)
    assert "📣 Reklam: 129 aktiv reklam (FB/IG), ən uzunu 87 gün" in lines and "Reklam: 92" in lines[1]
    assert "🔗 meta_ads: https://www.facebook.com/ads/library/?q=oil" in lines


def test_source_badges_one_per_place_with_links():
    from workflows.pipeline import _score_lines

    r = _result("cl_oil", "Oil Dispenser", "oil dispenser", 80, multiple=6.67)
    r["pillars"]["velocity"] = ws.PillarResult(score=70.0, available=True, evidence=[
        ws._ev("amazon", "movers: #3", "https://amazon.com/dp/cl_oil"),
        ws._ev("tiktok_video", "TikTok: 2 video, ən çoxu 1.2M baxış", "https://www.tiktok.com/@a/video/1"),
        ws._ev("instagram_post", "Instagram: 1 post", ""),
        ws._ev("meta_ad", "Meta reklamı: 4 aktiv reklam", "https://shop.com/products/oil"),
    ])
    r["pillars"]["ads"] = ws.PillarResult(score=60.0, available=True, details={"active_ads": 40}, evidence=[
        ws._ev("meta_ads", "40 aktiv reklam (FB/IG)", "https://www.facebook.com/ads/library/?q=oil")])
    product = pr._score_fields(r)
    assert [(b["label"], b["url"]) for b in product["source_badges"]] == [
        ("Amazon", "https://amazon.com/dp/cl_oil"), ("TikTok", "https://www.tiktok.com/@a/video/1"),
        ("Instagram", ""), ("Meta", "https://shop.com/products/oil"),   # Meta once: the discovery side
    ]
    assert pr._template_copy(r)["wow_factor"].startswith("Radar signals: seen on Amazon, TikTok, Instagram, Meta")

    lines = _score_lines(product)
    assert "🧭 Mənbələr: Amazon · TikTok · Instagram · Meta" in lines
    links = [line for line in lines if line.startswith("🔗")]
    assert links[:3] == ["🔗 amazon: https://amazon.com/dp/cl_oil", "🔗 tiktok_video: https://www.tiktok.com/@a/video/1",
                         "🔗 meta_ad: https://shop.com/products/oil"]
    assert "🔗 meta_ads: https://www.facebook.com/ads/library/?q=oil" in links and len(links) == len(set(links))

    # an Ad Library check alone is a Meta badge; a check without active ads is not
    only_ads = {"ads": r["pillars"]["ads"].to_dict()}
    assert [b["source"] for b in ws.source_badges(only_ads)] == ["meta_ads"]
    only_ads["ads"]["details"]["active_ads"] = 0
    assert ws.source_badges(only_ads) == [] and ws.source_badges({}) == []


# ── Google Search Grounding gate (agents/base.py) ─────────────────────────────

class _FakeModels:
    def __init__(self, fail_search_with: str | None = None):
        self.configs: list = []
        self.fail_search_with = fail_search_with

    async def generate_content(self, model, contents, config):
        self.configs.append(config)
        if self.fail_search_with and config.tools:
            raise RuntimeError(self.fail_search_with)
        return SimpleNamespace(text="[]", candidates=[])


class _Agent(BaseAgent):
    async def run(self, state):  # pragma: no cover
        return {}


def _agent_with(models: _FakeModels) -> _Agent:
    client = SimpleNamespace(aio=SimpleNamespace(models=models))
    return _Agent(client=client, use_google_search=True)


@pytest.fixture
def reset_gate(monkeypatch):
    monkeypatch.setattr(BaseAgent, "_search_disabled_until", 0.0)
    monkeypatch.setattr(BaseAgent, "_grounding_off_logged", False)


def test_grounding_disabled_sends_no_search_tool(reset_gate, monkeypatch):
    monkeypatch.setattr(BaseAgent, "search_grounding_enabled", staticmethod(lambda: False))
    models = _FakeModels()
    asyncio.run(_agent_with(models)._call_gemini_once("p", "s", None, True))
    assert len(models.configs) == 1
    assert not models.configs[0].tools


def test_grounding_429_starts_cooldown_then_recovers(reset_gate, monkeypatch):
    monkeypatch.setattr(BaseAgent, "search_grounding_enabled", staticmethod(lambda: True))
    models = _FakeModels(fail_search_with="429 RESOURCE_EXHAUSTED")
    agent = _agent_with(models)

    asyncio.run(agent._call_gemini_once("p", "s", None, True))
    assert BaseAgent._search_disabled_until > time.monotonic() + 500
    assert not BaseAgent.search_available()

    models.configs.clear()
    asyncio.run(agent._call_gemini_once("p", "s", None, True))
    assert all(not c.tools for c in models.configs)  # paused: no search attempt

    monkeypatch.setattr(BaseAgent, "_search_disabled_until", time.monotonic() - 1)
    models.fail_search_with = None
    models.configs.clear()
    asyncio.run(agent._call_gemini_once("p", "s", None, True))
    assert models.configs[0].tools  # cooldown over → search tried again


# ── thinking level, fallback models and the usage log (agents/base.py) ───────

import agents.base as base


class _ScriptedModels:
    """Records (model, config) per call; ``fail(model, config)`` returns an error text or None."""

    def __init__(self, fail=lambda model, config: None, usage=None):
        self.calls: list = []
        self.fail, self.usage = fail, usage

    async def generate_content(self, model, contents, config):
        self.calls.append((model, config))
        error = self.fail(model, config)
        if error:
            raise RuntimeError(error)
        return SimpleNamespace(text="[]", candidates=[], usage_metadata=self.usage)


def _plain_agent(models, **kw):
    return _Agent(client=SimpleNamespace(aio=SimpleNamespace(models=models)), **kw)


@pytest.fixture
def usage_log(tmp_path, monkeypatch):
    monkeypatch.setattr(base, "LLM_USAGE_PATH", tmp_path / "llm_usage.jsonl")
    monkeypatch.setattr(base, "fallback_models", lambda default=base.DEFAULT_FALLBACK_MODELS: list(default))
    return tmp_path / "llm_usage.jsonl"


def test_thinking_level_is_opt_in_and_for_gemini_3_only(usage_log):
    models = _ScriptedModels()
    asyncio.run(_plain_agent(models, model="gemini-3.5-flash-lite")._call_gemini_once("p", "s"))
    assert models.calls[0][1].thinking_config is None  # other agents keep the model default

    agent = pr.ProductResearchAgent(client=SimpleNamespace(aio=SimpleNamespace(models=models)))
    asyncio.run(agent._call_gemini_once("p", "s"))
    assert models.calls[-1][1].thinking_config.thinking_level == "MINIMAL"
    assert agent._thinking_config("gemini-flash-lite-latest") is None


def test_a_model_that_refuses_the_level_is_asked_again_without_it(usage_log):
    models = _ScriptedModels(fail=lambda m, c: "400 INVALID_ARGUMENT: thinking_level is not supported" if c.thinking_config else None)
    asyncio.run(_plain_agent(models, model="gemini-3.5-flash-lite", thinking_level="minimal")._call_gemini_once("p", "s"))
    assert [(m, c.thinking_config is None) for m, c in models.calls] == [
        ("gemini-3.5-flash-lite", False), ("gemini-3.5-flash-lite", True)
    ]


def test_fallback_models_come_from_the_setting(monkeypatch, tmp_path):
    import config.settings as settings

    monkeypatch.setattr(base, "LLM_USAGE_PATH", tmp_path / "llm_usage.jsonl")
    monkeypatch.setattr(settings, "get_settings", lambda: SimpleNamespace(gemini_fallback_models=" gemini-a, ,gemini-b "))
    assert base.fallback_models() == ["gemini-a", "gemini-b"]
    models = _ScriptedModels(fail=lambda m, c: "503 UNAVAILABLE")
    with pytest.raises(RuntimeError):
        asyncio.run(_plain_agent(models, model="gemini-main")._call_gemini_once("p", "s"))
    assert [m for m, _ in models.calls] == ["gemini-main", "gemini-a", "gemini-b"]

    monkeypatch.setattr(settings, "get_settings", lambda: SimpleNamespace(gemini_fallback_models=None))
    assert base.fallback_models() == list(base.DEFAULT_FALLBACK_MODELS)
    assert "gemini-3.1-flash-lite" in base.DEFAULT_FALLBACK_MODELS  # GA, not the preview
    assert base.fallback_models(base.TOOLS_FALLBACK_MODELS) == list(base.TOOLS_FALLBACK_MODELS)


def test_token_usage_is_logged(usage_log):
    usage = SimpleNamespace(prompt_token_count=120, candidates_token_count=80, thoughts_token_count=0, total_token_count=200)
    asyncio.run(_plain_agent(_ScriptedModels(usage=usage), name="ProductResearchAgent", model="gemini-x")._call_gemini_once("p", "s"))
    row = json.loads(usage_log.read_text(encoding="utf-8").strip())
    assert row["agent"] == "ProductResearchAgent" and row["model"] == "gemini-x"
    assert (row["prompt_tokens"], row["output_tokens"], row["thinking_tokens"], row["total_tokens"]) == (120, 80, 0, 200)


def test_missing_models_lists_what_the_key_cannot_use():
    client = SimpleNamespace(models=SimpleNamespace(list=lambda: [SimpleNamespace(name="models/gemini-a")]))
    assert base.missing_models(client, ["gemini-a", "gemini-b", "gemini-b"]) == ["gemini-b"]
