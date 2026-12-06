import json
import logging
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CATALOG_FILE = PROJECT_ROOT / "data" / "winning_catalog.json"
_CATALOG_LOCK = threading.Lock()


def load_catalog(user_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Load saved winning products catalog from disk (optionally scoped to a specific user_id)."""
    with _CATALOG_LOCK:
        if not CATALOG_FILE.exists():
            return []
        try:
            data = json.loads(CATALOG_FILE.read_text(encoding="utf-8"))
            items = data if isinstance(data, list) else []
        except Exception as err:
            logger.warning(f"Failed to read winning_catalog.json: {err}")
            return []
    if user_id:
        uid = user_id.strip()
        return [it for it in items if (it.get("user_id") or "default_user") == uid]
    return items


def _write_catalog(items: List[Dict[str, Any]]) -> None:
    CATALOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    CATALOG_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def save_catalog_item(entry: Dict[str, Any]) -> Dict[str, Any]:
    """Upsert a winning product + automated supply + storefront entry into winning_catalog.json."""
    item = dict(entry)
    if not item.get("id"):
        item["id"] = f"win_{uuid.uuid4().hex[:10]}"
    if not item.get("created_at"):
        item["created_at"] = datetime.now().isoformat(timespec="seconds")
    item_uid = (item.get("user_id") or "default_user").strip() or "default_user"
    item["user_id"] = item_uid

    with _CATALOG_LOCK:
        items = []
        if CATALOG_FILE.exists():
            try:
                raw = json.loads(CATALOG_FILE.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    items = raw
            except Exception:
                items = []

        # Deduplicate ONLY within the same user_id & (id OR normalized product name + thread/binding)
        prod_name = str((item.get("product") or {}).get("name") or "").strip().lower()
        b_sku = str(item.get("binding_sku") or "").strip().lower()
        existing_idx = next(
            (
                i
                for i, cur in enumerate(items)
                if cur.get("id") == item["id"]
                or (
                    (cur.get("user_id") or "default_user") == item_uid
                    and prod_name
                    and str((cur.get("product") or {}).get("name") or "").strip().lower() == prod_name
                    and (not b_sku or str(cur.get("binding_sku") or "").strip().lower() == b_sku)
                )
            ),
            None,
        )
        if existing_idx is not None:
            item["id"] = items[existing_idx].get("id", item["id"])
            items[existing_idx] = item
        else:
            items.insert(0, item)

        # Keep latest 200 catalog items across tenants with bounded memory
        _write_catalog(items[:200])

    return item


def get_catalog_item(item_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Retrieve a single catalog entry by ID (or binding_sku)."""
    key = (item_id or "").strip()
    for item in load_catalog(user_id=user_id):
        if item.get("id") == key or (item.get("binding_sku") and item.get("binding_sku") == key):
            return item
    return None


def delete_catalog_item(item_id: str, user_id: Optional[str] = None) -> bool:
    """Remove a catalog entry by ID (scoped to user_id when provided)."""
    with _CATALOG_LOCK:
        if not CATALOG_FILE.exists():
            return False
        try:
            raw = json.loads(CATALOG_FILE.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                return False
        except Exception:
            return False

        uid = user_id.strip() if user_id else None
        filtered = [
            cur for cur in raw
            if not (
                cur.get("id") == item_id
                and (uid is None or (cur.get("user_id") or "default_user") == uid)
            )
        ]
        if len(filtered) == len(raw):
            return False
        _write_catalog(filtered)
        return True
