import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY") or ("development-only-change-before-deployment" if os.getenv("FLASK_ENV", "development") != "production" else None)
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", "sqlite:///epah_scholarship.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MAX_CONTENT_LENGTH = int(os.getenv("UPLOAD_MAX_MB", "8")) * 1024 * 1024
    UPLOAD_ROOT = BASE_DIR / "uploads"
    PUBLIC_UPLOAD = UPLOAD_ROOT / "public"
    PRIVATE_UPLOAD = UPLOAD_ROOT / "private"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SECURE = os.getenv("COOKIE_SECURE", "true" if os.getenv("FLASK_ENV") == "production" else "false").lower() == "true"
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE
    SESSION_COOKIE_NAME = "__Host-epah_session" if SESSION_COOKIE_SECURE else "epah_session"
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 12

    MAIL_SERVER = os.getenv("MAIL_SERVER")
    MAIL_PORT = int(os.getenv("MAIL_PORT", "587"))
    MAIL_USE_TLS = os.getenv("MAIL_USE_TLS", "true").lower() == "true"
    MAIL_USE_SSL = os.getenv("MAIL_USE_SSL", "false").lower() == "true"
    MAIL_USERNAME = os.getenv("MAIL_USERNAME")
    MAIL_PASSWORD = os.getenv("MAIL_PASSWORD")
    MAIL_DEFAULT_SENDER = os.getenv("MAIL_DEFAULT_SENDER")
    MAIL_TIMEOUT = int(os.getenv("MAIL_TIMEOUT", "15"))
