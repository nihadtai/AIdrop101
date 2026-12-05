"""Shared cost model (config/economics.json) used by Agent 1 and Agent 2. No network."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tools.economics_config as ec
from tools.cargo_3pl import calculate_1688_yunexpress_landed_cost
from tools.unit_economics import compute_unit_economics, gateway_fee, net_profit_at


@pytest.fixture
def economics_file(tmp_path, monkeypatch):
    path = tmp_path / "economics.json"
    monkeypatch.setattr(ec, "ECONOMICS_PATH", path)
    return path


def test_defaults_keep_agent2_numbers(economics_file):
    # same result as the hard-coded model before the config existed
    landed = calculate_1688_yunexpress_landed_cost(21, fx_cny_per_usd=7.0)
    assert landed["product_cost"] == 4.81          # $3.00 + ¥6 = $0.86 + 5% + $0.80 = $0.95
    assert landed["shipping_cost"] == 6.62         # 3.40 + 0.35 kg * 9.20, no duty (DDP)
    assert landed["cost_breakdown"]["total_landed_cost_usd"] == 11.43
    assert landed["cost_breakdown"]["import_duty_usd"] == 0.0
    assert gateway_fee(30.0) == 1.17               # 2.9% + $0.30
    assert net_profit_at(30.0, 10.0) == 10.43      # 30 - (10 + 8.40 CPA + 1.17)


def test_repo_config_matches_the_defaults():
    """The shipped config/economics.json must agree with the code defaults."""
    shipped = json.loads(Path(ec.__file__).resolve().parents[1].joinpath("config", "economics.json").read_text("utf-8"))
    assert ec._merge(ec.DEFAULTS, shipped) == ec.DEFAULTS


def test_config_file_overrides(economics_file):
    economics_file.write_text(json.dumps({
        "marketing": {"cpa_share": 0.10},
        "sourcing_1688": {"import_duty_pct": 10},
    }), encoding="utf-8")
    landed = calculate_1688_yunexpress_landed_cost(21, fx_cny_per_usd=7.0)
    assert landed["cost_breakdown"]["import_duty_usd"] == 0.30   # 10% of $3.00
    assert landed["shipping_cost"] == 6.92
    assert net_profit_at(30.0, 10.0) == 15.83                     # CPA now $3.00


def test_uk_market_uses_the_gb_line(economics_file):
    assert ec.iso_country("uk") == "GB" and ec.iso_country("") == "US" and ec.iso_country("de") == "DE"
    landed = calculate_1688_yunexpress_landed_cost(21, fx_cny_per_usd=7.0, target_country="UK")
    assert landed["shipping_cost"] == 6.04                        # 3.10 + 0.35 kg * 8.40
    assert ec.corridor("ZZ")["line"] == "YunExpress Standard US"  # unknown -> US line


def test_broken_file_falls_back_to_defaults(economics_file):
    economics_file.write_text("{not json", encoding="utf-8")
    assert ec.marketing()["cpa_share"] == 0.28
    assert compute_unit_economics(5.0, 6.62)["selling_price"] == 37.99  # landed 11.62 * 3.2 tier
