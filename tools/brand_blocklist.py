"""
Brand terms marked with "Brenddir" on the product approval screen
=================================================================

Kept in ``data/radar/brand_blocklist.json`` and added to the brand gate of the winning score
(``tools.winning_score``), next to the brand lists in ``config/radar_sources.json``.

A term is global: it hides matching radar products from every user. In a multi-user
deployment only admins should be able to add terms. A wrong term is removed by deleting its
entry from the file.
"""

from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path
from typing import Any, Dict, List

from tools import radar_common

MIN_LENGTH = 3
MAX_LENGTH = 60
_LOCK = threading.Lock()

# Words that would hide a whole product type (or every title) and are never a brand on their own.
GENERIC_WORDS = frozenset({
    "the", "our", "your", "my", "his", "her", "for", "and", "with", "new", "all", "one", "two",
    "set", "pack", "kit", "pcs", "piece", "pieces", "mini", "pro", "max", "plus", "ultra", "best",
    "original", "classic", "premium", "luxury", "deluxe", "upgraded", "professional", "official",
    "home", "kitchen", "pet", "dog", "cat", "baby", "kids", "women", "womens", "men", "mens",
    "car", "bag", "box", "cup", "mug", "lamp", "light", "bottle", "case", "cover", "holder",
    "stand", "organizer", "storage", "tool", "tools", "toy", "toys", "gift", "electric", "portable",
    "wireless", "smart", "automatic", "large", "small", "soft", "black", "white", "pink", "blue",
    "red", "green", "gold", "silver", "clear", "natural", "organic", "holiday", "christmas",
    # materials and the devices a product is made for
    "titanium", "stainless", "steel", "silicone", "bamboo", "wood", "wooden", "glass", "ceramic",
    "cotton", "leather", "metal", "plastic", "acrylic", "linen", "velvet", "satin", "silk", "wool",
    "iphone", "ipad", "airpods", "macbook", "galaxy", "travel", "outdoor", "indoor", "garden",
    "bathroom", "bedroom", "office", "desk", "wall", "water", "coffee", "magnetic", "heated",
    "cordless", "rechargeable", "foldable", "handheld", "adjustable", "waterproof", "reusable",
})


def blocklist_path() -> Path:
    return radar_common.RADAR_DATA_DIR / "brand_blocklist.json"


def _read() -> Dict[str, Any]:
    try:
        data = json.loads(blocklist_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"terms": []}
    if not isinstance(data, dict) or not isinstance(data.get("terms"), list):
        return {"terms": []}
    return data


def clean_term(term: Any) -> str:
    """Lower case, single spaces, no surrounding punctuation or ®/™; "" when the term is too short,
    too long or a generic word."""
    text = re.sub("[®™]", " ", str(term or "")).replace("’", "'")
    text = re.sub(r"\s+", " ", text).strip().strip(",;:!?()[]{}\"'|").strip().lower()
    if text.endswith(".") and text.count(".") == 1:
        text = text[:-1].strip()  # a sentence dot, not the dots of "e.l.f."
    if not MIN_LENGTH <= len(text) <= MAX_LENGTH or text in GENERIC_WORDS:
        return ""
    return text


def load_terms() -> List[str]:
    return [str(t["term"]) for t in _read()["terms"] if isinstance(t, dict) and t.get("term")]


def add_term(term: Any, *, added_by: str = "", example: str = "") -> str:
    """Add ``term``; returns the stored form, or "" when it is not usable. Adding twice keeps one entry."""
    clean = clean_term(term)
    if not clean:
        return ""
    with _LOCK:
        data = _read()
        if clean not in {t.get("term") for t in data["terms"] if isinstance(t, dict)}:
            data["terms"].append({
                "term": clean,
                "added_by": str(added_by or "")[:80],
                "added_at": radar_common.utc_now_iso(),
                "example": str(example or "")[:160],
            })
            path = blocklist_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, path)
    return clean
