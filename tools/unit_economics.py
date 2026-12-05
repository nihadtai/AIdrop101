"""
Dropshipping unit economics, shared by Agent 2 (sourcing) and the winning-product score.
Ad cost (CPA) and payment fees come from ``config/economics.json`` -> ``marketing``.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Optional

from tools import economics_config


def gateway_fee(selling_price: float) -> float:
    m = economics_config.marketing()
    return round(selling_price * m["gateway_pct"] + m["gateway_fixed_usd"], 2)


def net_profit_at(selling_price: float, landed_usd: float) -> float:
    """Net profit per unit when selling at a *known* price."""
    cpa = round(selling_price * economics_config.marketing()["cpa_share"], 2)
    return round(selling_price - (landed_usd + cpa + gateway_fee(selling_price)), 2)


def compute_unit_economics(
    cost_usd: Optional[float],
    ship_usd: float,
    margin_mult: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Compute honest dropshipping unit economics using tiered retail markup:
      - Landed <= $12.00 -> 3.2x
      - Landed <= $28.00 -> 2.6x
      - Landed >  $28.00 -> 2.1x
    Returns None cost fields when wholesale price isn't verified.
    """
    if cost_usd is None or float(cost_usd) <= 0:
        return {
            "product_cost": None,
            "shipping_cost": round(float(ship_usd or 5.0), 2),
            "selling_price": None,
            "estimated_cpa": None,
            "payment_gateway_fee": None,
            "net_profit": None,
            "break_even_roas": None,
        }
    c_usd = round(float(cost_usd), 2)
    s_usd = round(float(ship_usd or 0.0), 2)
    landed = c_usd + s_usd
    if landed <= 12.0:
        tiered_mult = 3.2
    elif landed <= 28.0:
        tiered_mult = 2.6
    else:
        tiered_mult = 2.1

    if margin_mult is not None and float(margin_mult) > 1.0:
        applied_mult = max(float(margin_mult), 2.1)
    else:
        applied_mult = tiered_mult

    # Guardrail: keep at least 45% gross profit ratio after landed + payment gateway costs
    m = economics_config.marketing()
    min_safe_sell = (landed + m["gateway_fixed_usd"]) / max(1.0 - m["cpa_share"] - m["gateway_pct"] - 0.141, 0.45)  # ensures >=14.1% net after CPA + fees (>=45% gross margin)
    raw_sell = max(landed * applied_mult, min_safe_sell if margin_mult is not None else 0.0)
    selling_price = max(19.99, round(math.floor(raw_sell) + 0.99, 2))
    est_cpa = round(selling_price * m["cpa_share"], 2)
    gw_fee = gateway_fee(selling_price)
    be_cpa = selling_price - landed - gw_fee
    be_roas = round(selling_price / be_cpa, 2) if be_cpa > 0 else 0.0
    return {
        "product_cost": c_usd,
        "shipping_cost": s_usd,
        "selling_price": selling_price,
        "estimated_cpa": est_cpa,
        "payment_gateway_fee": gw_fee,
        "net_profit": net_profit_at(selling_price, landed),
        "break_even_roas": be_roas,
    }
