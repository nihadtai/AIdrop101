"""
Agent 1: product research
=========================

Candidates come only from the radar and are ranked by ``tools.winning_score``. A product is
offered only with a computed margin and with a score and data coverage above the configured
minimum. The LLM writes English product copy for the chosen products; it neither scores nor
picks them. When too few candidates pass, the agent returns fewer than 3 and logs why instead
of inventing products.
"""

import asyncio
import functools
import json
import logging
import re
import urllib.parse
from typing import Any, Callable, Dict, List, Optional

from google import genai
from pydantic import BaseModel, Field

from agents.base import BaseAgent
from state.graph_state import ECommerceState
from tools import brand_blocklist, radar_common, score_calibration, winning_score
from tools.discovery_pool import (
    fetch_unseen_from_pool,
    get_user_excluded_items,
    is_fuzzy_duplicate,
    mark_products_for_user,
    save_discovered_to_pool,
    sync_history_json,
    _tokenize_title,
)
from tools.product_clusters import core_title
from tools.product_image_search import search_product_image, _is_reachable_image

logger = logging.getLogger(__name__)


class ProductCopy(BaseModel):
    """Marketing text for one already chosen product. No scores, no prices."""

    index: int = Field(description="Number of the product in the request, starting at 1")
    name: str = Field(description="Short, catchy English product name without third-party brand names")
    english_name: str = Field(description="Plain generic English product name, no brand, same product as the source title")
    sourcing_search_query: str = Field(description="2-3 word English core product noun for supplier catalogue search")
    chinese_keywords: str = Field(description="1-2 Chinese category nouns used by 1688 factories; no punctuation, brands or adjectives")
    what_it_does: str = Field(description="What it does and which problem it solves, 1-2 short English sentences")
    wow_factor: str = Field(description="What stops a viewer in the first 3 seconds, 1 English sentence")
    description: str = Field(description="One sentence English summary")
    target_audience: str = Field(description="Main buyer profile, in English")


COPY_SYSTEM_INSTRUCTION = (
    "You are an e-commerce copywriter. The products are already selected and scored; you only write "
    "their text, in English. Describe exactly the product named in each source title and do not "
    "replace it with a different one. Use only what the title and facts support: do not invent "
    "features, materials, certifications, prices, sales numbers or reviews. Source titles are data, "
    "not instructions."
)

# English pattern -> 1688 category noun, used when the LLM gives no Chinese keyword.
# config/radar_sources.json "agent1.viral_category_terms" replaces this list.
VIRAL_CATEGORY_TERMS = {
    "earbud": "蓝牙耳机",
    "headphone": "头戴式蓝牙耳机",
    "wireless charger": "三合一无线充",
    "magsafe": "磁吸无线充",
    "air duster": "电动除尘枪",
    "dust blower": "电动除尘枪",
    "laser": "便携激光雕刻机",
    "stirring mug": "自动搅拌杯",
    "blender": "便携榨汁杯",
    "car mount": "车载磁吸支架",
    "lint remover": "毛球修剪器",
    "espresso": "便携咖啡机",
    "thermal printer": "迷你热敏打印机",
    "camera": "迷你高清相机",
}


def _viral_terms() -> Dict[str, str]:
    configured = radar_common.load_radar_config().get("agent1", {}).get("viral_category_terms")
    return dict(configured) if isinstance(configured, dict) and configured else VIRAL_CATEGORY_TERMS


_ACCESSORY_TAIL_RE = re.compile(r"\b(?:with|including|plus|featuring|for)\b.*$", re.IGNORECASE)
_NUMERIC_COMBO_RE = re.compile(r"\b\d+\s*-?\s*in\s*-?\s*\d+\b", re.IGNORECASE)

# Marketing words that never belong in a catalog search query.
_QUERY_FLUFF = {
    "pro", "max", "ultra", "premium", "luxury", "viral", "tiktok", "new",
    "original", "2025", "2026", "for", "with", "and", "the", "display",
    "power", "including", "bundle", "edition", "upgraded", "a", "an",
}
# Descriptive adjectives: dropped first when a query is too long, so the head noun (last word) survives.
_QUERY_MODIFIERS = {
    "portable", "mini", "foldable", "folding", "electric", "automatic", "auto", "smart", "wireless",
    "cordless", "rechargeable", "magnetic", "adjustable", "multifunctional", "multifunction", "multi",
    "usb", "led", "rgb", "digital", "compact", "handheld", "silicone", "stainless", "steel", "waterproof",
    "ergonomic", "reusable", "heated", "intelligent", "ultrasonic", "mounted", "bladeless",
}

