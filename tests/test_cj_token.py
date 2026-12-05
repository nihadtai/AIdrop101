"""CJ access token: kept on disk, reused after a restart, renewed before it expires. No network."""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tools.cj_dropshipping_tool as cj

KEY = "CJ123@api@not-a-real-key"


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def _data(token: str, days: float = 180, refresh: str = "r1") -> dict:
    now = time.time()
    return {
        "accessToken": token, "accessTokenExpiryDate": _iso(now + days * 86400),
        "refreshToken": refresh, "refreshTokenExpiryDate": _iso(now + 180 * 86400),
    }


@pytest.fixture
def cj_env(tmp_path, monkeypatch):
    """``answers[path]`` = list of CJ answers given in turn (``None`` = request failed)."""
    monkeypatch.setattr(cj, "CJ_TOKEN_PATH", tmp_path / "cj_token.json")
    monkeypatch.setattr(cj, "_CJ_TOKEN_CACHE", {"token": None, "expires_at": 0})
    monkeypatch.setenv("CJ_API_KEY", KEY)
    calls: list = []
    answers: dict = {"getAccessToken": [], "refreshAccessToken": []}

    def fake_post(path, body):
        calls.append((path, body))
        return answers[path].pop(0) if answers[path] else None

    monkeypatch.setattr(cj, "_post_auth", fake_post)
    return calls, answers


def _restart() -> None:
    cj._CJ_TOKEN_CACHE.clear()
    cj._CJ_TOKEN_CACHE.update({"token": None, "expires_at": 0})


def test_token_is_saved_and_reused_after_a_restart(cj_env):
    calls, answers = cj_env
    answers["getAccessToken"].append(_data("t1"))
    assert cj.get_cj_access_token() == "t1"
    assert calls == [("getAccessToken", {"apiKey": KEY})]
    text = cj.CJ_TOKEN_PATH.read_text(encoding="utf-8")
    assert json.loads(text)["token"] == "t1" and KEY not in text  # the API key itself is never stored
    if os.name == "posix":
        assert cj.CJ_TOKEN_PATH.stat().st_mode & 0o777 == 0o600

    _restart()
    assert cj.get_cj_access_token() == "t1" and len(calls) == 1  # read from disk, CJ not asked


def test_token_is_renewed_one_day_before_it_expires(cj_env):
    calls, answers = cj_env
    answers["getAccessToken"].append(_data("t1", days=0.5))
    answers["refreshAccessToken"].append(_data("t2", refresh="r2"))
    assert cj.get_cj_access_token() == "t1"
    assert cj.get_cj_access_token() == "t2"
    assert calls[-1] == ("refreshAccessToken", {"refreshToken": "r1"})
    assert json.loads(cj.CJ_TOKEN_PATH.read_text(encoding="utf-8"))["refresh_token"] == "r2"


def test_failed_refresh_asks_for_a_new_token(cj_env):
    calls, answers = cj_env
    answers["getAccessToken"] += [_data("t1", days=0.5), _data("t3")]
    cj.get_cj_access_token()
    assert cj.get_cj_access_token() == "t3"  # the refresh answer is None
    assert [path for path, _ in calls] == ["getAccessToken", "refreshAccessToken", "getAccessToken"]


def test_cj_down_keeps_a_token_that_still_works(cj_env):
    _, answers = cj_env
    answers["getAccessToken"].append(_data("t1", days=0.5))
    cj.get_cj_access_token()
    assert cj.get_cj_access_token() == "t1"  # refresh and new token both failed; t1 is valid for 12 more hours


def test_a_new_api_key_needs_a_new_token(cj_env, monkeypatch):
    calls, answers = cj_env
    answers["getAccessToken"] += [_data("t1"), _data("t9")]
    cj.get_cj_access_token()
    monkeypatch.setenv("CJ_API_KEY", "CJ999@api@another-key")
    _restart()
    assert cj.get_cj_access_token() == "t9"
    assert calls[-1] == ("getAccessToken", {"apiKey": "CJ999@api@another-key"})


def test_no_key_means_no_request(cj_env, monkeypatch):
    calls, _ = cj_env
    monkeypatch.delenv("CJ_API_KEY")
    assert cj.get_cj_access_token() is None and calls == []


def test_reset_forgets_the_token(cj_env):
    calls, answers = cj_env
    answers["getAccessToken"] += [_data("t1"), _data("t2")]
    cj.get_cj_access_token()
    cj.reset_cj_token()
    assert not cj.CJ_TOKEN_PATH.exists()
    assert cj.get_cj_access_token() == "t2" and len(calls) == 2
