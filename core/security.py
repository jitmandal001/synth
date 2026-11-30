# Level 3: the security tools. Pure functions: no database, no HTTP.
# Services (Step 6) and dependencies (Step 7) call these.
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from pwdlib import PasswordHash

from core.config import get_settings
from core.exceptions import InvalidTokenError

# Argon2id with pwdlib's recommended settings (64 MB memory, 3 passes): slow and
# memory-hungry on purpose. ~20 ms per hash here; costly for an attacker trying millions.
_password_hash = PasswordHash.recommended()


# ---------- passwords ----------

def hash_password(password: str) -> str:
    """Turn a plain password into an Argon2 hash for users.hashed_password."""
    return _password_hash.hash(password)          # random salt → different hash every call


def verify_password(password: str, hashed_password: str) -> bool:
    """True if the typed password matches the stored hash."""
    return _password_hash.verify(password, hashed_password)


# ---------- access tokens (JWT) ----------

def create_access_token(user_id: int) -> str:
    """A signed JWT that proves "I am user <user_id>" until it expires."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),                      # JWT standard: subject must be a string
        "type": "access",                         # reject other token kinds used as access tokens
        "iat": now,                               # issued at
        "exp": now + timedelta(minutes=settings.access_token_minutes),  # expires
    }
    return jwt.encode(
        payload,
        settings.jwt_secret_key.get_secret_value(),  # the signing key
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(token: str) -> int:
    """Check the signature and expiry, and return the user id. Raises InvalidTokenError."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key.get_secret_value(),
            algorithms=[settings.jwt_algorithm],  # only accept the algorithm we sign with
            options={"require": ["exp", "sub"]},  # a token without these is invalid
        )
    except jwt.InvalidTokenError as exc:          # bad signature, expired, malformed, ...
        raise InvalidTokenError("Invalid or expired token.") from exc

    if payload.get("type") != "access":
        raise InvalidTokenError("Invalid or expired token.")
    return int(payload["sub"])


# ---------- refresh tokens ----------

def new_refresh_token() -> tuple[str, str]:
    """Return (raw, hash). Send raw to the client once; store only the hash."""
    raw = secrets.token_urlsafe(64)               # 64 random bytes, ~86 URL-safe characters
    return raw, hash_refresh_token(raw)


def hash_refresh_token(raw: str) -> str:
    """SHA-256 hex (64 chars). Same input → same hash, so the DB can look it up."""
    return hashlib.sha256(raw.encode()).hexdigest()