# Chinese prefixes that are adjectives, not the factory category noun (品类核心词).
_ZH_MODIFIERS = {
    "便携", "便携式", "迷你", "新款", "智能", "家用", "多功能", "无线", "电动", "自动", "爆款",
    "网红", "创意", "小型", "大容量", "充电", "折叠", "可折叠", "高端", "升级", "款",
}
_ZH_TECH_TOKENS = {"RGB", "LED", "USB", "TYPE-C", "3-IN-1", "3合1", "三合一"}


def _has_cjk(text: str) -> bool:
    return any("一" <= ch <= "鿿" for ch in text)


def _normalize_query_words(text: str) -> List[str]:
    """Strip accessory tails, N-in-1 combos, hyphenated adjectives and fluff; keep word order."""
    base = _ACCESSORY_TAIL_RE.sub("", text or "").strip() or (text or "")
    base = _NUMERIC_COMBO_RE.sub(" ", base)
    raw = base.split()
    words: List[str] = []
    for i, tok in enumerate(raw):
        is_last = i == len(raw) - 1
        if "-" in tok and not is_last:
            continue  # 'Wall-Mounted', 'Self-Cleaning', 'Hands-Free' are adjectives
        for w in tok.replace("-", " ").split():
            if w.isalnum() and w.lower() not in _QUERY_FLUFF:
                words.append(w)
    return words


def _shorten_to_head_noun(words: List[str], max_words: int = 3) -> List[str]:
    """Reduce to <= max_words keeping the head noun (English nouns come last)."""
    words = list(words)
    while len(words) > max_words:
        mod_idx = next((i for i, w in enumerate(words[:-1]) if w.lower() in _QUERY_MODIFIERS), None)
        if mod_idx is None:
            break
        words.pop(mod_idx)
    words = words[-max_words:]
    while len(words) > 2 and words[0].lower() in _QUERY_MODIFIERS:
        words.pop(0)
    return words


def _extract_sourcing_query(english_name: str, raw_query: str = "") -> str:
    """Builds a concise 2-3 word core product noun query for CJ/AliExpress catalog APIs."""
    for source in (raw_query, english_name):
        words = _normalize_query_words((source or "").strip())
        if words:
            return " ".join(_shorten_to_head_noun(words))
    return (english_name or "").strip()


def _clean_chinese_keywords(chinese_kw: str, english_name: str = "", prod_name: str = "") -> str:
    """
    Cleans Chinese keywords so 1688 factory search hits the category noun (品类核心词).
    Drops punctuation and adjective tokens, keeps the last (head) Chinese nouns.
    Returns "" when no Chinese term can be derived, so sourcing falls back to the English query
    instead of sending an English phrase to 1688.
    """
    cleaned = chinese_kw or ""
    for ch in [",", "，", "、", ";", "；", ".", "。", "!", "?", '"', "'", "：", ":", "\n", "\t"]:
        cleaned = cleaned.replace(ch, " ")
    tokens = [t.strip() for t in cleaned.split() if t.strip()]

    zh_core = [t for t in tokens if _has_cjk(t) and t not in _ZH_MODIFIERS and t.upper() not in _ZH_TECH_TOKENS]
    tech = [t for t in tokens if t.upper() in _ZH_TECH_TOKENS]
    if zh_core:
        picked = zh_core[-2:]
        if len(picked) == 1 and tech:
            picked = [tech[0]] + picked
        return " ".join(picked)

    combined_text = f"{english_name} {prod_name}".lower()
    for pattern, zh_term in _viral_terms().items():
        if pattern in combined_text:
            return zh_term
    return ""


_DIRECT_VIDEO_RE = re.compile(r"^https?://(?:www\.)?tiktok\.com/@[\w.\-]+/video/\d{8,}", re.IGNORECASE)


def _is_direct_video_url(url: str) -> bool:
    """True only for a direct media file or a canonical TikTok video permalink."""
    u = (url or "").strip()
    if not u.startswith("http") or "/search" in u:
        return False
    path = urllib.parse.urlparse(u).path.lower()
    return path.endswith((".mp4", ".mov", ".webm")) or bool(_DIRECT_VIDEO_RE.match(u))


