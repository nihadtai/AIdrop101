"""
ApexCart Multi-Tenant SaaS Security Layer
=========================================
- Constant-time scrypt password hashing
- HttpOnly JWT access tokens (carrying user_id, tenant_id, plan)
- Fernet symmetric encryption for per-workspace API keys
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import jwt
from cryptography.fernet import Fernet, InvalidToken

JWT_COOKIE_NAME = "apexcart_session"
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = int(os.getenv("APEXCART_JWT_HOURS", "168"))  # 7 days


def _get_jwt_secret() -> str:
    secret = os.getenv("APEXCART_JWT_SECRET") or os.getenv("JWT_SECRET")
    if secret:
        return secret
    # Deterministic local fallback derived from workspace path so restarts keep sessions valid locally
    seed = f"apexcart-local-dev-{os.path.abspath(os.path.dirname(__file__))}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()


def _get_fernet() -> Fernet:
    raw = os.getenv("APEXCART_FERNET_KEY")
    if raw:
        return Fernet(raw.encode("utf-8"))
    derived = hashlib.sha256(f"fernet-{_get_jwt_secret()}".encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(derived))


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt${base64.b64encode(salt).decode('ascii')}${base64.b64encode(dk).decode('ascii')}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, salt_b64, dk_b64 = encoded.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(dk_b64)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def create_jwt_token(user_id: str, tenant_id: str, email: str, plan: str = "free_trial") -> str:
    now = datetime.now(timezone.utc)
    payload: Dict[str, Any] = {
        "sub": user_id,
        "tenant_id": tenant_id,
        "email": email,
        "plan": plan,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=JWT_EXPIRE_HOURS)).timestamp()),
    }
    return jwt.encode(payload, _get_jwt_secret(), algorithm=JWT_ALGORITHM)


def decode_jwt_token(token: str) -> Optional[Dict[str, Any]]:
    if not token:
        return None
    try:
        return jwt.decode(token, _get_jwt_secret(), algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError:
        return None


def extract_token_from_request(request: Any) -> Optional[str]:
    if request is None:
        return None
    cookie_token = request.cookies.get(JWT_COOKIE_NAME) if hasattr(request, "cookies") else None
    if cookie_token:
        return cookie_token
    auth = request.headers.get("Authorization", "") if hasattr(request, "headers") else ""
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return None


def encrypt_secret(plaintext: str) -> str:
    if not plaintext:
        return ""
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_secret(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return _get_fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, Exception):
        return ""


def mask_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 6:
        return "*" * len(value)
    return f"{value[:4]}...{value[-4:]}"
