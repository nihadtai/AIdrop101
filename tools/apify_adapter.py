"""
Apify adapter
=============

Runs an Apify actor and returns its dataset items, with three cost guards:

* every run is capped with ``maxTotalChargeUsd``;
* before a run, the account's real usage in the current billing cycle
  (``GET /v2/users/me/limits``) plus the run's cap must stay within
  ``min(apify.monthly_budget_usd, account limit) - apify.reserve_usd``;
* every purpose (``trends``, ``1688``, ``movers``) has its own cap per billing cycle
  (``apify.purpose_caps``), checked against a local ledger.

The ledger (``data/radar/apify_usage.json``) records the real cost of each finished run
(``usageTotalUsd`` of the run object), keyed by the start of the Apify billing cycle. When the
account endpoint cannot be reached, the ledger total stands in for the account usage.

The token is sent in the ``Authorization`` header, never in the URL.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from config.settings import get_settings
from tools import radar_common

logger = logging.getLogger(__name__)

API_BASE = "https://api.apify.com/v2"
DEFAULT_MONTHLY_BUDGET_USD = 5.0     # Apify FREE plan
DEFAULT_RESERVE_USD = 0.5
ACCOUNT_CACHE_SECONDS = 600
TERMINAL_STATUSES = {"SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT"}

_LEDGER_LOCK = threading.Lock()
_ACCOUNT_LOCK = threading.Lock()
_account_cache: Dict[str, Any] = {"at": 0.0, "data": None}


class ApifyError(RuntimeError):
    """Raised when an actor run could not be executed or returned an unusable response."""


def get_token() -> str:
    token = (get_settings().apify_token or "").strip()
    return "" if token.startswith("your_") else token


def _config() -> Dict[str, Any]:
    return radar_common.load_radar_config().get("apify", {})


def monthly_budget_usd() -> float:
    return float(_config().get("monthly_budget_usd", DEFAULT_MONTHLY_BUDGET_USD))


def reserve_usd() -> float:
    return float(_config().get("reserve_usd", DEFAULT_RESERVE_USD))


def purpose_cap(purpose: str) -> Optional[float]:
    caps = _config().get("purpose_caps") or {}
    return float(caps[purpose]) if purpose in caps else None


def _headers(token: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ──────────────────────────── ACCOUNT USAGE ──────────────────────────────────

def account_usage(force: bool = False) -> Optional[Dict[str, Any]]:
    """
    ``{"used", "limit", "cycle_start", "cycle_end", "fetched_at"}`` of the Apify account's
    current billing cycle, cached for 10 minutes; ``None`` without a token or on error.
    """
    with _ACCOUNT_LOCK:
        cached = _account_cache["data"]
        if cached and not force and time.monotonic() - _account_cache["at"] < ACCOUNT_CACHE_SECONDS:
            return dict(cached)
        token = get_token()
        if not token:
            return None
        try:
            resp = httpx.get(f"{API_BASE}/users/me/limits", headers=_headers(token), timeout=15)
            resp.raise_for_status()
            data = resp.json().get("data") or {}
            cycle = data.get("monthlyUsageCycle") or {}
            usage = {
                "used": float((data.get("current") or {}).get("monthlyUsageUsd") or 0.0),
                "limit": float((data.get("limits") or {}).get("maxMonthlyUsageUsd") or 0.0) or None,
                "cycle_start": str(cycle.get("startAt") or "")[:10],
                "cycle_end": str(cycle.get("endAt") or "")[:10],
                "fetched_at": radar_common.utc_now_iso(),
            }
        except (httpx.HTTPError, ValueError) as e:
            logger.warning(f"Apify account usage not available, using the local ledger: {e}")
            return None
        _account_cache.update(at=time.monotonic(), data=usage)
        return dict(usage)


def account_plan() -> Optional[str]:
    """The Apify plan id ("FREE", "STARTER", ...) or ``None`` without a token or on error."""
    token = get_token()
    if not token:
        return None
    try:
        resp = httpx.get(f"{API_BASE}/users/me", headers=_headers(token), timeout=15)
        resp.raise_for_status()
        plan = (resp.json().get("data") or {}).get("plan") or {}
    except (httpx.HTTPError, ValueError) as e:
        logger.warning(f"Apify plan not available: {e}")
        return None
    return str(plan.get("id") or "") or None


def connection_check() -> Dict[str, Any]:
    """For the settings page: ``{"ok", "message", ...}`` with the plan and this cycle's spending."""
    if not get_token():
        return {"ok": False, "message": "APIFY_TOKEN əskikdir."}
    account = account_usage(force=True)
    status = budget_status()
    if account is None:
        return {"ok": False, "message": (
            "Apify hesabı cavab vermədi (token səhv ola bilər). "
            f"Lokal jurnal: ${status['used_usd']:.2f} / ${status['budget_usd']:.2f}."
        ), **status}
    plan = account_plan()
    message = (
        f"Apify planı: {plan or 'naməlum'} · bu dövr ${status['used_usd']:.2f} / ${status['budget_usd']:.2f} "
        f"(ehtiyat ${status['reserve_usd']:.2f})"
    )
    if status.get("cycle_start"):
        message += f" · dövr {status['cycle_start']} – {status['cycle_end']}"
    spent = status.get("by_purpose") or {}
    caps = [
        f"{name} ${float(spent.get(name, 0.0)):.2f}/${float(cap):.2f}"
        for name, cap in (status.get("purpose_caps") or {}).items() if not str(name).startswith("_")
    ]
    if caps:
        message += " · " + ", ".join(caps)
    return {"ok": True, "message": message, "plan": plan, **status}


