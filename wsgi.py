"""
Production WSGI entry point for Smart Library Management System (SLMS).

Examples:
  Linux (Gunicorn):
    gunicorn --workers 4 --bind 0.0.0.0:8000 wsgi:application
  Windows (Waitress):
    waitress-serve --host=0.0.0.0 --port=8000 wsgi:application
"""

import os

from app import create_app

config_name = (os.environ.get("FLASK_CONFIG") or os.environ.get("FLASK_ENV") or "production").strip().lower()
if config_name not in ("development", "testing", "production"):
    config_name = "production"

application = create_app(config_name)
app = application
