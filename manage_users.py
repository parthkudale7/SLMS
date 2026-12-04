"""
Standalone secure provisioning CLI for Administrator and Librarian accounts.

Usage Examples:
    # 1. Fully interactive prompt (prompts for Name, Email, hidden Password):
    python manage_users.py create-admin
    python manage_users.py create-librarian

    # 2. Command-line argument execution:
    python manage_users.py create-admin --name "Chief Admin" --email admin@institution.edu --password "SecretPass123!"
    python manage_users.py create-librarian --name "Head Librarian" --email librarian@institution.edu --password "StaffPass123!"
"""

import sys
import re
import getpass
import argparse
from app import create_app, db
from app.models.user import User


def is_valid_email(email: str) -> bool:
    """Validate email format using standard regex."""
    pattern = r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"
    return bool(re.match(pattern, email.strip()))


def prompt_user_input(role_name: str, args):
    """Obtain and validate account parameters interactively if not passed via arguments."""
    name = args.name
    if not name:
        name = input(f"{role_name} Full Name: ").strip()

    email = args.email
    if not email:
        email = input(f"{role_name} Email Address: ").strip()

    password = args.password
    if not password:
        while True:
            p1 = getpass.getpass(f"{role_name} Password (min 8 chars): ")
            p2 = getpass.getpass("Confirm Password: ")
            if p1 != p2:
                print("❌ Error: Passwords do not match. Please try again.")
                continue
            if len(p1) < 8:
                print("❌ Error: Password must be at least 8 characters long.")
                continue
            password = p1
            break

    return name, email, password


def main():
    parser = argparse.ArgumentParser(
        description="SLMS Secure User Provisioning CLI (Admin & Librarian)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Subcommand: create-admin
    admin_parser = subparsers.add_parser("create-admin", help="Provision an administrator account")
    admin_parser.add_argument("--name", help="Full name of administrator")
    admin_parser.add_argument("--email", help="Administrator email address")
    admin_parser.add_argument("--password", help="Administrator password")

    # Subcommand: create-librarian
    lib_parser = subparsers.add_parser("create-librarian", help="Provision a librarian staff account")
    lib_parser.add_argument("--name", help="Full name of librarian")
    lib_parser.add_argument("--email", help="Librarian email address")
    lib_parser.add_argument("--password", help="Librarian password")

    args = parser.parse_args()

    role = User.ROLE_ADMIN if args.command == "create-admin" else User.ROLE_LIBRARIAN
    role_label = "Administrator" if role == User.ROLE_ADMIN else "Librarian"

    name, email, password = prompt_user_input(role_label, args)

    # Validation
    cleaned_name = name.strip()
    cleaned_email = email.strip().lower()

    if not cleaned_name or len(cleaned_name) < 2:
        print("❌ Error: Full name must be at least 2 characters long.")
        sys.exit(1)

    if not is_valid_email(cleaned_email):
        print(f"❌ Error: '{cleaned_email}' is not a valid email address.")
        sys.exit(1)

    if len(password) < 8:
        print("❌ Error: Password must be at least 8 characters long.")
        sys.exit(1)

    app = create_app()
    with app.app_context():
        db.create_all()

        existing = User.query.filter_by(email=cleaned_email).first()
        if existing:
            print(f"❌ Error: An account with email '{cleaned_email}' already exists (Current Role: {existing.role}).")
            sys.exit(1)

        user = User(
            full_name=cleaned_name,
            email=cleaned_email,
            role=role,
            is_active=True,
        )
        user.set_password(password)
        db.session.add(user)
        db.session.flush()

        if role == User.ROLE_LIBRARIAN:
            from app.models.librarian import Librarian

            db.session.add(
                Librarian(
                    user_id=user.id,
                    staff_id=f"LIB-{user.id:04d}",
                    department="General Library",
                )
            )

        db.session.commit()

        print(f"✔ SUCCESS: {role_label} account '{cleaned_email}' for '{cleaned_name}' created successfully.")


if __name__ == "__main__":
    main()