def _add_to_cached_usage(usd: float) -> None:
    """Runs between two account refreshes still count against the budget."""
    with _ACCOUNT_LOCK:
        if _account_cache["data"]:
            _account_cache["data"]["used"] = round(_account_cache["data"]["used"] + usd, 6)


# ──────────────────────────── LEDGER ─────────────────────────────────────────

def _ledger_path() -> Path:
    return radar_common.RADAR_DATA_DIR / "apify_usage.json"


def _read_ledger() -> Dict[str, Any]:
    try:
        ledger = json.loads(_ledger_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"cycles": {}}
    except Exception as e:
        logger.warning(f"Apify usage ledger unreadable, starting over: {e}")
        return {"cycles": {}}
    if "cycles" not in ledger:  # old format: {"YYYY-MM": estimated usd}
        ledger = {"cycles": {}, "legacy_months": ledger}
    return ledger


def _cycle_key(account: Optional[Dict[str, Any]], ledger: Dict[str, Any]) -> str:
    """Start date of the billing cycle; without the account, the last known cycle still open."""
    if account and account.get("cycle_start"):
        return account["cycle_start"]
    today = datetime.now(timezone.utc).date().isoformat()
    for key, cycle in sorted(ledger["cycles"].items(), reverse=True):
        if key <= today <= str(cycle.get("end") or ""):
            return key
    return datetime.now(timezone.utc).strftime("%Y-%m")


def _record_spend(usd: float, purpose: str, account: Optional[Dict[str, Any]]) -> None:
    with _LEDGER_LOCK:
        ledger = _read_ledger()
        key = _cycle_key(account, ledger)
        cycle = ledger["cycles"].setdefault(key, {"total": 0.0, "by_purpose": {}, "runs": 0})
        if account and account.get("cycle_end"):
            cycle["end"] = account["cycle_end"]
        cycle["total"] = round(float(cycle["total"]) + usd, 6)
        cycle["by_purpose"][purpose] = round(float(cycle["by_purpose"].get(purpose, 0.0)) + usd, 6)
        cycle["runs"] = int(cycle.get("runs", 0)) + 1
        path = _ledger_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(ledger, indent=2), encoding="utf-8")
    _add_to_cached_usage(usd)


def budget_status() -> Dict[str, Any]:
    """Usage and limits of the current cycle, for the settings page and the CLI."""
    account = account_usage()
    ledger = _read_ledger()
    cycle = ledger["cycles"].get(_cycle_key(account, ledger), {})
    limit = min(monthly_budget_usd(), account["limit"]) if account and account.get("limit") else monthly_budget_usd()
    return {
        "source": "apify_account" if account else "local_ledger",
        "used_usd": round(account["used"] if account else float(cycle.get("total", 0.0)), 4),
        "budget_usd": round(limit, 2),
        "reserve_usd": reserve_usd(),
        "account_limit_usd": account.get("limit") if account else None,
        "cycle_start": account.get("cycle_start") if account else None,
        "cycle_end": account.get("cycle_end") if account else cycle.get("end"),
        "by_purpose": cycle.get("by_purpose", {}),
        "purpose_caps": _config().get("purpose_caps") or {},
    }


def check_budget(max_charge_usd: float, purpose: str) -> Optional[Dict[str, Any]]:
    """Raises ``ApifyError`` when a run of up to ``max_charge_usd`` would break a limit."""
    account = account_usage()
    ledger = _read_ledger()
    cycle = ledger["cycles"].get(_cycle_key(account, ledger), {})
    used = account["used"] if account else float(cycle.get("total", 0.0))
    budget = monthly_budget_usd()
    if account and account.get("limit"):
        budget = min(budget, account["limit"])
    allowed = budget - reserve_usd()
    if used + max_charge_usd > allowed:
        raise ApifyError(
            f"Apify büdcəsi dolub: ${used:.2f} xərclənib, limit ${budget:.2f} − ehtiyat ${reserve_usd():.2f}"
        )
    cap = purpose_cap(purpose)
    spent = float((cycle.get("by_purpose") or {}).get(purpose, 0.0))
    if cap is not None and spent + max_charge_usd > cap:
        raise ApifyError(f"Apify '{purpose}' limiti dolub: ${spent:.2f} / ${cap:.2f}")
    return account


# ──────────────────────────── RUNS ───────────────────────────────────────────

