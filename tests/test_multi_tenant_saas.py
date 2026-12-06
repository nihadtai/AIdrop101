"""Automated tests for ApexCart Multi-Tenant SaaS Security, DB, and FastAPI routes."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from saas_security import decrypt_secret, encrypt_secret, hash_password, mask_secret, verify_password
from webapp import app, session_manager

client = TestClient(app)


def test_password_and_fernet_helpers():
    h = hash_password("Str0ngPass!2026")
    assert verify_password("Str0ngPass!2026", h) is True
    assert verify_password("wrong", h) is False

    enc = encrypt_secret("sk_live_apexcart_987654321")
    assert enc != "sk_live_apexcart_987654321"
    assert decrypt_secret(enc) == "sk_live_apexcart_987654321"
    assert mask_secret("sk_live_apexcart_987654321") == "sk_l...4321"


def test_register_login_workspace_and_encrypted_keys():
    unique_email = f"founder-{uuid.uuid4().hex[:8]}@apexcart.test"
    reg = client.post(
        "/api/auth/register",
        json={
            "email": unique_email,
            "password": "TestPassword123!",
            "full_name": "Alex Founder",
            "workspace_name": "Alex Dropship",
        },
    )
    assert reg.status_code == 200, reg.text
    body = reg.json()
    assert body["ok"] is True
    ws_id = body["workspace"]["workspace_id"]
    assert body["workspace"]["plan"]["tier"] == "free_trial"

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["authenticated"] is True
    assert me.json()["workspace"]["workspace_id"] == ws_id

    # Save an encrypted tenant key and confirm masked response
    save_res = client.post(
        "/api/workspace/integrations",
        json={"keys": {"CJ_API_KEY": "cj_secret_tenant_key_9999"}},
    )
    assert save_res.status_code == 200
    assert save_res.json()["saved"] == 1

    keys_res = client.get("/api/workspace/integrations")
    assert keys_res.status_code == 200
    cj_entry = next(i for i in keys_res.json()["integrations"] if i["key"] == "CJ_API_KEY")
    assert cj_entry["configured"] is True
    assert cj_entry["source"] == "workspace"
    assert cj_entry["masked"] == "cj_s...9999"

    # Upgrade plan tier
    up = client.post(
        "/api/workspace/plan",
        json={"plan_tier": "growth_pro", "billing_cycle": "annual"},
    )
    assert up.status_code == 200
    assert up.json()["workspace"]["plan"]["tier"] == "growth_pro"
    assert up.json()["workspace"]["quotas"]["pipelines"]["limit"] == 60

    # Pipeline status resolves to tenant session
    st = client.get("/api/pipeline/status")
    assert st.status_code == 200
    assert session_manager.get_session(ws_id) is not None

    # Logout & re-login
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").json()["authenticated"] is False

    login = client.post(
        "/api/auth/login",
        json={"email": unique_email, "password": "TestPassword123!"},
    )
    assert login.status_code == 200
    assert login.json()["workspace"]["workspace_id"] == ws_id


def test_demo_guest_sandbox():
    res = client.post("/api/auth/demo-guest")
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert data["is_sandbox"] is True
    assert data["workspace"]["plan"]["tier"] == "free_trial"
