"""
ApexCart Multi-Tenant SaaS Auth, Workspace & Encrypted Integrations Router
==========================================================================
Mounted cleanly into `webapp.py` without breaking any existing endpoints.
"""

from __future__ import annotations

import os
import secrets
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from saas_db import (
    PLAN_TIERS,
    SessionLocal,
    Subscription,
    UsageQuota,
    User,
    Workspace,
    WorkspaceIntegration,
    init_saas_db,
    serialize_workspace_overview,
    slugify_workspace,
)
from saas_security import (
    JWT_COOKIE_NAME,
    JWT_EXPIRE_HOURS,
    create_jwt_token,
    decode_jwt_token,
    decrypt_secret,
    encrypt_secret,
    extract_token_from_request,
    hash_password,
    mask_secret,
    verify_password,
)

init_saas_db()

router = APIRouter(tags=["ApexCart SaaS"])

INTEGRATION_KEYS = [
    "GEMINI_API_KEY",
    "CJ_API_KEY",
    "ALIEXPRESS_APP_KEY",
    "ALIEXPRESS_APP_SECRET",
    "SHOPIFY_SHOP_URL",
    "SHOPIFY_ACCESS_TOKEN",
    "FAL_KEY",
    "ELEVENLABS_API_KEY",
    "POSTIZ_API_KEY",
    "POSTIZ_API_URL",
    "META_ACCESS_TOKEN",
    "META_AD_ACCOUNT_ID",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
]


class RegisterPayload(BaseModel):
    email: str = Field(..., min_length=4, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)
    full_name: str = Field(default="", max_length=120)
    workspace_name: str = Field(default="", max_length=120)


class LoginPayload(BaseModel):
    email: str = Field(..., min_length=4, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class PlanUpdatePayload(BaseModel):
    plan_tier: str
    billing_cycle: str = "monthly"


class IntegrationUpdatePayload(BaseModel):
    keys: Dict[str, str]


def _set_auth_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=JWT_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=os.getenv("APEXCART_COOKIE_SECURE", "0") == "1",
        max_age=JWT_EXPIRE_HOURS * 3600,
        path="/",
    )


def _resolve_auth_context(request: Request) -> Optional[Dict[str, Any]]:
    token = extract_token_from_request(request)
    if not token:
        return None
    return decode_jwt_token(token)


@router.post("/api/auth/register")
async def saas_register(payload: RegisterPayload, response: Response):
    email = payload.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")

    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.email == email).first()
        if existing:
            raise HTTPException(status_code=409, detail="An account with this email already exists.")

        user = User(
            email=email,
            full_name=(payload.full_name or email.split("@")[0]).strip(),
            password_hash=hash_password(payload.password),
        )
        db.add(user)
        db.flush()

        ws_name = (payload.workspace_name or f"{user.full_name}'s Store").strip()
        ws = Workspace(
            owner_id=user.id,
            name=ws_name,
            slug=slugify_workspace(ws_name),
        )
        db.add(ws)
        db.flush()

        sub = Subscription(workspace_id=ws.id, plan_tier="free_trial", billing_cycle="monthly", status="active")
        quota = UsageQuota(workspace_id=ws.id)
        db.add(sub)
        db.add(quota)
        db.commit()
        db.refresh(ws)

        token = create_jwt_token(user.id, ws.id, user.email, "free_trial")
        _set_auth_cookie(response, token)
        return {
            "ok": True,
            "user": {"id": user.id, "email": user.email, "full_name": user.full_name},
            "workspace": serialize_workspace_overview(ws),
        }
    finally:
        db.close()


@router.post("/api/auth/login")
async def saas_login(payload: LoginPayload, response: Response):
    email = payload.email.strip().lower()
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).first()
        if not user or not verify_password(payload.password, user.password_hash):
            raise HTTPException(status_code=401, detail="Invalid email or password.")

        ws = db.query(Workspace).filter(Workspace.owner_id == user.id).first()
        if ws is None:
            ws = Workspace(owner_id=user.id, name=f"{user.full_name}'s Store", slug=slugify_workspace(user.full_name))
            db.add(ws)
            db.flush()
            db.add(Subscription(workspace_id=ws.id, plan_tier="free_trial"))
            db.add(UsageQuota(workspace_id=ws.id))
            db.commit()
            db.refresh(ws)

        plan_tier = ws.subscription.plan_tier if ws.subscription else "free_trial"
        token = create_jwt_token(user.id, ws.id, user.email, plan_tier)
        _set_auth_cookie(response, token)
        return {
            "ok": True,
            "user": {"id": user.id, "email": user.email, "full_name": user.full_name},
            "workspace": serialize_workspace_overview(ws),
        }
    finally:
        db.close()


@router.post("/api/auth/demo-guest")
async def saas_demo_guest(response: Response):
    """Instant 1-click Free Sandbox account for frictionless evaluation."""
    guest_hex = secrets.token_hex(4)
    email = f"sandbox-{guest_hex}@apexcart.local"
    db = SessionLocal()
    try:
        user = User(
            email=email,
            full_name=f"Sandbox {guest_hex[:4].upper()}",
            password_hash=hash_password(secrets.token_urlsafe(16)),
        )
        db.add(user)
        db.flush()

        ws = Workspace(owner_id=user.id, name="Free Sandbox", slug=slugify_workspace("sandbox"))
        db.add(ws)
        db.flush()
        db.add(Subscription(workspace_id=ws.id, plan_tier="free_trial"))
        db.add(UsageQuota(workspace_id=ws.id))
        db.commit()
        db.refresh(ws)

        token = create_jwt_token(user.id, ws.id, user.email, "free_trial")
        _set_auth_cookie(response, token)
        return {
            "ok": True,
            "is_sandbox": True,
            "user": {"id": user.id, "email": user.email, "full_name": user.full_name},
            "workspace": serialize_workspace_overview(ws),
        }
    finally:
        db.close()