def _run_cost(run: Dict[str, Any], fallback: float) -> float:
    """
    What the run was billed: the largest of ``usageTotalUsd``, the charged events and ``fallback``.
    Right after a pay-per-event run ends both the usage and the event counts may still hold only
    the start event (seen: $0.0001 reported, $0.0443 billed for 61 ads), so the estimate from the
    returned results is the floor.
    """
    total = run.get("usageTotalUsd")
    total = float(total) if isinstance(total, (int, float)) and not isinstance(total, bool) else 0.0
    events = ((run.get("pricingInfo") or {}).get("pricingPerEvent") or {}).get("actorChargeEvents") or {}
    counts = run.get("chargedEventCounts") or {}
    charged = sum(float(n) * float((events.get(name) or {}).get("eventPriceUsd") or 0.0) for name, n in counts.items())
    return max(total, charged, fallback)


def _abort(run_id: str, token: str) -> None:
    try:
        httpx.post(f"{API_BASE}/actor-runs/{run_id}/abort", headers=_headers(token), timeout=15)
    except httpx.HTTPError as e:
        logger.warning(f"Apify run {run_id} could not be aborted: {e}")


def run_actor(
    actor_id: str,
    run_input: Dict[str, Any],
    *,
    max_charge_usd: float,
    start_usd: float,
    per_result_usd: float,
    timeout_s: int = 180,
    purpose: str = "other",
) -> List[Dict[str, Any]]:
    """
    Run ``actor_id`` (``user~actor-name``) and return its dataset items. ``purpose`` selects
    the per-purpose cap. Raises ``ApifyError`` when there is no token, a budget is exhausted
    or the run fails. The real cost of the run is recorded in the ledger.
    """
    token = get_token()
    if not token:
        raise ApifyError("APIFY_TOKEN təyin edilməyib")
    account = check_budget(max_charge_usd, purpose)
    started = time.monotonic()
    deadline = started + timeout_s + 30

    try:
        resp = httpx.post(
            f"{API_BASE}/acts/{actor_id}/runs",
            params={"maxTotalChargeUsd": round(max_charge_usd, 4), "timeout": timeout_s, "waitForFinish": 60},
            headers=_headers(token),
            json=run_input,
            timeout=90,
        )
    except httpx.HTTPError as e:
        raise ApifyError(f"Apify bağlantı xətası: {type(e).__name__}") from e
    if resp.status_code not in (200, 201):
        raise ApifyError(f"Apify HTTP {resp.status_code}: {resp.text[:200]}")
    try:
        run = resp.json()["data"]
    except (ValueError, KeyError, TypeError) as e:
        raise ApifyError("Apify run cavabı başa düşülmədi") from e

    try:
        while run.get("status") not in TERMINAL_STATUSES and time.monotonic() < deadline:
            wait = int(max(1, min(60, deadline - time.monotonic())))
            poll = httpx.get(
                f"{API_BASE}/actor-runs/{run['id']}", params={"waitForFinish": wait},
                headers=_headers(token), timeout=wait + 30,
            )
            poll.raise_for_status()
            run = poll.json()["data"]
    except (httpx.HTTPError, ValueError, KeyError) as e:
        _record_spend(max_charge_usd, purpose, account)  # the run may still be billed
        raise ApifyError(f"Apify run izlənə bilmədi: {type(e).__name__}") from e

    if run.get("status") not in TERMINAL_STATUSES:
        _abort(run["id"], token)
        _record_spend(max_charge_usd, purpose, account)  # aborted late: assume the cap was used
        raise ApifyError(f"Apify run vaxtı bitdi ({timeout_s}s), dayandırıldı")
    if run["status"] != "SUCCEEDED":
        _record_spend(_run_cost(run, start_usd), purpose, account)
        raise ApifyError(f"Apify run uğursuz oldu: {run['status']}")

    try:
        data = httpx.get(
            f"{API_BASE}/datasets/{run['defaultDatasetId']}/items",
            params={"clean": "true", "format": "json"}, headers=_headers(token), timeout=60,
        )
        data.raise_for_status()
        items = data.json()
    except (httpx.HTTPError, ValueError, KeyError) as e:
        _record_spend(_run_cost(run, start_usd), purpose, account)
        raise ApifyError(f"Apify dataset oxunmadı: {type(e).__name__}") from e
    if not isinstance(items, list):
        _record_spend(_run_cost(run, start_usd), purpose, account)
        raise ApifyError("Apify cavabı siyahı deyil")

    cost = _run_cost(run, start_usd + len(items) * per_result_usd)
    _record_spend(cost, purpose, account)
    logger.info(f"Apify {actor_id} ({purpose}): {len(items)} nəticə, ${cost:.4f}, {time.monotonic() - started:.0f}s")
    return items


# ──────────────────────────── CLI ────────────────────────────────────────────

def main() -> int:
    """``python -m tools.apify_adapter``: usage of the current billing cycle."""
    status = budget_status()
    print(json.dumps(status, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
