"""
Apify adapter
=============

Minimal client for running an Apify actor synchronously and getting its dataset items,
with two cost guards:

* every run is capped with ``maxTotalChargeUsd``;
* an estimated monthly spend ledger (``data/radar/apify_usage.json``) is checked
  against ``apify.monthly_budget_usd`` from ``config/radar_sources.json``.

The ledger is an estimate (start fee + results x unit price). The invoice in the
Apify console is the source of truth.

The token is sent in the ``Authorization`` header, never in the URL.
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import httpx

from config.settings import get_settings
from tools import radar_common

logger = logging.getLogger(__name__)

API_BASE = "https://api.apify.com/v2"
DEFAULT_MONTHLY_BUDGET_USD = 20.0

_LEDGER_LOCK = threading.Lock()


class ApifyError(RuntimeError):
    """Raised when an actor run could not be executed or returned an unusable response."""


def get_token() -> str:
    token = (get_settings().apify_token or "").strip()
    return "" if token.startswith("your_") else token


def monthly_budget_usd() -> float:
    cfg = radar_common.load_radar_config().get("apify", {})
    return float(cfg.get("monthly_budget_usd", DEFAULT_MONTHLY_BUDGET_USD))


def _ledger_path() -> Path:
    return radar_common.RADAR_DATA_DIR / "apify_usage.json"


def _month_key() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def _read_ledger() -> Dict[str, float]:
    try:
        return json.loads(_ledger_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except Exception as e:
        logger.warning(f"Apify usage ledger unreadable, starting over: {e}")
        return {}


def spent_this_month() -> float:
    return float(_read_ledger().get(_month_key(), 0.0))


def _record_spend(usd: float) -> None:
    with _LEDGER_LOCK:
        ledger = _read_ledger()
        key = _month_key()
        ledger[key] = round(float(ledger.get(key, 0.0)) + usd, 6)
        path = _ledger_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(ledger, indent=2), encoding="utf-8")


def run_actor(
    actor_id: str,
    run_input: Dict[str, Any],
    *,
    max_charge_usd: float,
    start_usd: float,
    per_result_usd: float,
    timeout_s: int = 180,
) -> List[Dict[str, Any]]:
    """
    Run ``actor_id`` (``user~actor-name``) and return its dataset items.
    Raises ``ApifyError`` when there is no token, the budget is exhausted or the run fails.
    """
    token = get_token()
    if not token:
        raise ApifyError("APIFY_TOKEN təyin edilməyib")
    budget, spent = monthly_budget_usd(), spent_this_month()
    if spent + max_charge_usd > budget:
        raise ApifyError(f"Aylıq Apify büdcəsi dolub (${spent:.2f} / ${budget:.2f})")

    url = f"{API_BASE}/acts/{actor_id}/run-sync-get-dataset-items"
    try:
        resp = httpx.post(
            url,
            params={"maxTotalChargeUsd": round(max_charge_usd, 4), "timeout": timeout_s},
            headers={"Authorization": f"Bearer {token}"},
            json=run_input,
            timeout=timeout_s + 15,
        )
    except httpx.TimeoutException as e:
        _record_spend(max_charge_usd)  # the run may still complete and be billed
        raise ApifyError(f"Apify run vaxtı bitdi ({timeout_s}s)") from e
    except httpx.HTTPError as e:
        raise ApifyError(f"Apify bağlantı xətası: {type(e).__name__}") from e

    if resp.status_code not in (200, 201):
        if resp.status_code == 408:
            _record_spend(max_charge_usd)
        raise ApifyError(f"Apify HTTP {resp.status_code}: {resp.text[:200]}")
    try:
        items = resp.json()
    except ValueError as e:
        raise ApifyError("Apify cavabı JSON deyil") from e
    if not isinstance(items, list):
        raise ApifyError("Apify cavabı siyahı deyil")

    _record_spend(start_usd + len(items) * per_result_usd)
    return items
