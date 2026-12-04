"""
Flask development entry point for Smart Library Management System (SLMS).
For production deployments, serve `wsgi:application` with Gunicorn or Waitress.
"""

import os

from app import create_app

app = create_app()
application = app  # Standard WSGI alias

if __name__ == "__main__":
    port = int(os.environ.get("APP_PORT", "5000") or "5000")
    debug_flag = os.environ.get("FLASK_DEBUG", "1").strip().lower() in ("1", "true", "yes")
    if app.config.get("DEBUG") is False and "FLASK_DEBUG" not in os.environ:
        debug_flag = False
    app.run(
        host="0.0.0.0",
        port=port,
        debug=debug_flag,
    )
