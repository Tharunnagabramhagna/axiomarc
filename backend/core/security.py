"""Cryptographic password hashing and session token helpers."""

import base64
import hashlib
import hmac
import os
import secrets

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_DKLEN = 32

OAUTH_ONLY_PASSWORD_SENTINEL = "!oauth-only"
_FALLBACK_CHALLENGE_SECRET = secrets.token_urlsafe(32)


def has_local_password(stored_hash: str | None) -> bool:
    """Return whether an account has an interactive scrypt password set."""
    return bool(stored_hash and stored_hash.startswith("scrypt$"))


def hash_password(password: str) -> str:
    """Hash a plaintext password using scrypt with a per-password random salt."""
    salt = os.urandom(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_DKLEN,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored scrypt hash in constant time."""
    try:
        scheme, n_str, r_str, p_str, salt_hex, hash_hex = stored_hash.split("$")
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
        computed = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_str),
            r=int(r_str),
            p=int(p_str),
            dklen=len(expected),
        )
        return hmac.compare_digest(computed, expected)
    except (ValueError, TypeError):
        return False


def generate_session_token() -> str:
    """Generate a high-entropy random session token."""
    return secrets.token_urlsafe(32)


def hash_session_token(token: str) -> str:
    """Hash a raw session token with SHA-256 before database storage or lookup."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def resolve_challenge_secret(configured_secret: str | None) -> str:
    """Return configured HMAC secret or per-process high-entropy fallback."""
    if configured_secret and configured_secret.strip():
        return configured_secret.strip()
    return _FALLBACK_CHALLENGE_SECRET


def generate_otp_code() -> str:
    """Generate a CSPRNG 6-digit numeric one-time code."""
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp_code(challenge_id: str, code: str, secret: str) -> str:
    """Compute a domain-separated HMAC-SHA256 digest for a 2FA code."""
    msg = f"otp:v1:{challenge_id}:{code.strip()}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def verify_otp_code(
    challenge_id: str, code: str, stored_hash: str, secret: str
) -> bool:
    """Verify a submitted 6-digit code against a stored HMAC digest in constant time."""
    if not code or not stored_hash:
        return False
    expected = hash_otp_code(challenge_id, code, secret)
    return hmac.compare_digest(expected, stored_hash)


def generate_pkce_verifier() -> str:
    """Generate a RFC 7636 PKCE code verifier."""
    return secrets.token_urlsafe(48)


def pkce_code_challenge(verifier: str) -> str:
    """Compute S256 PKCE code challenge."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def mask_email(email: str) -> str:
    """Return a privacy-preserving masked email address (e.g. a***b@domain.com)."""
    cleaned = email.strip()
    if "@" not in cleaned:
        return "***"
    local, domain = cleaned.split("@", 1)
    if len(local) <= 1:
        masked_local = "*"
    elif len(local) == 2:
        masked_local = f"{local[0]}*"
    else:
        masked_local = f"{local[0]}{'*' * min(len(local) - 2, 4)}{local[-1]}"
    return f"{masked_local}@{domain}"
