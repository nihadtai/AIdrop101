"""
Catalogue settings: ``config/catalog_sources.json`` over the defaults below, one section per collector.
A missing or broken file leaves the defaults; keys starting with ``_`` are comments.
"""

from __future__ import annotations

import copy
import json
import logging
from typing import Any, Dict

from tools import radar_common

logger = logging.getLogger(__name__)

CONFIG_PATH = radar_common.PROJECT_ROOT / "config" / "catalog_sources.json"

DEFAULTS: Dict[str, Dict[str, Any]] = {
    # the radar's own scans (Shopify stores, Amazon lists, TikTok Shop top lists) also write here
    "feed": {"enabled": True},
    "shopify": {
        "enabled": True,
        "workers": 4,                 # stores read at the same time (different hosts)
        "per_host_delay_s": 1.5,
        # between any two requests of the crawler: Shopify limits a client address across all its
        # stores (the radar scans from the same address), so the whole crawler stays near 1/s
        "global_delay_s": 1.0,
        "stop_after_rate_limits": 5,  # 429s in a row (any stores) end the run: the rest stay due
        "timeout_s": 20,
        "page_size": 250,
        "max_pages_per_store": 8,     # 2,000 products at most per store
        "min_products": 10,           # smaller catalogues are skipped
        "max_stores_per_run": 300,
        "new_share": 0.5,             # at most this share of a run goes to never-read stores
        "recrawl_days_active": 3,     # dropship stores and stores that added products
        "recrawl_days_quiet": 14,
        "retry_days": [1, 3, 7],      # after the 1st, 2nd, 3rd failure in a row
        "dead_after_failures": 3,
        "dead_recheck_days": 30,
        "skip_recheck_days": 90,      # not a public Shopify catalogue, too small, password page
        "rate_limited_retry_days": 1,
        "preferred_currencies": ["USD"],
        "best_selling_for_dropship": True,
    },
    "discovery": {
        "enabled": True,
        "tranco_url": "https://tranco-list.eu/top-1m.csv.zip",
        "list_max_age_days": 30,
        "domains_per_run": 50000,
        "dns_workers": 64,
        "run_every_hours": 24,
        # Shopify's documented storefront addresses: A 23.227.38.65, AAAA 2620:0127:f00f:5::
        "shopify_networks": ["23.227.38.0/24", "2620:127:f00f::/48"],
        "skip_suffixes": [".gov", ".edu", ".mil", ".int", ".gov.uk", ".ac.uk", ".edu.au", ".gov.au"],
        # Shopify's own sites live in its network too
        "skip_domains": ["shopify.com", "myshopify.com", "shopifycdn.com", "shopifysvc.com", "shopifycloud.com",
                         "shopify.dev", "shopifyapps.com", "shop.app"],
    },
    # TikTok Shop through api.sh (APISH_API_KEY): 1 credit a call, 1,000 free credits a month
    "tiktok": {
        "enabled": True,
        "calls_per_month": 900,       # spread over the month's days; the free 1,000 less a margin
        "max_calls_per_run": 40,
        "keep_credits": 50,           # the run stops when the account has this many left
        "run_every_hours": 6,
        "workers": 4,                 # calls at the same time (api.sh has no rate limit; ~10 s a call)
        "timeout_s": 120,
        "shop_share": 0.3,            # of a run's calls for stores' best sellers, the rest for keywords
        "keyword_refresh_days": 14,
        "shop_refresh_days": 7,
        "shop_min_sold": 5000,        # a seller whose products in one search sold this many is followed
        "usd_per_call": 0.002,        # pay-as-you-go price; free credits are counted at it too
        "keywords_file": "config/tiktok_shop_keywords.json",
    },
    # Amazon through Keepa (KEEPA_API_KEY): off while the key is empty
    "keepa": {
        "enabled": True,
        "domain": 1,                  # amazon.com
        "timeout_s": 60,
        # Best Sellers root categories (Amazon US browse nodes) per radar category
        "categories": {
            "home": [1055398, 228013, 2972638011],      # Home & Kitchen; Tools & Home Improvement; Patio, Lawn & Garden
            "kitchen": [284507],                        # Kitchen & Dining
            "beauty": [3760911],                        # Beauty & Personal Care
            "electronics": [172282, 2335752011],        # Electronics; Cell Phones & Accessories
            "fitness": [3375251],                       # Sports & Outdoors
            "pet": [2619533011],                        # Pet Supplies
            "kids": [165793011, 165796011],             # Toys & Games; Baby
            "automotive": [15684181],                   # Automotive
            "fashion": [7141123011],                    # Clothing, Shoes & Jewelry
        },
        "sub_categories": True,       # also the Best Sellers of each root's sub-categories
        "children_per_root": 15,      # the largest sub-categories (Keepa's product count)
        "tree_refresh_days": 30,
        "max_lists": 300,
        "max_lists_per_run": 2,       # a list costs ~50 tokens: the rest of a run goes to products
        "list_tokens": 50,
        "list_refresh_days": 7,
        "top_per_list": 500,          # ASINs of a list whose details are read
        "product_refresh_days": 7,
        "batch": 100,                 # ASINs a product request (Keepa's maximum)
        "min_batch": 10,              # fewer tokens than this many products: wait for the next run
        "stats_days": 90,
        "rating": True,               # rating and review count (may cost 1 more token a product)
        "max_requests_per_run": 50,
    },
    "maintenance": {
        "deactivate_after_days": 60,
        "delete_after_days": 180,
    },
    "worker": {
        "interval_s": 600,            # between turns
        "busy_pause_s": 30,           # after a turn that crawled a full batch (more stores are due)
        "alert_after_failures": 3,
    },
}


def load() -> Dict[str, Dict[str, Any]]:
    """Every section: the defaults updated with the file's values."""
    cfg = copy.deepcopy(DEFAULTS)
    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return cfg
    except Exception as err:
        logger.error(f"{CONFIG_PATH.name} could not be read, using defaults: {err}")
        return cfg
    for name, values in (raw or {}).items():
        if name.startswith("_") or not isinstance(values, dict):
            continue
        cfg.setdefault(name, {}).update({k: v for k, v in values.items() if not k.startswith("_")})
    return cfg


def section(name: str) -> Dict[str, Any]:
    return load().get(name, {})
