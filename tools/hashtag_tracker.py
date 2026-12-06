"""
TikTok and Instagram hashtags: products in viral videos and posts
=================================================================

``run("tiktok")`` / ``run("instagram")`` read the newest top posts of shopping hashtags
(#founditonamazon, #amazonfinds, #kitchengadgets, ...) with an Apify actor, keep the recent and
popular ones and name their product with ``tools.social_product_extract`` (a linked store
product page, otherwise Gemini). Every named post becomes an observation:

* ``source`` ``tiktok_video`` / ``instagram_post``, ``item_key`` = the post id, ``list_type``
  ``hashtag``, ``title`` = the product name, ``category`` = the one Gemini chose,
* ``views`` = plays (Instagram photos: likes), ``posted_at`` = when it was posted,
  ``origin`` = ``@creator``, ``url`` = the post, ``image`` = the cover (or the linked product's
  photo, then also ``price``).

A post seen again in a later run is recorded again (its views grow) without asking Gemini
again. Store domains linked in captions go to the dropship store validator.

One run serves every category (the hashtags are not per category) and reads
``hashtags_per_run`` hashtags of the config list in turn, at most once per ``ttl_hours``.
Posts whose names Gemini could not give are kept and asked again in the next run (no Apify cost).

    python -m tools.hashtag_tracker --platform tiktok [--force] [--hashtags gadgets,amazonfinds] [--max 30]
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from tools import apify_adapter, radar_common, radar_history, shopify_store_validator, social_product_extract

logger = logging.getLogger(__name__)

LIST_TYPE = "hashtag"
_STATE_KEY = "all"
_MAX_PENDING = 200
_LOCK = threading.Lock()

_COMMON: Dict[str, Any] = {
    "enabled": True,
    "hashtags_per_run": 3,
    "results_per_hashtag": 30,
    "max_age_days": 30,
    "min_views": 50000,
    "min_likes": 2000,           # posts without a play count (photos, carousels)
    "ttl_hours": 72,
    "retry_after_hours": 12,
    "start_usd": 0.0,
    "timeout_s": 600,
    "hashtags": [],
}


def _num(value: Any) -> Optional[int]:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _iso(value: Any) -> Optional[str]:
    parsed = radar_common.parse_iso(str(value or "").replace("Z", "+00:00")) if value else None
    return parsed.astimezone(timezone.utc).replace(microsecond=0).isoformat() if parsed else None


def _tiktok_post(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    post_id = str(row.get("id") or "").strip()
    if not post_id or not row.get("webVideoUrl"):
        return None
    author = (row.get("authorMeta") or {}).get("name") or ""
    return {
        "id": post_id, "caption": str(row.get("text") or ""), "views": _num(row.get("playCount")),
        "likes": _num(row.get("diggCount")), "posted_at": _iso(row.get("createTimeISO")),
        "url": str(row["webVideoUrl"]), "image": str((row.get("videoMeta") or {}).get("coverUrl") or ""),
        "author": str(author), "hashtag": str(row.get("input") or (row.get("searchHashtag") or {}).get("name") or ""),
        "ad": bool(row.get("isAd")), "shop": bool(row.get("hasTikTokShopProduct")),
    }


def _instagram_post(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    post_id = str(row.get("id") or row.get("shortCode") or "").strip()
    if not post_id or not row.get("url"):
        return None
    views = _num(row.get("videoPlayCount")) or _num(row.get("igPlayCount"))
    likes = _num(row.get("likesCount"))
    return {
        "id": post_id, "caption": str(row.get("caption") or ""), "views": views,
        "likes": likes if likes is not None and likes >= 0 else None,  # -1: likes hidden
        "posted_at": _iso(row.get("timestamp")), "url": str(row["url"]), "image": str(row.get("displayUrl") or ""),
        "author": str(row.get("ownerUsername") or ""),
        "hashtag": str(row.get("inputUrl") or "").rstrip("/").rsplit("/", 1)[-1],
        "ad": bool(row.get("paidPartnership")), "shop": False,
    }


@dataclass(frozen=True)
class Platform:
    name: str
    source: str           # observation source
    purpose: str          # Apify spend cap
    defaults: Dict[str, Any]
    run_input: Callable[[List[str], int], Dict[str, Any]]
    post: Callable[[Dict[str, Any]], Optional[Dict[str, Any]]]


PLATFORMS: Dict[str, Platform] = {
    "tiktok": Platform(
        "tiktok", "tiktok_video", "tiktok_hashtag",
        {**_COMMON, "actor": "clockworks~tiktok-hashtag-scraper", "per_result_usd": 0.002},
        lambda tags, n: {"hashtags": tags, "resultsPerPage": n, "shouldDownloadVideos": False,
                         "shouldDownloadCovers": False},
        _tiktok_post,
    ),
    "instagram": Platform(
        "instagram", "instagram_post", "instagram_hashtag",
        {**_COMMON, "actor": "apify~instagram-hashtag-scraper", "per_result_usd": 0.0023,
         "hashtags_per_run": 2, "min_views": 20000, "min_likes": 1000},
        lambda tags, n: {"hashtags": tags, "resultsType": "posts", "resultsLimit": n},
        _instagram_post,
    ),
}


def platform_config(platform: str) -> Dict[str, Any]:
    p = PLATFORMS[platform]
    return {**p.defaults, **((radar_common.load_radar_config().get(platform) or {}).get("hashtag") or {})}


def is_available(platform: str) -> bool:
    """Enabled, an Apify token, and a Gemini key to name the products (no paid run without one)."""
    return (
        bool(platform_config(platform).get("enabled"))
        and bool(apify_adapter.get_token())
        and social_product_extract.is_available()
    )


# ──────────────────────────── ONE RUN ────────────────────────────────────────

def keep_post(post: Dict[str, Any], cfg: Dict[str, Any], now: datetime) -> bool:
    """Recent enough and popular enough to say something about demand."""
    posted = radar_common.parse_iso(post.get("posted_at"))
    if posted is None or now - posted > timedelta(days=float(cfg["max_age_days"])):
        return False
    if post.get("views") is not None:
        return post["views"] >= int(cfg["min_views"])
    return (post.get("likes") or 0) >= int(cfg["min_likes"])


def _hashtags_for(cfg: Dict[str, Any], start: int) -> List[str]:
    tags = [str(t).lstrip("#").strip().lower() for t in cfg.get("hashtags") or [] if str(t).strip()]
    n = min(max(1, int(cfg["hashtags_per_run"])), len(tags))
    return [tags[(start + i) % len(tags)] for i in range(n)]


def _fetch(p: Platform, tags: List[str], cfg: Dict[str, Any], per_tag: int) -> List[Dict[str, Any]]:
    total = len(tags) * per_tag
    return apify_adapter.run_actor(
        cfg["actor"], p.run_input(tags, per_tag),
        max_charge_usd=float(cfg["start_usd"]) + total * float(cfg["per_result_usd"]) + 0.01,
        start_usd=float(cfg["start_usd"]),
        per_result_usd=float(cfg["per_result_usd"]),
        timeout_s=int(cfg["timeout_s"]),
        purpose=p.purpose,
    )


def _hours_since(iso: Optional[str], now: datetime) -> float:
    at = radar_common.parse_iso(iso)
    return float("inf") if at is None else max(0.0, (now - at).total_seconds() / 3600)


def _category(answer: Dict[str, Any]) -> str:
    if answer.get("category"):
        return str(answer["category"])
    votes = radar_common.category_votes([str(answer.get("product") or "")])
    return max(votes.items(), key=lambda kv: kv[1])[0] if votes else "general"


def observation(p: Platform, post: Dict[str, Any], answer: Dict[str, Any], observed_at: str) -> Dict[str, Any]:
    linked = answer.get("via") == "link"
    return {
        "source": p.source, "item_key": post["id"], "list_type": LIST_TYPE, "observed_at": observed_at,
        "origin": f"@{post['author']}" if post.get("author") else None, "category": _category(answer),
        "title": answer["product"], "url": post["url"],
        "image": (answer.get("image") if linked else "") or post.get("image") or None,
        "price": answer.get("price") if linked else None,
        "views": post["views"] if post.get("views") is not None else post.get("likes"),
        "posted_at": post.get("posted_at"),
    }


def run(
    platform: str,
    category: Optional[str] = None,
    *,
    force: bool = False,
    hashtags: Optional[List[str]] = None,
    max_per_hashtag: Optional[int] = None,
    llm: Optional[social_product_extract.LLM] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Read the next hashtags (or ``hashtags``) when the last run is older than ``ttl_hours`` (or
    ``force``). ``category`` is the radar cycle's category: it does not narrow the run. Raises
    nothing: a failure is returned in ``error``.
    """
    p = PLATFORMS[platform]
    cfg = platform_config(platform)
    now = now or datetime.now(timezone.utc)
    snapshots = radar_common.SnapshotStore(p.purpose)
    with _LOCK:
        state = snapshots.load(_STATE_KEY) or {}
        if not force:
            if _hours_since(state.get("fetched_at"), now) < float(cfg["ttl_hours"]):
                return {"ran": False, "reason": "fresh", "category": category}
            if state.get("last_error") and _hours_since(state.get("last_attempt_at"), now) < float(cfg["retry_after_hours"]):
                return {"ran": False, "reason": "retry_later", "category": category, "error": state["last_error"]}
        if not is_available(platform):
            return {"ran": False, "reason": "not_configured", "category": category}
        start = int(state.get("next_hashtag", 0))
        tags = [t.lstrip("#").lower() for t in hashtags] if hashtags else _hashtags_for(cfg, start)
        if not tags:
            return {"ran": False, "reason": "no_hashtags", "category": category}

        now_iso = now.replace(microsecond=0).isoformat()
        try:
            rows = _fetch(p, tags, cfg, int(max_per_hashtag or cfg["results_per_hashtag"]))
        except apify_adapter.ApifyError as err:
            logger.warning(f"{platform} hashtags failed: {err}")
            state.update(last_attempt_at=now_iso, last_error=str(err))
            snapshots.save(_STATE_KEY, state)
            return {"ran": False, "reason": "error", "category": category, "error": str(err)}

        stats: Dict[str, Dict[str, int]] = {t: {"rows": 0, "kept": 0, "named": 0} for t in tags}
        posts: Dict[str, Dict[str, Any]] = {}
        for row in rows:
            post = p.post(row) if isinstance(row, dict) else None
            if not post:
                continue
            tag = stats.setdefault(post["hashtag"] or "?", {"rows": 0, "kept": 0, "named": 0})
            tag["rows"] += 1
            if keep_post(post, cfg, now) and post["id"] not in posts:
                tag["kept"] += 1
                posts[post["id"]] = post
        for post in state.get("pending") or []:  # unnamed last time: no new Apify cost
            if post.get("id") not in posts and keep_post(post, cfg, now):
                posts[post["id"]] = post
        # paid data first: kept even if naming fails below
        state.update({"fetched_at": now_iso, "last_attempt_at": now_iso, "last_error": None,
                      "next_hashtag": start + len(tags) if not hashtags else start,
                      "pending": list(posts.values())[:_MAX_PENDING]})
        snapshots.save(_STATE_KEY, state)

        named = social_product_extract.extract_products(p.source, list(posts.values()), llm=llm, now=now)
        answers = named["products"]
        observations = []
        for post in posts.values():
            answer = answers.get(post["id"])
            if answer and answer.get("product"):
                observations.append(observation(p, post, answer, now_iso))
                stats.setdefault(post["hashtag"] or "?", {"rows": 0, "kept": 0, "named": 0})["named"] += 1
        try:
            recorded = radar_history.add_observations(observations)
        except Exception as err:
            logger.warning(f"{platform} hashtag observations not recorded: {err}")
            recorded = 0

        candidates = []
        for post in posts.values():
            answer = answers.get(post["id"]) or {}
            for link in named["links"].get(post["id"]) or []:
                candidates.append({
                    "domain": link, "category": _category(answer) if answer.get("product") else "",
                    "ad_started": post.get("posted_at"), "ad_url": link, "page_name": f"@{post.get('author')}",
                })
        stores: Dict[str, Any] = {}
        if candidates:
            try:
                stores = shopify_store_validator.consider_candidates(candidates, now=now)
            except Exception as err:
                logger.warning(f"Store discovery from {platform} captions failed: {err}")
                stores = {"error": f"{type(err).__name__}: {err}"}

        state.update({
            "rows": len(rows), "hashtags": tags, "per_hashtag": stats,
            "pending": [post for post in posts.values() if post["id"] not in answers][:_MAX_PENDING],
            "top": sorted(
                ({k: o[k] for k in ("title", "category", "views", "posted_at", "url")} for o in observations),
                key=lambda o: -(o["views"] or 0),
            )[:20],
        })
        snapshots.save(_STATE_KEY, state)
    return {
        "ran": True, "category": category, "hashtags": tags, "rows": len(rows), "kept": len(posts),
        "named": len(observations), "unnamed": len(state["pending"]), "recorded": recorded,
        "per_hashtag": stats, "stores": stores,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="TikTok/Instagram heşteqləri: viral videolardakı məhsullar")
    parser.add_argument("--platform", choices=sorted(PLATFORMS), required=True)
    parser.add_argument("--force", action="store_true", help="ttl_hours gözləmədən işə sal")
    parser.add_argument("--hashtags", help="vergüllə heşteqlər (default: config siyahısından növbəti)")
    parser.add_argument("--max", type=int, help="heşteq başına post")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        from dotenv import load_dotenv

        load_dotenv(radar_common.PROJECT_ROOT / ".env")
    except ImportError:
        pass
    tags = [t.strip() for t in args.hashtags.split(",") if t.strip()] if args.hashtags else None
    result = run(args.platform, force=args.force, hashtags=tags, max_per_hashtag=args.max)
    print(json.dumps(result, ensure_ascii=False, indent=1, default=str))
    return 0 if result.get("ran") else 1


if __name__ == "__main__":
    raise SystemExit(main())
