"""Shared test guards: no test may reach Gemini through the dropship-fit screen or the 1688 listing check."""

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
