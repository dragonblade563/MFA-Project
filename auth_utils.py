"""
Low-level authentication helpers: password hashing and TOTP (RFC 6238)
one-time codes for step-up verification.
"""
import hashlib
import bcrypt
import pyotp


def hash_password(plain_password: str) -> str:
    """Hash a password with bcrypt (includes a random per-password salt)."""
    return bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def generate_totp_secret() -> str:
    return pyotp.random_base32()


def get_totp_uri(secret: str, username: str, issuer: str = "AdaptiveMFA-Demo") -> str:
    return pyotp.totp.TOTP(secret).provisioning_uri(name=username, issuer_name=issuer)


def verify_totp_code(secret: str, code: str) -> bool:
    totp = pyotp.TOTP(secret)
    # valid_window=1 allows the previous/next 30s window for clock drift
    return totp.verify(code, valid_window=1)


def device_fingerprint(user_agent: str, client_signals: str = "") -> str:
    """
    Device fingerprint = hash(User-Agent + client-side signals).

    The IP address is deliberately NOT part of the fingerprint (it was in the
    first prototype). IP is its own risk signal, so keeping them separate lets
    the engine distinguish "known laptop on a new network" (new IP only) from
    "unknown device" (new device).

    client_signals comes from static/fp.js (timezone, screen size, language,
    platform, CPU cores, canvas rendering hash). It is client-controlled, so it
    is a *recognition* aid, not an authentication factor.
    """
    raw = f"{user_agent}|{client_signals}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:32]


# A valid bcrypt hash of a random value. Verifying against this when the
# username does not exist makes unknown-user and wrong-password logins take
# about the same time, closing a timing side channel for account enumeration.
_DUMMY_HASH = bcrypt.hashpw(b"timing-equalizer", bcrypt.gensalt()).decode("utf-8")


def burn_dummy_verify(plain_password: str) -> None:
    verify_password(plain_password, _DUMMY_HASH)
