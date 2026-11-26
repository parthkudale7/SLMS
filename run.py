"""
Flask application entry point for Smart Library Management System (SLMS).
"""

from app import create_app

app = create_app()
application = app  # Standard WSGI alias

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=5000,
        debug=True,
    )
