"""Signed, expiring session token: user_id.timestamp.hmac (stand-in for an SSO session)."""
from __future__ import annotations

import hashlib
import hmac
import time
from typing import Optional


def _mac(secret: str, user_id: str, issued_at: int) -> str:
    return hmac.new(secret.encode("utf-8"), f"{user_id}.{issued_at}".encode("utf-8"), hashlib.sha256).hexdigest()


def sign(secret: str, user_id: str, now: Optional[int] = None) -> str:
    if not secret:
        raise ValueError("secret must not be empty")
    issued_at = int(time.time() if now is None else now)
    return f"{user_id}.{issued_at}.{_mac(secret, user_id, issued_at)}"


def verify(secret: str, token, max_age: int, now: Optional[int] = None) -> Optional[str]:
    if not secret or not isinstance(token, str):
        return None
    parts = token.split(".")
    if len(parts) != 3:
        return None
    user_id, ts, mac = parts
    if not ts.isdigit():
        return None
    issued_at = int(ts)
    current = int(time.time() if now is None else now)
    if issued_at > current or current - issued_at > max_age:
        return None
    if not hmac.compare_digest(mac, _mac(secret, user_id, issued_at)):
        return None
    return user_id
