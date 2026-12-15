import base64
import hashlib
import os
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings

_password_hasher = PasswordHasher(
    time_cost=2,
    memory_cost=65536,
    parallelism=1,
)


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def hash_token(raw_token: str) -> str:
    """Compute SHA-256 hex digest for opaque refresh tokens."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_refresh_token() -> tuple[str, str]:
    """Generate an opaque refresh token and its SHA-256 hash."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_token(raw)


def create_access_token(
    *,
    user_id: uuid.UUID,
    email: str,
    expires_delta: timedelta | None = None,
    is_demo: bool = False,
) -> tuple[str, str, int]:
    """Create signed JWT access token. Returns (token, jti, expires_in_seconds)."""
    settings = get_settings()
    now = datetime.now(UTC)
    ttl = expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    exp = now + ttl
    jti = str(uuid.uuid4())
    payload = {
        "sub": str(user_id),
        "email": email,
        "jti": jti,
        "type": "access",
        "is_demo": is_demo,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, jti, int(ttl.total_seconds())


def decode_access_token(token: str) -> dict:
    """Decode and validate a JWT access token."""
    settings = get_settings()
    payload = jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
        options={"require": ["sub", "jti", "exp", "type"]},
    )
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("Invalid token type")
    return payload


def _get_master_kek() -> bytes:
    settings = get_settings()
    raw = base64.b64decode(settings.master_kek_b64.encode("ascii"))
    if len(raw) != 32:
        raise ValueError("MASTER_KEK_B64 must decode to exactly 32 bytes (256-bit AES key)")
    return raw


def encrypt_credentials_envelope(
    plaintext_json: str,
    *,
    organization_id: uuid.UUID,
    connection_id: uuid.UUID,
) -> tuple[bytes, bytes]:
    """Encrypt connector credentials with per-connection DEK wrapped by master KEK (AES-256-GCM).

    Returns (encrypted_credentials_blob, encrypted_dek_blob), each storing nonce || ciphertext.
    AAD binds ciphertext to (organization_id, connection_id) to block cross-tenant transplant.
    """
    aad = f"{organization_id}:{connection_id}".encode()
    dek = os.urandom(32)
    data_nonce = os.urandom(12)
    data_cipher = AESGCM(dek).encrypt(data_nonce, plaintext_json.encode("utf-8"), aad)

    kek = _get_master_kek()
    kek_nonce = os.urandom(12)
    wrapped_dek = AESGCM(kek).encrypt(kek_nonce, dek, aad)
    return data_nonce + data_cipher, kek_nonce + wrapped_dek


def decrypt_credentials_envelope(
    encrypted_credentials: bytes,
    encrypted_dek: bytes,
    *,
    organization_id: uuid.UUID,
    connection_id: uuid.UUID,
) -> str:
    """Decrypt connector credentials after unwrapping DEK with AAD tenant verification."""
    aad = f"{organization_id}:{connection_id}".encode()
    kek = _get_master_kek()
    kek_nonce, wrapped_dek = encrypted_dek[:12], encrypted_dek[12:]
    dek = AESGCM(kek).decrypt(kek_nonce, wrapped_dek, aad)

    data_nonce, data_cipher = encrypted_credentials[:12], encrypted_credentials[12:]
    plaintext = AESGCM(dek).decrypt(data_nonce, data_cipher, aad)
    return plaintext.decode("utf-8")
