"""
Dropship fit of radar candidates (Gemini)
=========================================

The radar ranks products by how fast they sell, not by whether a small store can dropship them:
Amazon's best sellers are full of tablecloths, pee pads, licensed mugs and cameras. Before
Agent 1 pays for a 1688 search, a Google Trends series or a Meta ad check, Gemini (a flash-lite
model, ``scoring.screen.model``) judges the candidates in batches:

* ``fit`` 0-100: how likely the product can be a winner for a store that dropships from China to
  the US and sells through TikTok and Meta video ads at $25-60;
* ``flags``: what is wrong with it (``FLAGS``); one of ``scoring.screen.drop_flags`` (a brand or
  licensed product, an adult product) drops a candidate whatever its fit;
* ``name``: a generic English product name, and ``keyword``: the 2-3 words people search for it
  with (Agent 1 uses it for the trend and the ad check instead of the title's first words).

Products users approved, and products they rejected *with* a reason, go into the prompt as
examples (``tools.score_calibration.decision_examples``); a plain rejection does not, since users
reject to see other products. Answers are cached per cluster and title (``screen_cache``), so a
candidate is asked once. Nothing here raises: without a key or an answer a candidate is simply
not screened, and Agent 1 goes on as before.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from tools import radar_common

logger = logging.getLogger(__name__)

AGENT_NAME = "ProductScreen"
PROMPT_VERSION = "v2"  # part of the cache key: a new prompt asks every candidate again

FLAGS = (
    "brand_or_licensed", "commodity", "regulated", "needs_certification",
    "fragile_or_heavy", "personalized_or_seasonal", "adult",
)
FLAG_LABELS = {
    "brand_or_licensed": "brend/lisenziya",
    "commodity": "adi məhsul",
    "regulated": "tənzimlənən məhsul",
    "needs_certification": "sertifikat tələb edir",
    "fragile_or_heavy": "ağır və ya sınan",
    "personalized_or_seasonal": "fərdi və ya mövsümi",
    "adult": "yetkinlər üçün",
}
REASON_LABELS = {  # score_calibration.REJECT_REASONS, as the examples tell them to the model
    "brand": "a brand or licensed product",
    "commodity": "an ordinary product sold everywhere",
    "low_margin": "the margin is too low",
    "saturated": "too many stores already sell it",
    "other": "not wanted",
}

SYSTEM = (
    "You screen candidate products for a small online store that dropships from Chinese suppliers "
    "(1688, AliExpress) to buyers in the US and sells one product at a time through TikTok and "
    "Facebook/Instagram video ads, at $25-60. Answer for every candidate id you are given.\n"
    "- fit: 0-100, how likely the product can be a winning product for such a store.\n"
    "  High: a light, unbreakable, one-size gadget or accessory that solves a visible problem or has "
    "a wow effect a 10-second video can show, that people do not find in every supermarket, with "
    "nothing to certify.\n"
    "  Low: everyday commodities sold everywhere (towels, tablecloths, pee pads, plain mugs, basic "
    "kitchen utensils), branded or licensed goods, products that need a licence, certificate or "
    "safety file (cosmetics applied to skin, supplements, food, medical devices, car seats), "
    "cameras and complex electronics (returns, certification), heavy, bulky or fragile items, "
    "clothing sold by size, personalized or seasonal-only items, adult products.\n"
    "- flags: every problem that applies:\n"
    "  brand_or_licensed: a brand US shoppers know (Stanley, BruMate, Apple, Ninja), or licensed "
    "characters, teams, universities and franchises (Snoopy, Disney, NFL, 'Collegiate Edition'); an "
    "unknown seller's name in front of a generic product is NOT a brand;\n"
    "  fragile_or_heavy: glass, ceramic or porcelain, or over about 2 kg or bigger than a shoebox; "
    "metal, wood, silicone and plastic items of normal size are not;\n"
    "  commodity, regulated, needs_certification, personalized_or_seasonal, adult.\n"
    "- name: the product as a shopper would search for it, generic English, 2-6 words, no brand.\n"
    "- keyword: the 2-3 words people type into Google for this kind of product, e.g. "
    "'vegetable chopper', 'dog chew toy', 'car seat organizer'.\n"
    "Judge the product, not the listing: ignore pack sizes, colours and marketing words in the title."
)

SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "products": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "fit": {"type": "integer", "description": "0-100"},
                    "flags": {"type": "array", "items": {"type": "string", "enum": list(FLAGS)}},
                    "name": {"type": "string"},
                    "keyword": {"type": "string"},
                },
                "required": ["id", "fit", "flags", "name", "keyword"],
            },
        },
    },
    "required": ["products"],
}

# (prompt, system instruction, JSON schema) -> the model's JSON text
LLM = Callable[[str, str, Dict[str, Any]], str]


def _default_llm(model: str) -> LLM:
    from tools.social_product_extract import gemini_llm  # lazy: imports the Gemini client

    return lambda prompt, system, schema: gemini_llm(prompt, system, schema, agent=AGENT_NAME, model=model)


def is_available() -> bool:
    from tools.social_product_extract import is_available as has_key

    return has_key()


# ──────────────────────────── CACHE ──────────────────────────────────────────

def cache_key(cluster_id: str, title: str) -> str:
    digest = hashlib.sha1((title or "").strip().lower().encode("utf-8")).hexdigest()[:12]
    return f"{PROMPT_VERSION}:{cluster_id}:{digest}"


def cached(pairs: Sequence[Tuple[str, str]]) -> Dict[str, Dict[str, Any]]:
    """``{cluster_id: answer}`` of the ``(cluster_id, title)`` pairs already screened (one read)."""
    from tools.scoring_data import _cache_get_many  # lazy: scoring_data imports the clustering code

    keys = {cache_key(cid, title): cid for cid, title in pairs}
    hits = _cache_get_many("screen_cache", list(keys))
    return {keys[k]: hit["payload"] for k, hit in hits.items()}


def _store(answers: Dict[str, Dict[str, Any]], titles: Dict[str, str], at: str) -> None:
    from tools.scoring_data import _cache_put

    for cid, answer in answers.items():
        _cache_put("screen_cache", cache_key(cid, titles[cid]), answer, at)


# ──────────────────────────── PROMPT ─────────────────────────────────────────

def _candidate_line(r: Dict[str, Any]) -> str:
    from tools.winning_score import SOURCE_LABELS  # lazy: winning_score imports this module

    margin = r["pillars"]["margin"].details if "margin" in r.get("pillars", {}) else {}
    sources = sorted({SOURCE_LABELS.get(e.get("source"), e.get("source"))
                      for e in r["pillars"]["velocity"].evidence}) if "velocity" in r.get("pillars", {}) else []
    return json.dumps({
        "id": r["cluster_id"], "title": str(r.get("title") or "")[:200], "category": r.get("category") or "",
        "price_usd": margin.get("retail_price_usd"), "seen_on": sources,
    }, ensure_ascii=False)


def _examples_text(examples: Optional[Dict[str, List[Any]]]) -> str:
    if not examples or not (examples.get("good") or examples.get("bad")):
        return ""
    lines = ["The store owner's earlier decisions (follow their taste):"]
    lines += [f"- approved: {t}" for t in examples.get("good") or []]
    lines += [f"- rejected, {REASON_LABELS.get(reason, 'not wanted')}: {t}" for t, reason in examples.get("bad") or []]
    return "\n".join(lines) + "\n\n"


def _clean(row: Dict[str, Any]) -> Dict[str, Any]:
    try:
        fit = max(0, min(100, int(row.get("fit"))))
    except (TypeError, ValueError):
        fit = 0
    keyword = " ".join(re.findall(r"[a-z]{2,}", str(row.get("keyword") or "").lower())[:4])
    return {
        "fit": fit,
        "flags": [f for f in dict.fromkeys(row.get("flags") or []) if f in FLAGS],
        "name": re.sub(r"\s+", " ", str(row.get("name") or "")).strip()[:80],
        "keyword": keyword if len(keyword.split()) >= 2 else "",
    }


def _ask(batch: List[Dict[str, Any]], llm: LLM, examples_text: str) -> Dict[str, Dict[str, Any]]:
    prompt = examples_text + "Candidates (one JSON object per line):\n" + "\n".join(_candidate_line(r) for r in batch)
    data = json.loads(llm(prompt, SYSTEM, SCHEMA))
    rows = data.get("products") if isinstance(data, dict) else data
    wanted = {r["cluster_id"] for r in batch}
    return {str(row["id"]): _clean(row) for row in rows or [] if isinstance(row, dict) and str(row.get("id")) in wanted}


# ──────────────────────────── ENTRY POINTS ───────────────────────────────────

def screen(
    candidates: List[Dict[str, Any]],
    cfg: Dict[str, Any],
    *,
    llm: Optional[LLM] = None,
    examples: Optional[Dict[str, List[Any]]] = None,
) -> Dict[str, Dict[str, Any]]:
    """
    ``{cluster_id: {"fit", "flags", "name", "keyword"}}`` for the scored candidates that are
    screened: from the cache, the others asked in batches of ``batch_size``. A candidate whose
    batch fails stays unscreened (and is asked again next run). Raises nothing.
    """
    if not cfg.get("enabled", True) or not candidates:
        return {}
    titles = {r["cluster_id"]: str(r.get("title") or "") for r in candidates}
    answers = cached(list(titles.items()))
    missing = [r for r in candidates if r["cluster_id"] not in answers]
    if not missing:
        return answers
    if llm is None:
        if not is_available():
            return answers
        llm = _default_llm(str(cfg.get("model") or "gemini-3.5-flash-lite"))
    if examples is None:
        try:
            from tools.score_calibration import decision_examples

            examples = decision_examples(int(cfg.get("examples", 12)))
        except Exception as err:
            logger.debug(f"Screen examples not read: {err}")
            examples = None
    text = _examples_text(examples)
    size = max(1, int(cfg.get("batch_size", 30)))
    for start in range(0, len(missing), size):
        batch = missing[start:start + size]
        try:
            got = _ask(batch, llm, text)
        except Exception as err:
            logger.warning(f"Dropship fit not screened ({len(batch)} candidates): {str(err)[:200]}")
            continue
        _store(got, titles, radar_common.utc_now_iso())
        answers.update(got)
    return answers


def reject_reason(answer: Optional[Dict[str, Any]], min_fit: float, drop_flags: Sequence[str] = ()) -> str:
    """Why a screened candidate is not worth a lookup ("" when it passes or was not screened):
    a fit under ``min_fit``, or one of ``drop_flags`` (a brand stays a brand whatever its fit)."""
    if not answer:
        return ""
    if float(answer.get("fit", 100)) >= min_fit and not set(answer.get("flags") or []) & set(drop_flags):
        return ""
    labels = [FLAG_LABELS[f] for f in answer.get("flags") or [] if f in FLAG_LABELS]
    detail = f"uyğunluq {answer.get('fit')}" + (f": {', '.join(labels)}" if labels else "")
    return f"dropship üçün uyğun deyil ({detail})"
