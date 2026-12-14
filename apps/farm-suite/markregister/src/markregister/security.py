"""Password hashing, TOTP, encryption at rest, recovery codes and tokens.

No home-made crypto: argon2id (argon2-cffi), TOTP (pyotp), Fernet (cryptography) and the
standard library's `secrets`, `hmac` and `hashlib`.
"""

import hashlib
import hmac
import secrets
import time
from functools import lru_cache
from importlib import resources

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.fernet import Fernet

from markregister.config import get_settings

MIN_PASSWORD_LENGTH = 12
RECOVERY_CODE_COUNT = 10
ISSUER = "Markregister"

_hasher = PasswordHasher()  # argon2id with the library's current recommended parameters
# Verified against when the user does not exist, so unknown and known users take the same time.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


class SecurityConfigError(RuntimeError):
    pass


# --- passwords ---


@lru_cache
def _common_passwords() -> frozenset[str]:
    text = (
        resources.files("markregister.data")
        .joinpath("almindelige_kodeord.txt")
        .read_text(encoding="utf-8")
    )
    return frozenset(
        line.strip().lower() for line in text.splitlines() if line.strip() and line[0] != "#"
    )


def password_problem(password: str) -> str | None:
    """Return why a password is not allowed, or None if it is fine."""
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Kodeordet skal være mindst {MIN_PASSWORD_LENGTH} tegn."
    if password.lower() in _common_passwords():
        return "Kodeordet er for almindeligt. Vælg et andet."
    if len(set(password)) < 4:
        return "Kodeordet har for få forskellige tegn."
    return None


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    """Constant-work check: also hashes when the user is unknown (password_hash None)."""
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, InvalidHashError):
        return False


# --- encryption at rest (TOTP secrets) ---


def _fernet() -> Fernet:
    key = get_settings().secret_key
    if not key:
        raise SecurityConfigError(
            "MARKREGISTER_SECRET_KEY is not set. Generate one with: uv run markregister ny-noegle"
        )
    return Fernet(key.encode())


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return _fernet().decrypt(value.encode()).decode()


def new_secret_key() -> str:
    return Fernet.generate_key().decode()


# --- TOTP ---


def new_totp_secret() -> str:
    return pyotp.random_base32()


def provisioning_uri(secret: str, email: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=ISSUER)


def verify_totp(secret: str, code: str, last_step: int, now: float | None = None) -> int | None:
    """Check a 6-digit code, allowing one step of clock drift.

    Returns the time step the code belongs to, or None. A code from a step at or before
    `last_step` is refused, so each code works only once (replay protection).
    """
    code = code.strip().replace(" ", "")
    if not (len(code) == 6 and code.isdigit()):
        return None
    totp = pyotp.TOTP(secret)
    t = time.time() if now is None else now
    current = int(t // totp.interval)
    for step in (current - 1, current, current + 1):
        if step <= last_step:
            continue
        if hmac.compare_digest(totp.at(step * totp.interval), code):
            return step
    return None


# --- recovery codes ---


def new_recovery_codes() -> list[str]:
    """Ten codes like `k3m9-x2pq-7hfa` (about 60 bits each)."""
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    codes = []
    for _ in range(RECOVERY_CODE_COUNT):
        raw = "".join(secrets.choice(alphabet) for _ in range(12))
        codes.append(f"{raw[:4]}-{raw[4:8]}-{raw[8:]}")
    return codes


def recovery_code_hmac(code: str) -> str:
    """Keyed hash: fast to check, useless to an attacker without the server's secret key."""
    normalised = code.strip().lower().replace(" ", "").replace("-", "")
    key = (get_settings().secret_key or "").encode()
    if not key:
        raise SecurityConfigError("MARKREGISTER_SECRET_KEY is not set.")
    return hmac.new(key, normalised.encode(), hashlib.sha256).hexdigest()


def looks_like_recovery_code(code: str) -> bool:
    return len(code.strip().replace("-", "").replace(" ", "")) == 12


# --- tokens ---


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
