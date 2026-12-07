"""
Product names from TikTok and Instagram captions
================================================

A viral "TikTok made me buy it" video names its product in words, not in a field: this module
turns captions into product names the radar can cluster with Amazon, TikTok Shop and Shopify
items.

* A caption that links a store's product page (``https://shop.com/products/<handle>``) is read
  from the store's public ``/products/<handle>.json`` (free): title, price and photo, no LLM.
* The other captions go to Gemini (``social.extract.model``, a flash-lite model) in batches; it
  answers per post with a generic English product name (3-6 words, as a shopper would search
  for it) and one of the radar categories, or ``null`` when the post shows no single physical
  product (hauls, "20 Amazon finds", brands, services). Tokens go to ``data/llm_usage.jsonl``.
* Every answer is cached by platform and post id (``social_cache``), so a post seen again in a
  later run is not sent again, and a failed batch is simply asked again next time.

Domains linked in captions are returned too: the hashtag trackers offer them to the dropship
store validator.
"""

from __future__ import annotations

import json
import logging
import re
import urllib.parse
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from tools import radar_common, radar_history, shopify_store_validator
from tools.radar_common import PoliteSession

logger = logging.getLogger(__name__)

DEFAULTS: Dict[str, Any] = {
    "model": "gemini-3.5-flash-lite",
    "batch_size": 40,
    "max_caption_chars": 600,
}
CATEGORIES = ("electronics", "home", "beauty", "fashion", "kitchen", "fitness", "kids", "pet", "automotive", "outdoor")
AGENT_NAME = "SocialProductExtract"

# (prompt, system instruction, JSON schema) -> the model's JSON text
LLM = Callable[[str, str, Dict[str, Any]], str]

_URL = re.compile(r"(?:https?://)?(?:www\.)?[a-z0-9][a-z0-9-]*(?:\.[a-z0-9-]+)*\.[a-z]{2,}(?:/[^\s)\]\"'<>]*)?", re.I)
_PRODUCT_PATH = re.compile(r"/products/([a-z0-9][a-z0-9\-_%.]*)", re.I)
# a dotted word is taken for a link only with a store-like ending ("mr.beast" is not one)
_STORE_TLDS = {
    "com", "shop", "store", "co", "net", "org", "us", "io", "online", "site", "uk", "ca", "au", "de", "fr",
    "nl", "eu", "shopping", "boutique", "club", "xyz", "life", "top",
}
_NOT_STORES = (
    "tiktok.com", "instagram.com", "facebook.com", "amazon.", "amzn.", "linktr.ee", "youtube.com",
    "youtu.be", "bit.ly", "beacons.ai", "shopltk.com", "liketk.it", "temu.com", "walmart.com", "etsy.com",
)

SYSTEM = (
    "You read short social media captions (TikTok, Instagram) and say which product each post sells "
    "or shows. Answer for every post id you are given.\n"
    "- product: the product as a shopper would search for it on Amazon, in English, 3-6 words, "
    "generic (no brand, shop, creator or model names), singular, e.g. 'self stirring coffee mug', "
    "'hugging patting pillow', 'door stopper wedge'.\n"
    "- product is null when the post does not show one physical product you can name with "
    "confidence: hauls and lists ('20 Amazon finds'), several products, clothing styles, books, "
    "food, drinks, medicine, services, apps, giveaways, brand or licensed products (Stanley, "
    "Disney, Apple, ...), or a caption too vague to tell the product.\n"
    "- category: one of " + ", ".join(CATEGORIES) + ", or null when none fits.\n"
    "Captions may be in any language; product names are always English."
)

SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "posts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "product": {"type": ["string", "null"]},
                    "category": {"type": ["string", "null"], "description": "one of: " + ", ".join(CATEGORIES)},
                },
                "required": ["id", "product", "category"],
            },
        },
    },
    "required": ["posts"],
}


def extract_config() -> Dict[str, Any]:
    return {**DEFAULTS, **((radar_common.load_radar_config().get("social") or {}).get("extract") or {})}


def _api_key() -> str:
    try:
        from config.settings import get_settings

        s = get_settings()
        return str(s.google_api_key or s.gemini_api_key or "")
    except Exception:
        return ""


