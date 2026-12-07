"""Score calibration log: shown products, the user's decision, and the orders that followed."""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tools.binding_store as bs
import tools.discovery_pool as dp
import tools.radar_common as rc
import tools.radar_history as rh
import tools.score_calibration as sc
import workflows.pipeline as wp


@pytest.fixture
def radar_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path)
    monkeypatch.setattr(dp, "mark_products_for_user", lambda *a, **k: None)
    return tmp_path


def _product(cid, score, name=None, margin=4.0):
    return {
        "name": name or cid, "radar_cluster_id": cid, "radar_title": f"{cid} title", "radar_category": "kitchen",
        "market_country": "US", "winning_score": score, "score_confidence": 0.75, "margin_multiple": margin,
        "pillars": {"velocity": {"score": 70.0, "available": True}, "trend": {"score": 0.0, "available": False}},
    }


def _rows():
    with rh.connect() as conn:
        return {r["cluster_id"]: dict(r) for r in conn.execute("SELECT * FROM score_decisions")}


def _shown(products, user="u1"):
    for p, key in zip(products, sc.record_shown(products, user_id=user, thread_id="t1")):
        p["score_decision_id"] = key
    return products


def test_shown_rows_keep_the_score_and_the_place(radar_dir):
    products = _shown([_product("c1", 62.0), {"name": "old LLM item"}, _product("c3", 35.5)])
    assert products[1]["score_decision_id"] == ""  # no radar cluster, nothing to calibrate
    rows = _rows()
    assert set(rows) == {"c1", "c3"}
    assert rows["c1"]["decision"] == "shown" and rows["c1"]["position"] == 1 and rows["c3"]["position"] == 3
    assert rows["c1"]["final"] == 62.0 and rows["c1"]["thread_id"] == "t1" and rows["c1"]["margin_multiple"] == 4.0
    assert json.loads(rows["c1"]["pillars"]) == {"velocity": 70.0, "trend": None}


@pytest.mark.parametrize("decision, expected", [
    ("approved_1", {"c1": "not_chosen", "c2": "approved", "c3": "not_chosen"}),
    ("research_0", {"c1": "research", "c2": "shown", "c3": "shown"}),
    ("rejected", {"c1": "rejected", "c2": "rejected", "c3": "rejected"}),
])
def test_the_approval_screen_sets_the_decision(radar_dir, monkeypatch, decision, expected):
    products = _shown([_product("c1", 60.0), _product("c2", 50.0), _product("c3", 40.0)])
    monkeypatch.setattr(wp, "interrupt", lambda payload: decision)
    wp.human_approval_product({"user_id": "u1", "products": products, "human_approvals": []})
    assert {cid: r["decision"] for cid, r in _rows().items()} == expected


def test_brand_marks_only_the_products_that_leave_and_research_can_be_followed_by_approval(radar_dir, monkeypatch):
    products = _shown([_product("c1", 60.0, "HydroJug Traveler"), _product("c2", 50.0, "Pepper Grinder")])
    monkeypatch.setattr(wp, "interrupt", lambda payload: {"decision": "brand_0", "brand_term": "HydroJug"})
    out = wp.human_approval_product({"user_id": "u1", "products": products, "human_approvals": []})
    assert {cid: r["decision"] for cid, r in _rows().items()} == {"c1": "brand", "c2": "shown"}

    remaining = out["products"]
    for decision in ("research_0", "approved_0"):  # the last decision wins
        monkeypatch.setattr(wp, "interrupt", lambda payload, d=decision: d)
        wp.human_approval_product({"user_id": "u1", "products": remaining, "human_approvals": []})
    assert _rows()["c2"]["decision"] == "approved"


def test_a_rejection_keeps_the_reasons_picked_on_the_cards(radar_dir, monkeypatch):
    products = _shown([_product("c1", 60.0), _product("c2", 50.0), _product("c3", 40.0)])
    monkeypatch.setattr(wp, "interrupt", lambda payload: {
        "decision": "rejected", "reject_reasons": {"0": "Commodity", "2": "brand", "7": "other", "x": "saturated"}})
    wp.human_approval_product({"user_id": "u1", "products": products, "human_approvals": []})
    rows = _rows()
    assert {cid: r["decision"] for cid, r in rows.items()} == {"c1": "rejected", "c2": "rejected", "c3": "rejected"}
    assert {cid: r["reason"] for cid, r in rows.items()} == {"c1": "commodity", "c2": None, "c3": "brand"}