@router.post("/api/auth/logout")
async def saas_logout(response: Response):
    response.delete_cookie(JWT_COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/api/auth/me")
async def saas_me(request: Request):
    ctx = _resolve_auth_context(request)
    if not ctx:
        return {"authenticated": False, "user": None, "workspace": None}
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id == ctx["sub"]).first()
        ws = db.query(Workspace).filter(Workspace.id == ctx["tenant_id"]).first()
        if not user or not ws:
            return {"authenticated": False, "user": None, "workspace": None}
        return {
            "authenticated": True,
            "user": {"id": user.id, "email": user.email, "full_name": user.full_name},
            "workspace": serialize_workspace_overview(ws),
        }
    finally:
        db.close()


@router.get("/api/workspace/overview")
async def workspace_overview(request: Request):
    ctx = _resolve_auth_context(request)
    if not ctx:
        return {
            "authenticated": False,
            "workspace_id": "default_user",
            "name": "Local Workspace",
            "slug": "local-workspace",
            "plan": {
                "tier": "free_trial",
                "name": "Free Trial",
                "billing_cycle": "monthly",
                "status": "active",
                "price_monthly": 0,
                "price_annual": 0,
            },
            "quotas": {
                "pipelines": {"used": 0, "limit": 3},
                "videos": {"used": 0, "limit": 3},
                "stores": {"used": 0, "limit": 1},
                "radar_scans": {"used": 0, "limit": 20},
            },
            "tiers": PLAN_TIERS,
        }
    db = SessionLocal()
    try:
        ws = db.query(Workspace).filter(Workspace.id == ctx["tenant_id"]).first()
        if not ws:
            raise HTTPException(status_code=404, detail="Workspace not found.")
        data = serialize_workspace_overview(ws)
        data["authenticated"] = True
        data["tiers"] = PLAN_TIERS
        return data
    finally:
        db.close()


@router.post("/api/workspace/plan")
async def update_workspace_plan(payload: PlanUpdatePayload, request: Request, response: Response):
    if payload.plan_tier not in PLAN_TIERS:
        raise HTTPException(status_code=400, detail="Unknown plan tier.")
    if payload.billing_cycle not in ("monthly", "annual"):
        raise HTTPException(status_code=400, detail="Invalid billing cycle.")
    ctx = _resolve_auth_context(request)
    if not ctx:
        raise HTTPException(status_code=401, detail="Sign in to change workspace plan.")

    db = SessionLocal()
    try:
        ws = db.query(Workspace).filter(Workspace.id == ctx["tenant_id"]).first()
        if not ws or not ws.subscription:
            raise HTTPException(status_code=404, detail="Workspace subscription not found.")
        ws.subscription.plan_tier = payload.plan_tier
        ws.subscription.billing_cycle = payload.billing_cycle
        db.commit()
        db.refresh(ws)

        token = create_jwt_token(ctx["sub"], ws.id, ctx.get("email", ""), payload.plan_tier)
        _set_auth_cookie(response, token)
        return {"ok": True, "workspace": serialize_workspace_overview(ws)}
    finally:
        db.close()


@router.get("/api/workspace/integrations")
async def get_workspace_integrations(request: Request):
    ctx = _resolve_auth_context(request)
    tenant_id = ctx["tenant_id"] if ctx else None
    stored: Dict[str, str] = {}
    if tenant_id:
        db = SessionLocal()
        try:
            rows = db.query(WorkspaceIntegration).filter(WorkspaceIntegration.workspace_id == tenant_id).all()
            for row in rows:
                stored[row.key_name] = decrypt_secret(row.encrypted_value)
        finally:
            db.close()

    items = []
    for k in INTEGRATION_KEYS:
        val = stored.get(k) or os.getenv(k, "")
        source = "workspace" if stored.get(k) else ("server_env" if os.getenv(k) else "unset")
        items.append(
            {
                "key": k,
                "configured": bool(val),
                "source": source,
                "masked": mask_secret(val) if val else "",
            }
        )
    return {"workspace_id": tenant_id or "default_user", "integrations": items}


@router.post("/api/workspace/integrations")
async def save_workspace_integrations(payload: IntegrationUpdatePayload, request: Request):
    ctx = _resolve_auth_context(request)
    if not ctx:
        raise HTTPException(status_code=401, detail="Sign in to save encrypted workspace keys.")
    tenant_id = ctx["tenant_id"]
    db = SessionLocal()
    try:
        saved = 0
        for key_name, raw_val in payload.keys.items():
            if key_name not in INTEGRATION_KEYS:
                continue
            cleaned = (raw_val or "").strip()
            if not cleaned or "..." in cleaned:
                continue
            row = (
                db.query(WorkspaceIntegration)
                .filter(
                    WorkspaceIntegration.workspace_id == tenant_id,
                    WorkspaceIntegration.key_name == key_name,
                )
                .first()
            )
            enc = encrypt_secret(cleaned)
            if row is None:
                db.add(WorkspaceIntegration(workspace_id=tenant_id, key_name=key_name, encrypted_value=enc))
            else:
                row.encrypted_value = enc
            saved += 1
        db.commit()
        return {"ok": True, "saved": saved}
    finally:
        db.close()