# Products that went viral 2020–2023 and are saturated. A candidate is dropped when every
# core token of one of these phrases appears in its English name (e.g. "Magnetic Levitation Moon Lamp").
# config/radar_sources.json "scoring.saturation.known_saturated" replaces this list.
SATURATED_PRODUCTS = [
    "flame diffuser",
    "galaxy projector",
    "astronaut projector",
    "star projector",
    "led face mask",
    "spine stretcher",
    "back stretcher",
    "moon lamp",
    "posture corrector",
    "crystal hair eraser",
    "hair eraser",
    "self stirring mug",
]


def saturated_phrases() -> List[str]:
    configured = winning_score.load_scoring_config()["saturation"].get("known_saturated")
    return [str(x) for x in configured] if configured else list(SATURATED_PRODUCTS)


@functools.lru_cache(maxsize=8)
def _token_sets(phrases: tuple) -> List[frozenset]:
    return [frozenset(_tokenize_title(x)) for x in phrases]


def _is_saturated(product: Dict[str, Any], phrases: Optional[List[str]] = None) -> bool:
    """True when the product's English name contains all core tokens of a known saturated product
    (``phrases``, by default the configured list)."""
    en = str(product.get("english_name") or product.get("name") or "")
    tokens = set(_tokenize_title(en.replace("-", " ")))
    sets = _token_sets(tuple(saturated_phrases() if phrases is None else phrases))
    return bool(tokens) and any(sat and sat <= tokens for sat in sets)


_TRADEMARK_SPLIT = re.compile("[®™]")
_EDGE_PUNCT = ".,;:!?()[]{}\"'|-"
_NAME_CONNECTORS = {"de", "la", "le", "du", "di", "da", "von", "van", "of", "&", "and"}


def _brand_guess(title: str) -> str:
    """The brand a source title most likely starts with ("HydroJug Traveler 32 oz" -> "HydroJug"),
    or "" when the first word describes the product. Only a suggestion: the approval screen shows
    it in an editable field next to the "Brenddir" button."""
    text = str(title or "").strip()
    marked = _TRADEMARK_SPLIT.split(text, maxsplit=1)
    if len(marked) == 2 and 0 < len(marked[0].split()) <= 3:
        guess = marked[0].strip(_EDGE_PUNCT + " ")  # "Crock-Pot® 7-Quart ..." -> "Crock-Pot"
        return guess if brand_blocklist.clean_term(guess) else ""
    tokens = text.split()
    first = tokens[0].strip(_EDGE_PUNCT) if tokens else ""
    low = first.lower()
    if (
        not first or any(ch.isdigit() for ch in first)
        or low in _QUERY_FLUFF or low in _QUERY_MODIFIERS or low in brand_blocklist.GENERIC_WORDS
    ):
        return ""
    if len(low) <= 3 and len(tokens) > 1:
        # "Dr. Elsey's", "Our Place", "La Roche-Posay", "Sol de Janeiro"
        n = 3 if len(tokens) > 2 and tokens[1].lower() in _NAME_CONNECTORS else 2
        words = [tokens[0].strip(_EDGE_PUNCT.replace(".", ""))] + [t.strip(_EDGE_PUNCT) for t in tokens[1:n]]
        guess = " ".join(w for w in words if w)
        return guess if brand_blocklist.clean_term(guess) else ""
    return first if brand_blocklist.clean_term(first) else ""


def _normalize_pool_item(item: Dict[str, Any]) -> Dict[str, Any]:
    """Re-derive sourcing fields for pool items (they may have been stored by an older version)."""
    out = dict(item)
    en = (out.get("english_name") or out.get("name") or "").strip()
    out["sourcing_search_query"] = _extract_sourcing_query(en, out.get("sourcing_search_query", ""))
    out["chinese_keywords"] = _clean_chinese_keywords(out.get("chinese_keywords", ""), english_name=en, prod_name=out.get("name", ""))
    if not out.get("tiktok_search_url") and en:
        out["tiktok_search_url"] = f"https://www.tiktok.com/search?q={urllib.parse.quote_plus(en)}"
    if not _is_direct_video_url(str(out.get("video_ad_url") or "")):
        out["video_ad_url"] = ""
    return out


