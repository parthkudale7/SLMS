"""
Application configuration for Smart Library Management System.
Supports development, testing and production environments with MySQL and SQLite.
"""

import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    """Base configuration."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-change-in-production")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    # Application & Operations metadata
    APP_NAME = os.environ.get("APP_NAME", "Smart Library Management System")
    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").upper()
    LOG_DIR = os.environ.get("LOG_DIR", "logs")
    ENABLE_PROXY_FIX = os.environ.get("ENABLE_PROXY_FIX", "0").strip().lower() in ("1", "true", "yes")

    # Session & Cookie security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_DURATION = 60 * 60 * 24 * 14  # 14 days
    WTF_CSRF_ENABLED = True

    # Upload settings (16 MB max HTTP request cap; 2 MB per cover image enforced separately)
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024
    MAX_BOOK_COVER_BYTES = 2 * 1024 * 1024
    ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}


def get_database_uri(env_name: str = "development") -> str:
    """
    Construct database URI dynamically.
    Prioritizes MySQL whenever configured; provides SQLite fallback for local development.
    """
    # 1. Direct explicit database URI override (e.g. cloud hosting)
    direct_uri = os.environ.get("DATABASE_URL")
    if direct_uri:
        return direct_uri

    # 2. MySQL environment configuration
    db_type = os.environ.get("DB_TYPE", "mysql").lower()
    db_user = os.environ.get("DB_USER", "root")
    db_pass = os.environ.get("DB_PASSWORD", "")
    db_host = os.environ.get("DB_HOST", "localhost")
    db_port = os.environ.get("DB_PORT", "3306")
    db_name = os.environ.get("DB_NAME", "slms_db")

    if db_type == "mysql" and db_pass:
        return f"mysql+pymysql://{db_user}:{db_pass}@{db_host}:{db_port}/{db_name}"

    # 3. Development / testing fallback
    if env_name == "testing":
        return "sqlite:///test.db"

    return "sqlite:///slms_dev.db"


class DevelopmentConfig(Config):
    """Development configuration."""

    DEBUG = True
    SQLALCHEMY_DATABASE_URI = get_database_uri("development")


class TestingConfig(Config):
    """Testing configuration."""

    TESTING = True
    WTF_CSRF_ENABLED = False  # Allows automated form testing
    SQLALCHEMY_DATABASE_URI = "sqlite:///test.db"


class ProductionConfig(Config):
    """Production configuration."""

    DEBUG = False
    SQLALCHEMY_DATABASE_URI = get_database_uri("production")
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "true").strip().lower() in ("1", "true", "yes")
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE


config = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
    "default": DevelopmentConfig,
}


def resolve_config_name(requested: str | None = None) -> str:
    """Resolve configuration profile from explicit argument or FLASK_CONFIG / FLASK_ENV."""
    if requested and requested != "default" and requested in config:
        return requested
    env_choice = (os.environ.get("FLASK_CONFIG") or os.environ.get("FLASK_ENV") or "").strip().lower()
    if env_choice in config and env_choice != "default":
        return env_choice
    return requested if (requested in config) else "default"
