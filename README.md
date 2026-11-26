# 📚 Smart Library Management System (SLMS)

A modern, professional web-based library management system built for educational institutions. SLMS combines clean architecture, premium UI design, role-based security, and intelligent features to streamline library operations.

---

## 🚀 Technology Stack

| Layer | Technologies |
|-------|-------------|
| **Frontend** | HTML5, CSS3, JavaScript, Bootstrap 5.3, Lucide Icons |
| **Backend** | Python 3.12+, Flask 3.1 |
| **Authentication & Security** | Flask-Login 0.6, Flask-WTF 1.2 (CSRF Protection), Werkzeug Password Hashing |
| **Database & ORM** | MySQL, PyMySQL, Flask-SQLAlchemy 3.1, Flask-Migrate 4.0 (Alembic) |
| **Future AI/ML** | Pandas, Scikit-learn |

---

## 📁 Project Structure

```
SLMS/
├── app/
│   ├── __init__.py              # Application factory (create_app, extensions, CLI)
│   ├── forms/
│   │   ├── __init__.py
│   │   └── auth.py              # Flask-WTF forms (LoginForm, StudentRegisterForm)
│   ├── models/
│   │   ├── __init__.py          # Model exports
│   │   ├── user.py              # User model (ADMIN, LIBRARIAN, STUDENT)
│   │   └── student.py           # Student profile model (1:1 with User)
│   ├── routes/
│   │   ├── __init__.py
│   │   ├── public.py            # Public landing page & redirect routes
│   │   ├── auth.py              # Authentication routes (/auth/login, /register, /logout)
│   │   ├── admin.py             # Admin dashboard routes (/admin/dashboard)
│   │   ├── librarian.py         # Librarian dashboard routes (/librarian/dashboard)
│   │   └── student.py           # Student dashboard routes (/student/dashboard)
│   ├── utils/
│   │   ├── __init__.py
│   │   └── decorators.py        # Role-based access control (@admin_required, etc.)
│   ├── static/
│   │   ├── css/
│   │   │   ├── style.css        # Design tokens & global layout styles
│   │   │   ├── components.css   # Reusable UI component styles
│   │   │   └── auth.css         # Auth forms & dashboard shell styles
│   │   └── js/
│   │       └── main.js          # Client-side interactions & icon initialization
│   └── templates/
│       ├── base.html            # Master layout with navbar, alerts, footer
│       ├── components/
│       │   ├── navbar.html      # Responsive navbar with dynamic auth controls
│       │   ├── footer.html      # Professional footer
│       │   └── alerts.html      # Flash message alert container
│       ├── public/
│       │   └── index.html       # Public landing page
│       ├── auth/
│       │   ├── login.html       # Secure sign-in form with password toggle
│       │   └── register.html    # Student registration form
│       ├── admin/
│       │   └── dashboard.html   # Admin dashboard shell & feature placeholders
│       ├── librarian/
│       │   └── dashboard.html   # Librarian dashboard shell & feature placeholders
│       ├── student/
│       │   └── dashboard.html   # Student dashboard shell & feature placeholders
│       └── errors/
│           ├── 403.html         # 403 Forbidden access denied template
│           ├── 404.html         # 404 Page not found template
│           └── 500.html         # 500 Internal server error template
├── migrations/                  # Alembic database migration scripts
├── tests/
│   └── test_phase2_auth.py      # Automated 15-point verification test suite
├── manage_users.py              # Secure CLI provisioning script (admin & librarian)
├── app.py                       # Flask application entry point
├── config.py                    # Environment-aware configuration (Dev, Test, Prod)
├── requirements.txt             # Python dependencies
├── .env.example                 # Environment configuration template
└── README.md                    # Project documentation
```

---

## 🔐 Authentication & Role-Based Access Control

The application implements a 3-tier role hierarchy:

| Role | Access Privileges | Post-Login Redirect | Provisioning Method |
|------|-------------------|---------------------|---------------------|
| **ADMIN** | Full administrative oversight, staff accounts, system settings | `/admin/dashboard` | Protected server-side CLI only |
| **LIBRARIAN** | Circulation, cataloging, issue/return terminal, fines | `/librarian/dashboard` | Admin provisioned / server-side CLI |
| **STUDENT** | Book discovery, reservation, personal loan history | `/student/dashboard` | Self-registration (`/auth/register`) |

