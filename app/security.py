from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from .config import settings

_secret = settings.secret_key.encode("utf-8")
_session_secret = hashlib.sha256(b"ymd-web-session:" + _secret).hexdigest()
_token_secret = hashlib.sha256(b"ymd-web-token:" + _secret).digest()

_serializer = URLSafeTimedSerializer(_session_secret, salt="ymd-web-session")
_fernet = Fernet(base64.urlsafe_b64encode(_token_secret))

SESSION_COOKIE = "ymd_session"
SESSION_MAX_AGE = 60 * 60 * 24 * 7
PBKDF2_ITERATIONS = 210_000


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return (
        f"pbkdf2_sha256${PBKDF2_ITERATIONS}$"
        f"{base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt_b64, digest_b64 = stored.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        rounds = int(iterations)
        if not 1 <= rounds <= 1_000_000:
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def create_session(user_id: int, username: str) -> str:
    payload: dict[str, Any] = {"uid": user_id, "u": username, "ts": int(time.time())}
    return _serializer.dumps(payload)


def read_session(token: str) -> dict[str, Any] | None:
    try:
        data = _serializer.loads(token, max_age=SESSION_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return None
    return data if isinstance(data, dict) else None


def encrypt_token(token: str) -> bytes:
    return _fernet.encrypt(token.encode("utf-8"))


def decrypt_token(encrypted: bytes | None) -> str | None:
    if not encrypted:
        return None
    try:
        return _fernet.decrypt(encrypted).decode("utf-8")
    except (InvalidToken, UnicodeDecodeError):
        return None
