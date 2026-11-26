"""
Entry point for the Smart Library Management System.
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
