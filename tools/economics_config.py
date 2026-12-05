"""
Shared dropshipping cost assumptions (``config/economics.json``)
================================================================

One cost model for both agents: Agent 1 (winning score, 1688 estimate) and Agent 2
(sourcing, 3PL landed cost). The values are assumptions until replaced by real quotes;
edit the JSON, not the code. A missing or unreadable file falls back to ``DEFAULTS``,
which are the values the code used before the file existed.
"""

from __future__ import annotations

import copy
import json
import logging
from pathlib import Path
from typing import Any, Dict

logger = logging.getLogger(__name__)

ECONOMICS_PATH = Path(__file__).resolve().parents[1] / "config" / "economics.json"

DEFAULTS: Dict[str, Any] = {
    "fx_fallback_cny_per_usd": 7.15,
    "marketing": {
        "cpa_share": 0.28,          # ad cost per sale as a share of the selling price
        "gateway_pct": 0.029,       # Stripe/Shopify payments
        "gateway_fixed_usd": 0.30,
    },
    "sourcing_1688": {
        "agent_fee_pct": 5.0,       # 3PL agent commission on the factory price
        "handling_fee_usd": 0.80,   # QC and repack per order
        "cn_domestic_cny": 6.0,     # factory -> 3PL warehouse
        "import_duty_pct": 0.0,     # 0 = DDP line: the duty is in the freight price
        "default_weight_kg": 0.35,  # when the product weight is unknown
    },
    "yunexpress_corridors": {
        "US": {"base_usd": 3.40, "per_kg_usd": 9.20, "days": "6-9 days", "line": "YunExpress Standard US"},
        "GB": {"base_usd": 3.10, "per_kg_usd": 8.40, "days": "5-8 days", "line": "YunExpress UK Direct"},
        "DE": {"base_usd": 3.20, "per_kg_usd": 8.60, "days": "6-9 days", "line": "YunExpress EU IOSS"},
        "FR": {"base_usd": 3.25, "per_kg_usd": 8.70, "days": "6-9 days", "line": "YunExpress EU IOSS"},
        "CA": {"base_usd": 3.60, "per_kg_usd": 9.60, "days": "7-11 days", "line": "YunExpress Canada Line"},
        "AU": {"base_usd": 3.30, "per_kg_usd": 8.90, "days": "6-10 days", "line": "YunExpress AU Direct"},
        "AZ": {"base_usd": 3.50, "per_kg_usd": 7.50, "days": "7-12 days", "line": "YunExpress / Air Cargo AZ"},
    },
}

# Market codes used by the UI that are not ISO 3166 codes.
_ISO_ALIASES = {"UK": "GB", "EN": "GB"}

_cache: Dict[str, Any] = {"key": None, "data": None}


def iso_country(code: Any, default: str = "US") -> str:
    """ISO 3166 alpha-2 code for a market code from the UI (``UK`` -> ``GB``)."""
    value = str(code or "").strip().upper()
    return _ISO_ALIASES.get(value, value) if len(value) == 2 else default


def _merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if key.startswith("_"):
            continue
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def load_economics() -> Dict[str, Any]:
    """The merged config, re-read when the file changes. Treat the result as read-only."""
    try:
        key = (str(ECONOMICS_PATH), ECONOMICS_PATH.stat().st_mtime)
    except OSError:
        return copy.deepcopy(DEFAULTS)
    if _cache["key"] != key:
        try:
            user = json.loads(ECONOMICS_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            logger.error(f"config/economics.json could not be read, using the defaults: {e}")
            user = {}
        _cache.update(key=key, data=_merge(DEFAULTS, user if isinstance(user, dict) else {}))
    return _cache["data"]


def marketing() -> Dict[str, float]:
    return {k: float(v) for k, v in load_economics()["marketing"].items()}


def sourcing_1688() -> Dict[str, float]:
    return {k: float(v) for k, v in load_economics()["sourcing_1688"].items()}


def fx_fallback() -> float:
    return float(load_economics()["fx_fallback_cny_per_usd"])


def corridor(country: Any) -> Dict[str, Any]:
    """YunExpress line for ``country``; the US line when the country has none."""
    corridors = load_economics()["yunexpress_corridors"]
    return dict(corridors.get(iso_country(country)) or corridors["US"])
