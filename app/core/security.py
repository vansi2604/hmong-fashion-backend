import hashlib
import hmac
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Union
from app.core.config import settings

logger = logging.getLogger(__name__)

try:
    import jwt
except ImportError:
    jwt = None
    logger.warning("PyJWT library not installed. JWT token functions are disabled.")


def hash_password(password: str) -> str:
    """Hashes a password using PBKDF2 with SHA-256 and a random 16-byte salt."""
    salt = os.urandom(16).hex()
    key = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        100_000,
    ).hex()
    return f"{salt}${key}"


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verifies a plain password against the stored salt$hash string."""
    try:
        salt, expected_key = hashed_password.split("$", 1)
        actual_key = hashlib.pbkdf2_hmac(
            "sha256",
            plain_password.encode("utf-8"),
            salt.encode("utf-8"),
            100_000,
        ).hex()
        return hmac.compare_digest(actual_key, expected_key)
    except Exception:
        return False


def generate_refresh_token() -> str:
    """Generates an opaque cryptographically secure 64-byte URL-safe string."""
    return secrets.token_urlsafe(64)


def create_access_token(
    subject: Union[str, int],
    email: Optional[str] = None,
    roles: Optional[List[str]] = None,
    permissions: Optional[List[str]] = None,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """Generates a signed JWT access token containing user roles and permissions."""
    if jwt is None:
        raise RuntimeError("PyJWT chưa được cài đặt. Vui lòng chạy `uv sync` hoặc `pip install pyjwt`.")

    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.access_token_expire_minutes))

    to_encode: Dict[str, Any] = {
        "sub": str(subject),
        "email": email or "",
        "roles": roles or [],
        "permissions": permissions or [],
        "iat": now,
        "exp": expire,
    }

    return jwt.encode(
        to_encode,
        settings.secret_key,
        algorithm=settings.algorithm,
    )


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    """Decodes and validates a JWT access token."""
    if jwt is None:
        return None

    try:
        payload = jwt.decode(
            token,
            settings.secret_key,
            algorithms=[settings.algorithm],
        )
        return payload
    except Exception:
        return None
