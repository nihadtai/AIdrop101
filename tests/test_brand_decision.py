"""The "Brenddir" decision on the product approval screen. No network, no LLM."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tools.brand_blocklist as bb
import tools.discovery_pool as dp
import tools.radar_common as rc
import workflows.pipeline as wp


@pytest.fixture
def marked(tmp_path, monkeypatch):
    """Blocklist in a temporary folder; the products the pool would mark, recorded."""
    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path)
    calls = []
    monkeypatch.setattr(
        dp, "mark_products_for_user",
        lambda user_id, items, status: calls.append((user_id, [p["name"] for p in items], status)),
    )
    return calls


def _products():
    return [
        {"name": "Leak-Proof Jug", "radar_title": "HydroJug Traveler 32oz Water Bottle", "brand_guess": "HydroJug"},
        {"name": "Pepper Grinder", "radar_title": "Electric Salt and Pepper Grinder Set", "brand_guess": ""},
        {"name": "Big Jug", "radar_title": "HydroJug Pro 73 oz Bottle", "brand_guess": "HydroJug"},
    ]


def _decide(monkeypatch, products, decision):
    """Run the approval node with ``decision`` and return its update and the state after it."""
    monkeypatch.setattr(wp, "interrupt", lambda payload: decision)
    out = wp.human_approval_product({"user_id": "u1", "products": products, "human_approvals": []})
    state = {"user_id": "u1", "products": out.get("products", products), "human_approvals": out["human_approvals"]}
    return out, state


def test_the_term_is_blocked_and_every_shown_product_with_it_leaves(marked, monkeypatch):
    out, state = _decide(monkeypatch, _products(), {"decision": "brand_0", "brand_term": " HydroJug "})
    assert bb.load_terms() == ["hydrojug"]
    assert [p["name"] for p in out["products"]] == ["Pepper Grinder"]
    assert out["rejected_products"] == ["Leak-Proof Jug", "Big Jug"]
    assert marked == [("u1", ["Leak-Proof Jug", "Big Jug"], "rejected")]
    assert "'hydrojug' brend siyahısına əlavə edildi" in out["logs"][0]
    assert wp.route_after_product_approval(state) == "human_approval_product"


def test_the_guess_is_used_and_agent_1_searches_again_when_none_is_left(marked, monkeypatch):
    out, state = _decide(monkeypatch, _products()[:1], "brand_0")
    assert bb.load_terms() == ["hydrojug"]
    assert out["products"] == []
    assert wp.route_after_product_approval(state) == "reset_product_cycle"


def test_a_generic_word_is_not_blocked_but_the_product_still_leaves(marked, monkeypatch):
    out, state = _decide(monkeypatch, _products(), {"decision": "brand_1", "brand_term": "Electric"})
    assert bb.load_terms() == []
    assert [p["name"] for p in out["products"]] == ["Leak-Proof Jug", "Big Jug"]
    assert "qəbul olunmadı" in out["logs"][0]
    assert wp.route_after_product_approval(state) == "human_approval_product"


def test_other_decisions_route_as_before():
    for decision, node in (("approved_1", "sourcing"), ("research_0", "market_research"), ("rejected", "reset_product_cycle")):
        state = {"products": _products(), "human_approvals": [{"decision": decision}]}
        assert wp.route_after_product_approval(state) == node


def test_the_graph_reopens_the_approval_with_the_rest(marked, monkeypatch):
    from langgraph.types import Command

    async def fake_research(state):
        return {"products": _products()}

    monkeypatch.setattr(wp, "create_product_research_node", lambda **kw: fake_research)
    app = wp.build_pipeline(client=None)
    config = {"configurable": {"thread_id": "brand-flow"}}

    def shown():
        task = next(t for t in app.get_state(config).tasks if t.interrupts)
        return [p["name"] for p in task.interrupts[0].value["products"]]

    asyncio.run(app.ainvoke({"user_id": "u1"}, config))
    assert shown() == ["Leak-Proof Jug", "Pepper Grinder", "Big Jug"]

    asyncio.run(app.ainvoke(Command(resume={"decision": "brand_2", "brand_term": "HydroJug"}), config))
    assert shown() == ["Pepper Grinder"]
    assert bb.load_terms() == ["hydrojug"]
