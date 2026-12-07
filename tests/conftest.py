"""Shared test guards: no test may reach Gemini through the dropship-fit screen or the 1688 listing
check, nor write into the real product catalogue (the radar trackers feed it)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def no_screen_llm(monkeypatch):
    """Agent 1's candidate screen asks Gemini when a key is configured; tests pass their own LLM."""
    import tools.product_screen as ps

    def refuse(model):
        def call(prompt, system, schema):
            raise RuntimeError("no Gemini in tests: pass llm= to product_screen.screen")
        return call

    monkeypatch.setattr(ps, "_default_llm", refuse)
    monkeypatch.setattr(ps, "is_available", lambda: False)  # as without a key: cached answers only

    # the same for the check of 1688 listings: as without a key, every listing counts
    import tools.source_1688 as s1688

    monkeypatch.setattr(s1688, "_default_llm", refuse)
    monkeypatch.setattr(s1688, "can_verify", lambda cfg: False)


@pytest.fixture(autouse=True)
def catalog_dir(tmp_path, monkeypatch):
    """Every test gets its own catalogue database: the radar trackers write into it as they scan."""
    import tools.catalog.db as catalog_db

    path = tmp_path / "catalog"
    monkeypatch.setattr(catalog_db, "CATALOG_DIR", path)
    # the paid catalogue sources (api.sh, Keepa) stay off: a test sets its own key and fake web
    monkeypatch.delenv("APISH_API_KEY", raising=False)
    monkeypatch.delenv("KEEPA_API_KEY", raising=False)
    return path
