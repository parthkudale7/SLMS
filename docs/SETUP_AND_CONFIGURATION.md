# Installation, Environment & Database Setup Guide

This guide covers setting up SLMS locally or on a fresh server using either **SQLite** (instant setup) or **MySQL** (recommended for multi-user deployments).

---

## 1. Installation Guide

### Prerequisites
- **Python 3.10+** (Python 3.12 verified)
- **pip** and `venv`
- **MySQL 8.0+ / MariaDB** (optional for local development; recommended for production)

### Step-by-Step Installation
1. **Navigate to the project directory**:
   ```bash
   cd SLMS
   ```
2. **Create and activate a virtual environment**:
   - **Windows**:
     ```powershell
     python -m venv venv
     .\venv\Scripts\Activate.ps1
     ```
   - **Linux / macOS**:
     ```bash
     python3 -m venv venv
     source venv/bin/activate
     ```
3. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```
4. **Verify Flask CLI recognizes the app**:
   ```bash
   flask --help
   ```
   You should see SLMS commands including `create-admin`, `create-librarian`, and `run-scheduled-backup`.

---

## 2. Environment Configuration Guide

Copy `.env.example` to `.env` in the project root:

```bash
copy .env.example .env      # Windows
# cp .env.example .env      # Linux / macOS
```

### Reference Table of Environment Variables

| Variable | Default / Example | Description |
|----------|-------------------|-------------|
| `FLASK_APP` | `app.py` | Entry module used by `flask` CLI commands |
| `FLASK_ENV` | `development` / `production` | Fallback environment selector |
| `FLASK_CONFIG` | `development` / `production` | Explicit config profile (`development`, `testing`, `production`) |
| `FLASK_DEBUG` | `1` (dev) / `0` (prod) | Controls Werkzeug reloader & debugger in `run.py` |
| `SECRET_KEY` | Strong 32+ char hex key | Cryptographic signing key for Flask sessions & CSRF tokens (**must be changed in production**) |
| `DB_TYPE` | `mysql` | Database dialect (`mysql` triggers MySQL URI when `DB_PASSWORD` is non-empty) |
| `DB_HOST` | `localhost` | Database server hostname |
| `DB_PORT` | `3306` | MySQL TCP port |
| `DB_NAME` | `slms_db` | Target MySQL database schema |
| `DB_USER` | `root` | MySQL username |
| `DB_PASSWORD` | *(empty in dev)* | MySQL password. When empty and `DATABASE_URL` is unset, SLMS uses SQLite (`instance/slms_dev.db`) |
| `DATABASE_URL` | Optional URI | Full SQLAlchemy URI override (e.g., managed cloud MySQL) |
| `ENABLE_PROXY_FIX` | `0` or `1` | Set to `1` behind Nginx/Apache/load balancer so HTTPS scheme and client IP headers are honored |
| `SESSION_COOKIE_SECURE` | `true` (production) | Forces cookies over HTTPS in `ProductionConfig` (`false` only for temporary local HTTP testing) |
| `LOG_LEVEL` | `INFO` | Logging verbosity (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |
| `LOG_DIR` | `logs` | Directory for rotating `slms.log` files |
| `APP_NAME` | `Smart Library Management System` | Display title shown in page headers |
| `APP_PORT` | `5000` | HTTP port used by `run.py` |
| `AI_ASSISTANT_API_KEY` | *(optional)* | Optional external OpenAI-compatible key for prose synthesis in the Student AI Assistant; SLMS runs fully with DB-grounded deterministic answers when unset |
| `AI_ASSISTANT_API_URL` | `https://api.openai.com/v1/chat/completions` | Optional LLM endpoint URL |
| `AI_ASSISTANT_MODEL` | `gpt-4o-mini` | Optional model identifier |

> **Never commit `.env` to Git.** It is excluded automatically in `.gitignore`.

---

## 3. Database Setup Guide

### Option A: Quick Local SQLite Setup
Leave `DB_PASSWORD` and `DATABASE_URL` empty in `.env`, then run:

```bash
flask db upgrade
```
SQLite creates `instance/slms_dev.db` automatically with all tables and indexes.

### Option B: MySQL Setup (Recommended for Production)
1. Create the MySQL database and dedicated user:
   ```sql
   CREATE DATABASE slms_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   CREATE USER 'slms_user'@'localhost' IDENTIFIED BY 'STRONG_PASSWORD';
   GRANT ALL PRIVILEGES ON slms_db.* TO 'slms_user'@'localhost';
   FLUSH PRIVILEGES;
   ```
2. Set `DB_TYPE=mysql`, `DB_NAME=slms_db`, `DB_USER=slms_user`, `DB_PASSWORD=STRONG_PASSWORD` (or `DATABASE_URL`) in `.env`.
3. Run all Alembic migrations cleanly:
   ```bash
   flask db upgrade
   ```
4. Verify current migration head:
   ```bash
   flask db current
   ```

### Provision Initial Staff Accounts
Admin and Librarian roles cannot self-register from `/auth/register`. Provision them safely via CLI:

```bash
flask create-admin
flask create-librarian
```
Or non-interactively via `manage_users.py`:
```bash
python manage_users.py create-admin --name "System Admin" --email admin@library.edu --password "StrongPassword123!"
python manage_users.py create-librarian --name "Head Librarian" --email librarian@library.edu --password "StaffPassword123!"
```