### Security Measures:
- **Server-Side Authorization**: Every protected route enforces `@login_required` and `@role_required(...)`. Access attempts by unauthorized roles receive `403 Forbidden`.
- **Password Protection**: Passwords are never stored in plain text. Hashed using Werkzeug's secure hashing (`scrypt`).
- **CSRF Defense**: All forms utilize Flask-WTF CSRF tokens with automatic validation.
- **Account Enumeration Defense**: Login errors present generic messages (`"Invalid email address or password."`) regardless of whether the email exists.
- **Session Security**: Session cookies utilize `HttpOnly`, `SameSite=Lax`, and configurable `Secure` flags.

---

## 🛠️ Installation & Setup

### 1. Prerequisites
- Python 3.10+ (Python 3.12 recommended)
- MySQL Server 8.0+ or MariaDB (or SQLite for development fallback)

### 2. Environment Setup
```bash
# Clone and enter directory
cd SLMS

# Create virtual environment
python -m venv venv
venv\Scripts\activate      # Windows
# source venv/bin/activate # macOS / Linux

# Install dependencies
pip install -r requirements.txt
```

### 3. Database Configuration
Copy `.env.example` to `.env`:
```bash
copy .env.example .env    # Windows
# cp .env.example .env    # macOS / Linux
```

Update your `.env` file with your MySQL credentials:
```ini
DB_TYPE=mysql
DB_HOST=localhost
DB_PORT=3306
DB_NAME=slms_db
DB_USER=root
DB_PASSWORD=your_actual_mysql_password
```
*(Note: If MySQL credentials are not provided, the application will automatically fall back to SQLite `sqlite:///slms_dev.db` for instant local development without extra setup.)*

### 4. Database Migrations
Apply database migrations using Flask-Migrate:
```bash
flask db upgrade
```

### 5. Provision the First Administrator Account
Administrator and Librarian accounts cannot be created through public registration. Use either the Flask CLI or the standalone CLI script:

#### A. Interactive Provisioning (Recommended)
Both commands prompt for Full Name, Email, and hidden Password with confirmation:

```bash
# Provision Initial Administrator Account (Interactive):
flask create-admin
# Or:
python manage_users.py create-admin

# Provision Librarian Account (Interactive):
flask create-librarian
# Or:
python manage_users.py create-librarian
```

#### B. Direct Command-Line Arguments (Optional)
```bash
# Provision Administrator directly:
python manage_users.py create-admin --name "System Administrator" --email admin@institution.edu --password "YourSecurePassword123!"

# Provision Librarian directly:
python manage_users.py create-librarian --name "Head Librarian" --email librarian@institution.edu --password "LibrarianPass123!"
```

### 6. Run the Application
```bash
python app.py
```
Open **http://localhost:5000** in your browser.

---

## 🧪 Testing & Verification

A comprehensive automated test suite verifying all 15 Phase 2 requirements is included:

```bash
python -m unittest tests/test_phase2_auth.py -v
```

### Verified Test Cases:
1. Student registration creates user and student profile records.
2. Duplicate student registration is rejected (duplicate email and roll number).
3. Login works with valid credentials.
4. Invalid credentials show generic error without email exposure.
5. Passwords are confirmed to be stored as cryptographic hashes.
6. Admin authentication works and redirects to `/admin/dashboard`.
7. Librarian authentication works and redirects to `/librarian/dashboard`.
8. Role-based routing directs each user role to their dedicated dashboard.
9. Student cannot access `/admin/dashboard` (returns 403 Forbidden).
10. Student cannot access `/librarian/dashboard` (returns 403 Forbidden).
11. Librarian cannot access `/admin/dashboard` (returns 403 Forbidden).
12. Logout invalidates session and prevents protected page access.
13. Protected routes redirect unauthenticated users to `/auth/login`.
14. Database persistence verified across re-queries.
15. Phase 1 landing page and navigation remain fully intact and functional.

---

## 📋 Development Roadmap

| Phase | Description | Status |
|-------|-------------|--------|
| **Phase 1** | Project foundation, design tokens, responsive landing page | ✅ Complete |
| **Phase 2** | Secure authentication, role management & database models | ✅ Complete |
| **Phase 3** | Book inventory & catalog management | 🔲 Next |
| **Phase 4** | Book issue, return & automatic fine calculation | 🔲 Planned |
| **Phase 5** | Student management & notification system | 🔲 Planned |
| **Phase 6** | AI-powered book recommendations & smart search | 🔲 Planned |
| **Phase 7** | Analytics, reports & system administration polish | 🔲 Planned |
