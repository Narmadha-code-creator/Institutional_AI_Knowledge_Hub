"""Password hashing, signed tokens and role-based access."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time

ROLE_RANK = {"student": 1, "staff": 2, "admin": 3}
ROLES = list(ROLE_RANK)


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000)
    return digest.hex(), salt


def verify_password(password: str, expected_hash: str, salt: str) -> bool:
    got, _ = hash_password(password, salt)
    return hmac.compare_digest(got, expected_hash)


def can_access(user_role: str, min_role: str) -> bool:
    return ROLE_RANK.get(user_role, 0) >= ROLE_RANK.get(min_role, 99)


def make_token(username: str, role: str, secret: str, hours: int = 12) -> str:
    payload = f"{username}|{role}|{int(time.time() + hours * 3600)}"
    sig = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f"{payload}|{sig}".encode()).decode()


def parse_token(token: str, secret: str) -> dict | None:
    try:
        raw = base64.urlsafe_b64decode(token.encode()).decode()
        username, role, expiry, sig = raw.split("|")
        payload = f"{username}|{role}|{expiry}"
        good = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, good) or int(expiry) < time.time():
            return None
        return {"username": username, "role": role}
    except Exception:
        return None
