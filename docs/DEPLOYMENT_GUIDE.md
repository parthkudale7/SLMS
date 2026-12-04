# Production Deployment Guide

This guide prepares SLMS for production without making assumptions about a specific hosting vendor. Review all items before going live.

---

## 1. Pre-Deployment Checklist

- Set `FLASK_CONFIG=production` and `FLASK_DEBUG=0` in your server `.env` (or OS environment).
- Generate a strong random `SECRET_KEY` (32+ bytes, e.g., `python -c "import secrets; print(secrets.token_hex(32))"`). SLMS explicitly **refuses to boot in `production` mode** if `SECRET_KEY` is missing, weak (`< 16` chars), or left at the development placeholder.
- Configure a production database (MySQL 8+ recommended) via `DATABASE_URL` or `DB_*` variables.
- Run database migrations before starting app workers:
  ```bash
  flask db upgrade
  ```
- Create the initial Administrator via SSH/console:
  ```bash
  flask create-admin
  ```

---

## 2. Running the WSGI Application (`wsgi.py`)

Never run Flask's built-in `app.run(debug=True)` server in production. Use [wsgi.py](../wsgi.py) with a production WSGI server:

### Linux / Docker / Cloud VM (`gunicorn`)
```bash
pip install gunicorn
gunicorn --workers 4 --threads 2 --bind 0.0.0.0:8000 --timeout 60 wsgi:application
```

### Windows Server (`waitress`)
```powershell
pip install waitress
waitress-serve --host=0.0.0.0 --port=8000 --threads=8 wsgi:application
```

---

## 3. Reverse Proxy, HTTPS & Static Files (Nginx Example)

Terminate TLS (HTTPS) at Nginx/Apache/load balancer and forward traffic to the WSGI port (`127.0.0.1:8000`).

1. Set `ENABLE_PROXY_FIX=1` and `SESSION_COOKIE_SECURE=true` in `.env` when serving behind HTTPS.
2. Serve `/static` directly from Nginx for fast image/CSS/JS delivery while keeping uploads under `app/static/uploads/books/`:

```nginx
server {
    listen 443 ssl http2;
    server_name library.example.edu;

    client_max_body_size 16M;

    location /static/ {
        alias /path/to/SLMS/app/static/;
        expires 7d;
        add_header Cache-Control "public, immutable";
    }

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

---

## 4. Logging & Health Monitoring

- **Application Logs**: In non-testing modes, SLMS configures a `RotatingFileHandler` writing to `${LOG_DIR:-logs}/slms.log` (5 MB max per file, 5 rotated backups) at `${LOG_LEVEL:-INFO}`.
- **Liveness Probe**: Configure uptime/container health monitors against `GET /health`. It returns HTTP `200` `{"status": "ok", "database": "connected"}` when healthy and HTTP `503` if the database check fails.
- **Permissions**: Ensure the application service user has read/write access to `logs/`, `app/static/uploads/books/`, `backups/` (or configured backup folder), and `instance/` (if using SQLite).
