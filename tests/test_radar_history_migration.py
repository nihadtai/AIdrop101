"""radar_history adds the columns of newer sources to a database created before them."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tools.radar_common as rc
import tools.radar_history as rh


def test_old_database_gets_the_new_columns(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "RADAR_DATA_DIR", tmp_path)
    old = sqlite3.connect(tmp_path / "radar_history.db")
    old.execute(
        "CREATE TABLE observations (source TEXT NOT NULL, item_key TEXT NOT NULL, list_type TEXT NOT NULL DEFAULT '', "
        "observed_at TEXT NOT NULL, origin TEXT, category TEXT, rank INTEGER, best_rank INTEGER, price REAL, "
        "compare_at REAL, available INTEGER, reviews INTEGER, rating REAL, pct_change INTEGER, title TEXT, "
        "image TEXT, url TEXT, PRIMARY KEY (source, item_key, list_type, observed_at))"
    )
    old.execute("INSERT INTO observations (source, item_key, observed_at, title) VALUES ('amazon', 'B1', '2026-12-01', 'Old')")
    old.commit()
    old.close()

    assert rh.add_observations([{
        "source": "meta_ad", "item_key": "https://s.com/products/x", "observed_at": "2026-12-06T00:00:00+00:00",
        "title": "Chopper", "views": 7, "posted_at": "2026-10-01T00:00:00+00:00",
    }]) == 1
    with rh.connect() as conn:
        rows = {r["source"]: dict(r) for r in conn.execute("SELECT * FROM observations")}
        assert conn.execute("SELECT COUNT(*) FROM ads_cache").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM social_cache").fetchone()[0] == 0
    assert rows["amazon"]["title"] == "Old" and rows["amazon"]["views"] is None
    assert rows["meta_ad"]["views"] == 7 and rows["meta_ad"]["posted_at"].startswith("2026-10-01")
