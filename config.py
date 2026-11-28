"""Application configuration for ElderMed."""
import os
from datetime import timedelta

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "eldermed-dev-secret-change-in-production")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", "sqlite:///" + os.path.join(BASE_DIR, "instance", "eldermed.db")
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"future": True}
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_DURATION = timedelta(days=3)
    JSON_SORT_KEYS = False

    # Prescription documents are stored outside static/ and served only through
    # authorised routes. Uploads are capped and validated by content signature.
    PRESCRIPTION_UPLOAD_FOLDER = os.environ.get(
        "PRESCRIPTION_UPLOAD_FOLDER", os.path.join(BASE_DIR, "instance", "prescription_uploads")
    )
    PRESCRIPTION_MAX_BYTES = 10 * 1024 * 1024
    MAX_CONTENT_LENGTH = 12 * 1024 * 1024

    # Acknowledgement documents for government scheme applications (optional
    # uploads). Stored outside static/ and served only through an authorised route.
    SCHEME_UPLOAD_FOLDER = os.environ.get(
        "SCHEME_UPLOAD_FOLDER", os.path.join(BASE_DIR, "instance", "scheme_uploads")
    )
    SCHEME_MAX_BYTES = 5 * 1024 * 1024

    # Emergency safety defaults (overridable from Admin > Settings).
    EMERGENCY_ESCALATION_MINUTES = int(os.environ.get("EMERGENCY_ESCALATION_MINUTES", "3"))
    EMERGENCY_DUPLICATE_WINDOW_SECONDS = int(os.environ.get("EMERGENCY_DUPLICATE_WINDOW_SECONDS", "120"))
