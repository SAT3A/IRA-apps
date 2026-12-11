import secrets
import string

import bcrypt

_BCRYPT_MAX_BYTES = 72
_BCRYPT_ROUNDS = 12
_SAFE_SYMBOLS = "!@#$%&*_-"
_SYSTEM_RANDOM = secrets.SystemRandom()


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password with bcrypt (cost 12)."""
    password_bytes = plain_password.encode("utf-8")
    if len(password_bytes) > _BCRYPT_MAX_BYTES:
        raise ValueError("Password exceeds the 72-byte bcrypt limit")

    salt = bcrypt.gensalt(rounds=_BCRYPT_ROUNDS)
    return bcrypt.hashpw(password_bytes, salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    if not hashed_password:
        return False

    password_bytes = plain_password.encode("utf-8")
    if len(password_bytes) > _BCRYPT_MAX_BYTES:
        return False

    try:
        return bcrypt.checkpw(password_bytes, hashed_password.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def generate_password(length: int = 12) -> str:
    """Generate a cryptographically random password containing mixed character classes."""
    if length < 4:
        raise ValueError("Password length must be at least 4")

    required_chars = [
        secrets.choice(string.ascii_uppercase),
        secrets.choice(string.ascii_lowercase),
        secrets.choice(string.digits),
        secrets.choice(_SAFE_SYMBOLS),
    ]
    alphabet = string.ascii_uppercase + string.ascii_lowercase + string.digits + _SAFE_SYMBOLS
    remaining_chars = [secrets.choice(alphabet) for _ in range(length - len(required_chars))]

    chars = required_chars + remaining_chars
    _SYSTEM_RANDOM.shuffle(chars)
    return "".join(chars)