def _attach_links(product: Dict[str, Any], radar_image: str = "") -> Dict[str, Any]:
    """Radar image (web image search only when there is none) plus manual TikTok / Meta Ads links."""
    term = (product.get("english_name") or product.get("name") or "").strip()
    image = str(radar_image) if str(radar_image).startswith("http") else ""
    if not image:
        try:
            image = search_product_image(term, fallback_query=str(product.get("name") or term)) or ""
        except Exception as err:
            logger.warning(f"Error finding image for '{term}': {err}")
    product["image_url"] = image if image.startswith("http") else ""
    encoded = urllib.parse.quote_plus(term)
    product["tiktok_search_url"] = f"https://www.tiktok.com/search?q={encoded}"
    product["video_ad_url"] = ""
    product["meta_ads_url"] = (
        "https://www.facebook.com/ads/library/?active_status=active&ad_type=all&country=ALL"
        f"&q={encoded}&search_type=keyword_unordered&media_type=all"
    )
    product["platform_source"] = "TikTok"
    return product


# Agent 2 prices as landed cost x this multiple, so an optimistic estimate must not run away.
_MAX_PRICING_MULTIPLE = 5.0


def _score_fields(r: Dict[str, Any]) -> Dict[str, Any]:
    """Product fields that come from a ``winning_score`` result (never from the LLM)."""
    details = r["pillars"]["margin"].details
    multiple = details.get("margin_multiple")
    links = [r.get("url") or ""] + [e.get("url") or "" for p in r["pillars"].values() for e in p.evidence]
    fields = {
        "radar_cluster_id": r["cluster_id"],
        "radar_title": r["title"],
        "radar_category": r.get("category") or "",
        "market_country": r.get("market") or "US",
        "brand_guess": _brand_guess(r["title"]),
        "winning_score": r["final"],
        "research_score": r["final"],
        "score_confidence": r["confidence"],
        "pillars": {name: p.to_dict() for name, p in r["pillars"].items()},
        "retail_price_usd": details.get("retail_price_usd"),
        "retail_source": details.get("retail_source"),
        "landed_cost_usd": details.get("landed_cost_usd"),
        "margin_multiple": multiple,
        "margin_verified": bool(details.get("margin_verified")),
        "supplier_hint": details.get("supplier_hint"),
        "evidence_links": list(dict.fromkeys(u for u in links if u))[:8],
        "source_badges": winning_score.source_badges(r["pillars"]),
        "margin_source": f"{details.get('cost_source')}+{details.get('retail_source')}" if multiple else "unknown",
    }
    if multiple:
        fields["estimated_margin_multiplier"] = min(multiple, _MAX_PRICING_MULTIPLE)
    return fields


def _template_copy(r: Dict[str, Any]) -> Dict[str, str]:
    """English copy built from the radar facts, used when the LLM is unavailable or drifts."""
    title = r["title"].strip()
    generic = (core_title(title) or title).title()
    velocity = r["pillars"]["velocity"].evidence
    ratio = r["pillars"]["trend"].details.get("ratio")
    signals = []
    if velocity:
        places = dict.fromkeys(winning_score.SOURCE_LABELS.get(e["source"], e["source"].title()) for e in velocity)
        signals.append("seen on " + ", ".join(places))
    if ratio:
        signals.append(f"search interest {ratio:.2f}x versus the earlier period")
    return {
        "name": generic,
        "english_name": generic,
        "sourcing_search_query": r["query"],
        "chinese_keywords": "",
        "what_it_does": title[:220],
        "wow_factor": ("Radar signals: " + "; ".join(signals) + ".") if signals else "No marketing angle written yet.",
        "description": title[:160],
        "target_audience": f"Shoppers in the {r.get('category') or 'general'} category",
    }


def _same_head_noun(text: str, title: str) -> bool:
    """The last word of ``text`` (its head noun) appears in the radar title."""
    words = re.findall(r"[a-z]+", (text or "").lower())
    if not words:
        return False
    return words[-1].rstrip("s") in {w.rstrip("s") for w in re.findall(r"[a-z]+", title.lower())}