def is_available() -> bool:
    """A Gemini key is configured (without one, only linked product pages can be named)."""
    return bool(_api_key())


# ──────────────────────────── LINKS ──────────────────────────────────────────

def caption_links(caption: str) -> List[str]:
    """Store links of a caption (social networks, marketplaces and link pages left out)."""
    out = []
    for m in _URL.finditer(caption or ""):
        url = m.group(0).rstrip(".,!?:;")
        if "@" in caption[max(0, m.start() - 1):m.start()]:
            continue  # an @handle.with.dots is not a link
        domain = shopify_store_validator.normalise_domain(url)
        if not domain or domain.rsplit(".", 1)[-1] not in _STORE_TLDS or any(n in domain for n in _NOT_STORES):
            continue
        if not shopify_store_validator.is_candidate_domain(domain):
            continue
        out.append(url if url.lower().startswith("http") else f"https://{url}")
    return list(dict.fromkeys(out))


def _linked_product(links: List[str], http: PoliteSession) -> Optional[Dict[str, Any]]:
    from tools.meta_ads_library import fetch_shopify_product  # lazy: meta_ads_library is large

    for link in links:
        parts = urllib.parse.urlsplit(link)
        match = _PRODUCT_PATH.search(parts.path)
        if not match:
            continue
        domain = shopify_store_validator.normalise_domain(link)
        handle = urllib.parse.unquote(match.group(1)).lower()
        try:
            product = fetch_shopify_product(domain, handle, http)
        except Exception as err:
            logger.debug(f"Linked product {link} not read: {err}")
            product = None
        if product:
            return {**product, "url": f"https://{domain}/products/{handle}", "domain": domain}
    return None


# ──────────────────────────── GEMINI ─────────────────────────────────────────

def gemini_llm(
    prompt: str, system: str, schema: Dict[str, Any], *, agent: str = AGENT_NAME, model: Optional[str] = None
) -> str:
    """One JSON answer from ``model`` (default: the configured extract model), then the fallback
    models in turn. Tokens are recorded under ``agent``."""
    from google import genai
    from google.genai import types

    from agents.base import TOOLS_FALLBACK_MODELS, fallback_models, record_llm_usage  # lazy: imports all agents

    key = _api_key()
    if not key:
        raise RuntimeError("GOOGLE_API_KEY təyin edilməyib")
    client = genai.Client(api_key=key)
    first = str(model or extract_config()["model"])
    models = list(dict.fromkeys([first, *fallback_models(TOOLS_FALLBACK_MODELS)]))
    config = types.GenerateContentConfig(
        system_instruction=system, temperature=0.1, max_output_tokens=8192,
        response_mime_type="application/json", response_json_schema=schema,
        http_options=types.HttpOptions(timeout=90000, retry_options=types.HttpRetryOptions(attempts=1)),
    )
    last: Optional[Exception] = None
    for name in models:
        try:
            response = client.models.generate_content(model=name, contents=prompt, config=config)
            record_llm_usage(agent, name, response)
            if response.text:
                return response.text
        except Exception as err:
            last = err
            logger.warning(f"Gemini {name} did not answer ({agent}): {str(err)[:160]}")
    raise last or RuntimeError("Gemini cavab vermədi")