@pytest.mark.parametrize("reasons, expected", [
    ({"0": "commodity", "1": ""}, {"decision": "rejected", "reject_reasons": {"0": "commodity"}}),
    (None, "rejected"),  # no reason picked: the plain decision, as before
])
def test_the_approve_endpoint_passes_the_reasons_on(monkeypatch, reasons, expected):
    import threading
    from types import SimpleNamespace

    from fastapi.testclient import TestClient

    import webapp

    session = SimpleNamespace(state={"pending_approval": {"step": "product_approval"}}, approval_decision=None,
                              approval_event=threading.Event(), session_id="s1")
    monkeypatch.setattr(webapp.session_manager, "resolve", lambda **k: session)
    body = {"decision": "rejected", **({"reject_reasons": reasons} if reasons is not None else {})}
    assert TestClient(webapp.app).post("/api/pipeline/approve", json=body).status_code == 200
    assert session.approval_decision == expected and session.approval_event.is_set()


def test_an_older_database_gains_the_reason_column(radar_dir, monkeypatch):
    with sqlite3.connect(radar_dir / "radar_history.db") as conn:
        conn.execute("CREATE TABLE score_decisions (id TEXT PRIMARY KEY, cluster_id TEXT, decision TEXT)")
    monkeypatch.setattr(rh, "_migrated", set())
    with rh.connect() as conn:
        assert "reason" in {row[1] for row in conn.execute("PRAGMA table_info(score_decisions)")}


def test_unknown_ids_and_decisions_are_ignored(radar_dir):
    assert sc.record_decisions({}) == 0
    assert sc.record_decisions({"": "approved", "x": "liked"}) == 0
    assert not (radar_dir / "radar_history.db").exists()  # nothing to write, no database opened


def test_report_bands_and_the_orders_that_followed(radar_dir, tmp_path, monkeypatch):
    orders_db = str(tmp_path / "orders.db")
    monkeypatch.setattr(bs, "BINDINGS_DB_PATH", orders_db)
    approved = _shown([_product("hit", 65.0), _product("miss", 32.0)])
    sc.record_decisions(sc.approval_decisions(approved, approved[0], "approved"))
    rejected = _shown([_product("low", 12.0), _product("hit", 61.0)], user="u2")
    sc.record_decisions(sc.approval_decisions(rejected, None, "rejected"))

    # Agent 2 keeps Agent 1's product, radar_cluster_id included, in the binding
    binding = bs.create_or_update_binding(product=approved[0], primary_supplier={"cj_pid": "P1", "order_link": "x"})
    assert json.loads(json.dumps(binding["product"]))["radar_cluster_id"] == "hit"
    with sqlite3.connect(orders_db) as conn:
        conn.execute("CREATE TABLE orders (product_sku TEXT, order_type TEXT)")
        conn.executemany("INSERT INTO orders VALUES (?, ?)", [(binding["binding_sku"], "customer")] * 2
                         + [(binding["binding_sku"], "sample"), ("OTHER-SKU", "customer")])

    rep = sc.report()
    bands = rep["bands"]
    assert rep["shown"] == 4 and rep["decided"] == 4 and rep["orders"] == 2 and not rep["enough_data"]
    assert bands["60-70"] == {**bands["60-70"], "shown": 2, "approved": 1, "rejected": 1, "approval_rate": 0.5,
                              "bindings": 1, "orders": 2}  # the sales count once, in the band of the approval
    assert bands["30-40"]["not_chosen"] == 1 and bands["0-30"]["rejected"] == 1
    assert bands["70+"]["shown"] == 0 and bands["70+"]["approval_rate"] is None


def test_report_without_an_orders_database(radar_dir, tmp_path):
    _shown([_product("c1", 45.0)])
    rep = sc.report(orders_db=str(tmp_path / "missing.db"))
    assert rep["bands"]["40-50"]["shown"] == 1 and rep["orders"] == 0


def test_cli_prints_the_table(radar_dir, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(bs, "BINDINGS_DB_PATH", str(tmp_path / "none.db"))
    _shown([_product("c1", 45.0)])
    assert sc.main([]) == 0
    out = capsys.readouterr().out
    assert "Göstərilən: 1" in out and "40-50" in out and "Data hələ azdır" in out
