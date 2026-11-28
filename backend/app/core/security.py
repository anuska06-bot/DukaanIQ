import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone


def utcnow() -> datetime:
    """Return timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def generate_token(nbytes: int = 32) -> str:
    """Generate a cryptographically random URL-safe bearer token."""
    return secrets.token_urlsafe(nbytes)


def hash_value(raw: str) -> str:
    """SHA-256 hex digest for OTP codes and session tokens."""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def verify_hash(raw: str, expected_hash: str) -> bool:
    """Constant-time hash comparison."""
    computed = hash_value(raw)
    return hmac.compare_digest(computed, expected_hash)


def expiry_after(seconds: int) -> datetime:
    """Return UTC timestamp `seconds` in the future."""
    return utcnow() + timedelta(seconds=seconds)


def expiry_days(days: int) -> datetime:
    """Return UTC timestamp `days` in the future."""
    return utcnow() + timedelta(days=days)
