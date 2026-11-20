"""Password hashing (bcrypt) and CSRF protection for server-rendered forms."""
import hmac
import secrets

from flask import abort, request, session
from werkzeug.security import check_password_hash, generate_password_hash

try:  # bcrypt is a required dependency; fall back to scrypt if unavailable
    import bcrypt

    BCRYPT_AVAILABLE = True
except ImportError:  # pragma: no cover - environment dependent
    bcrypt = None
    BCRYPT_AVAILABLE = False

BCRYPT_PREFIX = "bcrypt$"
BCRYPT_ROUNDS = 12

CSRF_SESSION_KEY = "_csrf_token"
CSRF_FORM_FIELD = "csrf_token"
CSRF_HEADER = "X-CSRFToken"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}


def hash_password(password):
    """Hash a password with bcrypt (cost 12), or scrypt when bcrypt is unavailable."""
    value = (password or "").encode("utf-8")[:72]  # bcrypt truncates beyond 72 bytes
    if BCRYPT_AVAILABLE:
        digest = bcrypt.hashpw(value, bcrypt.gensalt(rounds=BCRYPT_ROUNDS)).decode("ascii")
        return BCRYPT_PREFIX + digest
    return generate_password_hash(password, method="scrypt")


def verify_password(stored_hash, password):
    """Verify bcrypt hashes as well as legacy Werkzeug-format hashes."""
    if not stored_hash:
        return False
    if stored_hash.startswith(BCRYPT_PREFIX):
        if not BCRYPT_AVAILABLE:
            return False
        try:
            return bcrypt.checkpw(
                (password or "").encode("utf-8")[:72],
                stored_hash[len(BCRYPT_PREFIX):].encode("ascii"),
            )
        except (ValueError, TypeError):
            return False
    try:
        return check_password_hash(stored_hash, password or "")
    except (ValueError, TypeError):
        return False


def generate_csrf_token():
    token = session.get(CSRF_SESSION_KEY)
    if not token:
        token = secrets.token_urlsafe(32)
        session[CSRF_SESSION_KEY] = token
    return token


def validate_csrf():
    if request.method in SAFE_METHODS:
        return None
    expected = session.get(CSRF_SESSION_KEY)
    supplied = request.form.get(CSRF_FORM_FIELD) or request.headers.get(CSRF_HEADER)
    if not expected or not supplied or not hmac.compare_digest(str(expected), str(supplied)):
        abort(400, description="Your session token expired. Please reload the page and retry.")
    return None