def _clean_caption(text: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    text = re.sub(r"(?:\s*#\w+){4,}\s*$", lambda m: " " + " ".join(m.group(0).split()[:4]), text)  # long tag tails
    return text[:limit]


def _ask(posts: List[Dict[str, Any]], llm: LLM, cfg: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    lines = [
        json.dumps({"id": p["id"], "caption": _clean_caption(p.get("caption", ""), int(cfg["max_caption_chars"]))},
                   ensure_ascii=False)
        for p in posts
    ]
    prompt = "Posts (one JSON object per line):\n" + "\n".join(lines)
    data = json.loads(llm(prompt, SYSTEM, SCHEMA))
    rows = data.get("posts") if isinstance(data, dict) else data
    wanted = {p["id"] for p in posts}
    out: Dict[str, Dict[str, Any]] = {}
    for row in rows or []:
        if not isinstance(row, dict) or str(row.get("id")) not in wanted:
            continue
        product = re.sub(r"\s+", " ", str(row.get("product") or "")).strip(" .")
        category = str(row.get("category") or "").lower()
        if len(re.findall(r"[a-z]{3,}", product.lower())) < 2:  # one word is not a product identity
            product = ""
        out[str(row["id"])] = {
            "product": product.lower() or None,
            "category": category if category in CATEGORIES else None,
            "via": "gemini",
        }
    return out


# ──────────────────────────── ENTRY POINT ────────────────────────────────────

def _key(platform: str, post_id: str) -> str:
    return f"{platform}:{post_id}"


def _cached(keys: List[str]) -> Dict[str, Dict[str, Any]]:
    if not keys:
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    with radar_history.connect() as conn:
        for i in range(0, len(keys), 500):
            chunk = keys[i:i + 500]
            rows = conn.execute(
                f"SELECT cache_key, payload FROM social_cache WHERE cache_key IN ({','.join('?' * len(chunk))})", chunk
            ).fetchall()
            out.update({r["cache_key"]: json.loads(r["payload"]) for r in rows})
    return out


def _store(answers: Dict[str, Dict[str, Any]], at: str) -> None:
    if not answers:
        return
    with radar_history.connect() as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO social_cache (cache_key, fetched_at, payload) VALUES (?, ?, ?)",
            [(k, at, json.dumps(v)) for k, v in answers.items()],
        )


def extract_products(
    platform: str,
    posts: List[Dict[str, Any]],
    *,
    llm: Optional[LLM] = None,
    http: Optional[PoliteSession] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    ``posts``: ``{"id", "caption"}``. Returns ``{"products": {id: answer}, "links": {id: [url]},
    "asked": n, "failed": n}``; an answer is ``{"product", "category", "via"}`` plus ``price``,
    ``image`` and ``url`` when a linked product page named it, and ``product`` is ``None`` when
    the post shows no single product. Posts whose batch failed have no answer. Never raises.
    """
    cfg = extract_config()
    now_iso = (now or datetime.now(timezone.utc)).replace(microsecond=0).isoformat()
    posts = [p for p in posts if str(p.get("id") or "").strip()]
    links = {str(p["id"]): caption_links(str(p.get("caption") or "")) for p in posts}
    keys = {str(p["id"]): _key(platform, str(p["id"])) for p in posts}
    try:
        cached = _cached(list(keys.values()))
    except Exception as err:
        logger.warning(f"Social extract cache not read: {err}")
        cached = {}
    answers: Dict[str, Dict[str, Any]] = {pid: cached[k] for pid, k in keys.items() if k in cached}
    fresh: Dict[str, Dict[str, Any]] = {}

    linked = [p for p in posts if str(p["id"]) not in answers and any(_PRODUCT_PATH.search(u) for u in links[str(p["id"])])]
    if linked:
        http = http or PoliteSession(min_delay_s=1.0, global_delay_s=0.6, use_browser_ua=False)
        for p in linked:
            product = _linked_product(links[str(p["id"])], http)
            if product:
                fresh[str(p["id"])] = {
                    "product": product["title"], "category": None, "via": "link", "price": product["price"],
                    "image": product["image"], "url": product["url"],
                }

    todo = [p for p in posts if str(p["id"]) not in answers and str(p["id"]) not in fresh and str(p.get("caption") or "").strip()]
    failed = 0
    if todo and (llm is not None or is_available()):
        llm = llm or gemini_llm
        size = max(1, int(cfg["batch_size"]))
        for i in range(0, len(todo), size):
            batch = [{"id": str(p["id"]), "caption": str(p.get("caption") or "")} for p in todo[i:i + size]]
            try:
                got = _ask(batch, llm, cfg)
            except Exception as err:
                logger.warning(f"Social product names not extracted ({platform}, {len(batch)} posts): {err}")
                failed += len(batch)
                continue
            fresh.update(got)
            failed += len(batch) - len(got)
    elif todo:
        failed = len(todo)

    try:
        _store({keys[pid]: v for pid, v in fresh.items()}, now_iso)
    except Exception as err:
        logger.warning(f"Social extract cache not written: {err}")
    answers.update(fresh)
    return {"products": answers, "links": links, "asked": len(todo), "failed": failed}
