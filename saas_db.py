"""
ApexCart Multi-Tenant SaaS Database Layer (SQLAlchemy 2.0)
==========================================================
Defaults to local SQLite (`data/apexcart_saas.db`) and switches seamlessly to
PostgreSQL with connection pooling when `DATABASE_URL` is configured.
"""

from __future__ import annotations

import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.orm import DeclarativeBase, Session, relationship, sessionmaker

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_SQLITE_URL = f"sqlite:///{(DATA_DIR / 'apexcart_saas.db').as_posix()}"
DATABASE_URL = os.getenv("DATABASE_URL", DEFAULT_SQLITE_URL)

PLAN_TIERS: Dict[str, Dict[str, Any]] = {
    "free_trial": {
        "name": "Free Trial",
        "price_monthly": 0,
        "price_annual": 0,
        "pipelines_limit": 3,
        "videos_limit": 3,
        "stores_limit": 1,
        "radar_scans_limit": 20,
    },
    "starter": {
        "name": "Starter",
        "price_monthly": 29,
        "price_annual": 22,
        "pipelines_limit": 15,
        "videos_limit": 20,
        "stores_limit": 3,
        "radar_scans_limit": 200,
    },
    "growth_pro": {
        "name": "Growth Pro",
        "price_monthly": 79,
        "price_annual": 59,
        "pipelines_limit": 60,
        "videos_limit": 100,
        "stores_limit": 15,
        "radar_scans_limit": 1000,
    },
    "agency": {
        "name": "Agency",
        "price_monthly": 199,
        "price_annual": 149,
        "pipelines_limit": 300,
        "videos_limit": 500,
        "stores_limit": 100,
        "radar_scans_limit": 10000,
    },
}


def _build_engine(url: str):
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False}, future=True)
    return create_engine(url, pool_size=20, max_overflow=40, pool_pre_ping=True, future=True)


engine = _build_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return uuid.uuid4().hex


def slugify_workspace(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", (name or "workspace").lower()).strip("-") or "workspace"
    return f"{base[:28]}-{uuid.uuid4().hex[:6]}"


class User(Base):
    __tablename__ = "saas_users"

    id = Column(String(36), primary_key=True, default=_uuid)
    email = Column(String(255), unique=True, index=True, nullable=False)
    full_name = Column(String(120), nullable=False, default="")
    password_hash = Column(String(255), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)

    workspaces = relationship("Workspace", back_populates="owner", cascade="all, delete-orphan")


class Workspace(Base):
    __tablename__ = "saas_workspaces"

    id = Column(String(36), primary_key=True, default=_uuid)
    owner_id = Column(String(36), ForeignKey("saas_users.id"), nullable=False, index=True)
    name = Column(String(120), nullable=False, default="My Store Workspace")
    slug = Column(String(80), unique=True, index=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)

    owner = relationship("User", back_populates="workspaces")
    subscription = relationship("Subscription", back_populates="workspace", uselist=False, cascade="all, delete-orphan")
    quota = relationship("UsageQuota", back_populates="workspace", uselist=False, cascade="all, delete-orphan")
    integrations = relationship("WorkspaceIntegration", back_populates="workspace", cascade="all, delete-orphan")


class Subscription(Base):
    __tablename__ = "saas_subscriptions"

    id = Column(String(36), primary_key=True, default=_uuid)
    workspace_id = Column(String(36), ForeignKey("saas_workspaces.id"), unique=True, nullable=False)
    plan_tier = Column(String(32), default="free_trial", nullable=False)
    billing_cycle = Column(String(16), default="monthly", nullable=False)  # monthly | annual
    status = Column(String(24), default="active", nullable=False)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    workspace = relationship("Workspace", back_populates="subscription")


class UsageQuota(Base):
    __tablename__ = "saas_usage_quotas"

    id = Column(String(36), primary_key=True, default=_uuid)
    workspace_id = Column(String(36), ForeignKey("saas_workspaces.id"), unique=True, nullable=False)
    pipelines_used = Column(Integer, default=0, nullable=False)
    videos_used = Column(Integer, default=0, nullable=False)
    stores_used = Column(Integer, default=0, nullable=False)
    radar_scans_used = Column(Integer, default=0, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    workspace = relationship("Workspace", back_populates="quota")


class WorkspaceIntegration(Base):
    __tablename__ = "saas_workspace_integrations"
    __table_args__ = (UniqueConstraint("workspace_id", "key_name", name="uq_ws_key"),)

    id = Column(String(36), primary_key=True, default=_uuid)
    workspace_id = Column(String(36), ForeignKey("saas_workspaces.id"), nullable=False, index=True)
    key_name = Column(String(80), nullable=False)
    encrypted_value = Column(Text, nullable=False, default="")
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    workspace = relationship("Workspace", back_populates="integrations")


class PipelineRunSnapshot(Base):
    __tablename__ = "saas_pipeline_snapshots"

    id = Column(String(36), primary_key=True, default=_uuid)
    workspace_id = Column(String(64), index=True, nullable=False)
    status = Column(String(32), default="idle", nullable=False)
    current_stage = Column(String(64), default="", nullable=False)
    state_json = Column(Text, default="{}", nullable=False)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


def init_saas_db() -> None:
    Base.metadata.create_all(bind=engine)


def get_db() -> Session:
    return SessionLocal()


def serialize_workspace_overview(ws: Workspace) -> Dict[str, Any]:
    plan_key = ws.subscription.plan_tier if ws.subscription else "free_trial"
    tier = PLAN_TIERS.get(plan_key, PLAN_TIERS["free_trial"])
    q = ws.quota
    return {
        "workspace_id": ws.id,
        "name": ws.name,
        "slug": ws.slug,
        "plan": {
            "tier": plan_key,
            "name": tier["name"],
            "billing_cycle": ws.subscription.billing_cycle if ws.subscription else "monthly",
            "status": ws.subscription.status if ws.subscription else "active",
            "price_monthly": tier["price_monthly"],
            "price_annual": tier["price_annual"],
        },
        "quotas": {
            "pipelines": {"used": q.pipelines_used if q else 0, "limit": tier["pipelines_limit"]},
            "videos": {"used": q.videos_used if q else 0, "limit": tier["videos_limit"]},
            "stores": {"used": q.stores_used if q else 0, "limit": tier["stores_limit"]},
            "radar_scans": {"used": q.radar_scans_used if q else 0, "limit": tier["radar_scans_limit"]},
        },
    }


def persist_pipeline_snapshot(workspace_id: str, status: str, current_stage: str, state_json: str) -> None:
    try:
        db = SessionLocal()
        try:
            snap = db.query(PipelineRunSnapshot).filter_by(workspace_id=workspace_id).first()
            if snap is None:
                snap = PipelineRunSnapshot(
                    workspace_id=workspace_id,
                    status=status,
                    current_stage=current_stage,
                    state_json=state_json,
                )
                db.add(snap)
            else:
                snap.status = status
                snap.current_stage = current_stage
                snap.state_json = state_json
            db.commit()
        finally:
            db.close()
    except Exception:
        pass
