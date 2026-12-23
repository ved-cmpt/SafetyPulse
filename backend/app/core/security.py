"""Opaque session tokens (stored hashed) and CSRF tokens derived from the session token."""

from __future__ import annotations

import hashlib
import hmac
import secrets

from app.core.config import get_settings

SESSION_COOKIE = "sp_session"
CSRF_COOKIE = "sp_csrf"
CSRF_HEADER = "X-CSRF-Token"


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def csrf_for(token: str) -> str:
    key = get_settings().session_secret.encode()
    return hmac.new(key, b"csrf:" + token.encode(), hashlib.sha256).hexdigest()


def csrf_valid(token: str, presented: str | None) -> bool:
    if not presented:
        return False
    return hmac.compare_digest(csrf_for(token), presented)


def hash_client_key(value: str) -> str:
    """Hash an IP or other client identifier before storing it for rate limiting."""
    key = get_settings().session_secret.encode()
    return hmac.new(key, b"client:" + value.encode(), hashlib.sha256).hexdigest()[:32]
