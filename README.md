# Smart Library Management System (SLMS)

A full-stack, role-based web application for educational and institutional libraries built with Flask, SQLAlchemy, Bootstrap 5, and Chart.js. SLMS integrates daily library circulation operations, role-isolated portals, AI-assisted discovery, analytics, automated backups, and security hardening.

---

## Core Architecture & Features

| Domain | Capabilities |
|--------|--------------|
| **Public Website** | Responsive landing page (`/`), navigation, quick redirects (`/login`, `/register`, `/logout`), and health probe (`/health`) |
| **Authentication & RBAC** | Dedicated logins for Admin/Staff (`/auth/login`), Librarians (`/librarian/login`), and Students (`/student/login`), student self-registration (`/auth/register`), Werkzeug `scrypt` password hashing, CSRF protection, HttpOnly session cookies, and instant revocation for deactivated accounts |
| **Admin Dashboard & Intelligence** | System KPIs, interactive Chart.js trends, date-range analytics presets, actionable overdue/inventory alerts, customizable widget layout, and real-time system health telemetry |
| **Librarian Portal** | Dedicated operational dashboard (8 live metrics), read-only Student Directory & profile inspection, personal activity logs, announcements, catalog & circulation workflows |
| **Student Portal** | Personalized dashboard, AI-recommended books, Reading Insights & Monthly Reading Goal tracker, AI Library Assistant chatbot (`/student/assistant`), Borrowing History, My Fines, Smart Notification Center, and profile/password management |
| **Book & Category Management** | Full CRUD for books & categories, ISBN uniqueness validation, cover image magic-byte & 2 MB size validation, real-time copy inventory enforcement |
| **Issue, Return & Fine Management** | Atomic transaction checkout/return (`BOOK_ISSUED`, `BOOK_RETURNED`, `OVERDUE`), configurable borrowing limits & fine rate (`/admin/settings`), verified fine payment receipts |
| **Reports & Exports** | Live circulation, overdue, fine, student, and inventory reports with Chart.js visualizations and server-generated **PDF** (`reportlab`) & **Excel** (`openpyxl`) exports |
| **AI Intelligence Layer** | Hybrid content + collaborative filtering Book Recommendations, natural-language Smart Book Search (synonyms, stemming, spelling tolerance), Personalized Reading Insights, and DB-grounded AI Library Assistant (with optional external LLM synthesis and deterministic fallback) |
| **Role-Aware Global Search** | Unified search bars across Admin (`/admin/search`), Librarian (`/librarian/search`), and Student (`/student/search`) enforcing strict backend role boundaries, plus multi-filter + asc/desc sort + configurable pagination across all tables |
| **Backup, Recovery & Audit Logs** | Manual & scheduled ZIP+SHA-256 backups (`/admin/backups`), CSV data exports, atomic restore confirmation, immutable security audit trail (`/admin/logs`) |

---

## Technology Stack

- **Backend**: Python 3.12+, Flask 3.1, Flask-SQLAlchemy 3.1, Flask-Migrate 4.0 (Alembic), Flask-Login 0.6, Flask-WTF 1.2
- **Database**: MySQL 8+ (via `PyMySQL` + `cryptography`) or SQLite (`instance/slms_dev.db` fallback)
- **Exports & Validation**: `reportlab`, `openpyxl`, `email-validator`, `python-dotenv`
- **Frontend**: Jinja2, HTML5, CSS3, Bootstrap 5.3, Lucide Icons, Chart.js
- **Production Entry**: `wsgi.py` (`Waitress` on Windows / `Gunicorn` on Linux)

---

## Quick Start (Local Development)

```bash
# 1. Create and activate virtual environment
python -m venv venv
venv\Scripts\activate          # Windows PowerShell/CMD
# source venv/bin/activate     # macOS / Linux

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment
copy .env.example .env         # Windows
# cp .env.example .env         # macOS / Linux

# 4. Initialize / upgrade database schema
flask db upgrade

# 5. Provision initial administrator and librarian accounts
flask create-admin
flask create-librarian

# 6. Start development server
python run.py
```

Open `http://localhost:5000` in your browser. Verify server health anytime at `GET /health`.

---

## Documentation Index

Detailed, beginner-friendly documentation is organized inside `docs/`:

- **Installation, Environment & Database Setup**: [docs/SETUP_AND_CONFIGURATION.md](docs/SETUP_AND_CONFIGURATION.md)
- **User Guides (Admin, Librarian & Student)**: [docs/USER_GUIDES.md](docs/USER_GUIDES.md)
- **Production Deployment Guide**: [docs/DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md)
- **Backup, Recovery & Data Export Guide**: [docs/BACKUP_AND_RECOVERY.md](docs/BACKUP_AND_RECOVERY.md)

---

## Automated Testing

Run the full regression and end-to-end integration test suite (`tests/`):

```bash
python -m unittest discover tests -v
```

Run the Phase 14 final integration test suite specifically:

```bash
python -m unittest tests.test_phase14_final_integration -v
```
