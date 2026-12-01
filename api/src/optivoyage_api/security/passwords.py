"""Versioned scrypt password hashing for local accounts."""

import hashlib
import hmac
from secrets import token_bytes
from threading import BoundedSemaphore

from optivoyage_api.errors import ProblemError

N, R, P = 2**15, 8, 1
SALT_BYTES = 16
MAX_PASSWORD_LENGTH = 1024
COMMON_PASSWORDS = frozenset(
    {
        "1234567890",
        "12345678901",
        "123456789012",
        "12345678910",
        "admin123456",
        "changeme123",
        "iloveyou123",
        "letmein123",
        "password123",
        "password1234",
        "password123!",
        "passwordpassword",
        "qwerty12345",
        "qwertyuiop",
        "welcome123",
    }
)
# Keep concurrent KDF allocations bounded on the free instance.
_kdf_slots = BoundedSemaphore(2)


def _derive(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    with _kdf_slots:
        return hashlib.scrypt(
            password.encode(), salt=salt, n=n, r=r, p=p, dklen=32, maxmem=128 * 1024**2
        )


def hash_password(password: str) -> str:
    """Enforce the password policy and encode the scrypt parameters, salt and digest."""
    if not 10 <= len(password) <= MAX_PASSWORD_LENGTH:
        raise ProblemError(422, "Invalid password", "Choose a password of 10 to 1024 characters.")
    if password.casefold().strip() in COMMON_PASSWORDS:
        raise ProblemError(422, "Invalid password", "Choose a less common password.")
    salt = token_bytes(SALT_BYTES)
    digest = _derive(password, salt, N, R, P)
    return f"scrypt${N}${R}${P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str | None) -> bool:
    """Compare digests in constant time and perform equivalent work for unknown accounts."""
    if encoded is None:
        hmac.compare_digest(_derive(password, bytes(SALT_BYTES), N, R, P), bytes(32))
        return False

    _, n, r, p, salt, digest = encoded.split("$")
    expected = bytes.fromhex(digest)
    actual = _derive(password, bytes.fromhex(salt), int(n), int(r), int(p))
    return hmac.compare_digest(actual, expected)
