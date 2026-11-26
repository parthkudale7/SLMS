"""
Verification script for Admin and Librarian login with CSRF protection and role redirection.
"""

import sys
import os
import re

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from run import app
from app.models.user import User

print("--- STEP 1: VERIFYING DATABASE RECORDS ---")
with app.app_context():
    admin = User.query.filter_by(email="lead_admin@institution.edu").first()
    librarian = User.query.filter_by(email="staff_lib@institution.edu").first()

    assert admin is not None, "Admin not found in DB"
    assert librarian is not None, "Librarian not found in DB"
    assert admin.role == "ADMIN", f"Admin role incorrect: {admin.role}"
    assert librarian.role == "LIBRARIAN", f"Librarian role incorrect: {librarian.role}"
    assert admin.check_password("AdminPass2026!"), "Admin password hash failed verification"
    assert librarian.check_password("StaffPass2026!"), "Librarian password hash failed verification"

    print(f"✔ Admin DB Record verified: {admin.full_name} ({admin.email}) -> Role: {admin.role}")
    print(f"✔ Librarian DB Record verified: {librarian.full_name} ({librarian.email}) -> Role: {librarian.role}")

print("\n--- STEP 2: VERIFYING ADMIN LOGIN & DASHBOARD REDIRECTION ---")
client = app.test_client()

# GET /auth/login for session and CSRF token
login_page = client.get("/auth/login")
assert login_page.status_code == 200
csrf_match = re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', login_page.data.decode("utf-8"))
assert csrf_match, "Could not extract CSRF token from login form"
csrf_token = csrf_match.group(1)

# POST credentials
admin_login = client.post("/auth/login", data={
    "csrf_token": csrf_token,
    "email": "lead_admin@institution.edu",
    "password": "AdminPass2026!",
}, follow_redirects=True)

assert admin_login.status_code == 200
assert b"System Administrator" in admin_login.data
assert b"Lead Admin" in admin_login.data
assert b"Manage Staff" in admin_login.data
print("✔ Admin successfully logged in and redirected to /admin/dashboard")

# LOGOUT
client.get("/auth/logout")

print("\n--- STEP 3: VERIFYING LIBRARIAN LOGIN & DASHBOARD REDIRECTION ---")
# Fresh CSRF token
login_page2 = client.get("/auth/login")
csrf_token2 = re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', login_page2.data.decode("utf-8")).group(1)

librarian_login = client.post("/auth/login", data={
    "csrf_token": csrf_token2,
    "email": "staff_lib@institution.edu",
    "password": "StaffPass2026!",
}, follow_redirects=True)

assert librarian_login.status_code == 200
assert b"Library Staff" in librarian_login.data
assert b"Staff Librarian" in librarian_login.data
assert b"Daily Library Operations" in librarian_login.data
print("✔ Librarian successfully logged in and redirected to /librarian/dashboard")

print("\n--- ALL VERIFICATIONS PASSED SUCCESSFULLY ---")