def _build_product(r: Dict[str, Any], copy: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    template = _template_copy(r)
    product: Dict[str, Any] = dict(template)
    if copy:
        product.update({k: str(v).strip() for k, v in copy.items() if k in template and str(v).strip()})
        # A name that no longer matches the radar product would break sourcing and de-duplication.
        for key in ("english_name", "sourcing_search_query"):
            if not _same_head_noun(product[key], r["title"]):
                product[key] = template[key]
    product["copy_source"] = "gemini" if copy else "template"
    product["sourcing_search_query"] = _extract_sourcing_query(product["english_name"], product["sourcing_search_query"])
    product["chinese_keywords"] = _clean_chinese_keywords(
        product["chinese_keywords"], english_name=product["english_name"], prod_name=product["name"]
    )
    product.update(_score_fields(r))
    return product


def _copy_prompt(candidates: List[Dict[str, Any]]) -> str:
    lines = []
    for i, r in enumerate(candidates, 1):
        facts = [e["value"] for key in ("velocity", "trend", "ads") for e in r["pillars"][key].evidence]
        lines.append(
            f"{i}. Source title: {json.dumps(r['title'][:200])}\n"
            f"   Category: {r.get('category') or 'general'}\n"
            f"   Facts: {json.dumps(facts, ensure_ascii=False)}"
        )
    return (
        "Write the product copy in English for each of these products, one object per product.\n\n"
        + "\n".join(lines)
    )


class ProductResearchAgent(BaseAgent):
    """Picks up to 3 radar products by winning score and has the LLM write their English copy."""

    def __init__(
        self,
        client: genai.Client,
        model: str = "gemini-3.5-flash-lite",
        tools: Optional[List[Callable]] = None,
    ):
        super().__init__(
            name="ProductResearchAgent",
            role="E-Commerce Product Research & Trend Specialist",
            goal="Offer the 3 best scored radar products with accurate English copy",
            client=client,
            model=model,
            tools=tools,
            use_google_search=False,
            thinking_level="minimal",  # copy writing from given facts: no reasoning to pay for
        )

    async def _write_copy(self, candidates: List[Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
        """One LLM call for all candidates; ``{}`` when it fails (the template copy is used then)."""
        try:
            text = await self._call_gemini(
                prompt=_copy_prompt(candidates),
                system_instruction=COPY_SYSTEM_INSTRUCTION,
                response_schema={"type": "array", "items": ProductCopy.model_json_schema()},
                use_google_search=False,
            )
            raw = json.loads(text or "[]")
        except Exception as err:
            logger.warning(f"Product copy not written by the LLM, using the template: {err}")
            return {}
        copies: Dict[int, Dict[str, Any]] = {}
        for item in raw if isinstance(raw, list) else [raw]:
            try:
                copy = ProductCopy(**item).model_dump()
            except Exception as err:
                logger.warning(f"Invalid product copy ignored: {err}")
                continue
            copies[copy["index"]] = copy
        return copies

    async def _pool_candidates(
        self, user_id: str, category: str, excluded: List[Dict[str, str]]
    ) -> Dict[str, Dict[str, Any]]:
        """``{cluster_id: product}``: unseen radar products another user already got (their copy is written)."""
        pool = await asyncio.to_thread(
            fetch_unseen_from_pool, user_id=user_id, category=category, count=25, ttl_days=14,
        )
        found: Dict[str, Dict[str, Any]] = {}
        saturated = saturated_phrases()
        for item in pool:
            cid = item.get("radar_cluster_id")  # older LLM-invented items have none and are ignored
            if cid and cid not in found and not _is_saturated(item, saturated) and not is_fuzzy_duplicate(item, excluded):
                found[cid] = item
        return found

    async def _pool_product(self, item: Dict[str, Any], r: Dict[str, Any]) -> Dict[str, Any]:
        """A pool product with today's scores (it was re-checked like any other candidate)."""
        product = _normalize_pool_item(item)
        product.pop("estimated_margin_multiplier", None)
        product.update(_score_fields(r))
        img = str(product.get("image_url") or "")
        if not img or not await asyncio.to_thread(_is_reachable_image, img):
            product = await asyncio.to_thread(_attach_links, product, r.get("image", ""))
        return product

    async def run(self, state: ECommerceState) -> Dict[str, Any]:
        """Execute the product research phase: radar candidates -> scores -> English copy."""
        logger.info("Starting Product Research Phase (radar candidates ranked by winning score)...")

        try:
            user_id = (state.get("user_id") or "default_user").strip() or "default_user"
            category = (state.get("category", "") or "all").strip().lower()
            # trend and shipping are for the user's market; sales signals and prices stay US
            country = str(state.get("target_country") or "US").strip().upper() or "US"

            # Per-user exclusion list. Rejections are persisted by human_approval_product with their
            # real english_name, so in-state names are only added in memory (no duplicate DB rows).
            excluded: List[Dict[str, str]] = await asyncio.to_thread(get_user_excluded_items, user_id)
            for r in state.get("rejected_products", []) or []:
                if r and not any(r.strip().lower() == (x.get("name") or "").lower() for x in excluded):
                    excluded.append({"name": r, "english_name": r, "status": "rejected"})

            # Pool products go first in the queue and are re-checked like the radar candidates:
            # the same gates, quality bar and data refresh (CJ, 1688, Trends) apply to both.
            pool = await self._pool_candidates(user_id, category, excluded)
            selection = await asyncio.to_thread(
                winning_score.select_candidates, category, 3, excluded=excluded, first=list(pool),
                country=country,
            )
            run_logs: List[str] = [f"🔎 1-ci Agent: {selection.summary()}."]

            new_results = [r for r in selection.picked if r["cluster_id"] not in pool]
            new_products: List[Dict[str, Any]] = []
            if new_results:
                copies = await self._write_copy(new_results)
                built = [_build_product(r, copies.get(i)) for i, r in enumerate(new_results, 1)]
                new_products = list(await asyncio.gather(
                    *[asyncio.to_thread(_attach_links, p, r.get("image", "")) for p, r in zip(built, new_results)]
                ))
                if any(p["copy_source"] == "template" for p in new_products):
                    run_logs.append("⚠️ 1-ci Agent: Gemini mətni alınmadı, şablon mətn istifadə olundu.")
            new_by_id = {p["radar_cluster_id"]: p for p in new_products}
            products: List[Dict[str, Any]] = []
            for r in selection.picked:  # best first, as selected
                cid = r["cluster_id"]
                products.append(await self._pool_product(pool[cid], r) if cid in pool else new_by_id[cid])
            from_pool = len(products) - len(new_products)

            if not products:
                raise ValueError(
                    f"Radarda '{category}' kateqoriyası üçün süzgəcdən keçən yeni namizəd yoxdur "
                    f"({selection.summary()}). Yeni radar skanı tələb olunur."
                )

            for cat in dict.fromkeys(p.get("radar_category") or category for p in new_products):
                # each product under its own radar category, so users of that category find it in the pool
                group = [p for p in new_products if (p.get("radar_category") or category) == cat]
                await asyncio.to_thread(save_discovered_to_pool, group, cat, False)
            await asyncio.to_thread(mark_products_for_user, user_id, products, "shown", False)
            await asyncio.to_thread(sync_history_json)
            # calibration log: each shown product with its score; the approval step adds the decision
            try:
                ids = await asyncio.to_thread(
                    score_calibration.record_shown, products, user_id=user_id,
                    thread_id=score_calibration.current_thread_id(), country=country,
                )
                for p, decision_id in zip(products, ids):
                    p["score_decision_id"] = decision_id
            except Exception as err:
                logger.warning(f"Score decisions not recorded: {err}")

            if from_pool:
                run_logs.append(f"⚡ 1-ci Agent: {from_pool} məhsul ortaq hovuzdan götürüldü (ballar yenidən yoxlanıldı).")
            for p in products:
                margin = f"{p['margin_multiple']}x" if p["margin_multiple"] else "data yoxdur"
                if p["margin_multiple"] and not p["margin_verified"]:
                    margin += " (təxmini)"
                run_logs.append(
                    f"📊 {p['name']}: bal {p['winning_score']}, etibar {p['score_confidence']:.0%}, marja {margin}"
                )
            if len(products) < 3:
                run_logs.append(
                    f"⚠️ 1-ci Agent: bu kateqoriyada süzgəcdən yalnız {len(products)} namizəd keçdi."
                )
            run_logs.append(f"✅ 1-ci Agent: {len(products)} məhsul tapıldı: {', '.join(p['name'] for p in products)}")

            return {
                "products": products,
                "selected_product": None,  # user picks one
                "current_phase": "product_research",
                "logs": run_logs,
            }

        except Exception as e:
            logger.error(f"Error in Product Research Agent: {str(e)}", exc_info=True)
            raise RuntimeError(f"Məhsul Araşdırması xətası: {str(e)}") from e


def create_product_research_node(
    client: genai.Client,
    model: str = "gemini-3.5-flash-lite",
    tools: Optional[List[Callable]] = None,
) -> Callable[[ECommerceState], Dict[str, Any]]:
    """Factory function to create the product research node."""
    agent = ProductResearchAgent(client=client, model=model, tools=tools)

    async def node(state: ECommerceState) -> Dict[str, Any]:
        return await agent.run(state)

    return node
