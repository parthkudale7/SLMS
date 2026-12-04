"""
Phase 12 Test Suite — Backup, Recovery & Data Management.

Tests:
1. Manual backup creates verified `.zip` archive in protected folder & logs metadata.
2. Admin can download backup archive cleanly; path traversal is rejected.
3. Backup contains all module records & schema metadata without plaintext passwords or secrets.
4. Invalid, corrupted, or tampered checksum archives are rejected on restore.
5. Controlled restoration enforces explicit `"RESTORE"` confirmation.
6. Pre-restore safety backup is created automatically before DB records are restored.
7. Scheduled backups & retention pruning keep only the configured newest scheduled copies.
8. Non-admin users (unauthenticated, Librarian, Student) are strictly blocked (302/403).
9. CSV exports contain accurate records without password hashes & log to DataExportLog.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO
import json
import os
import tempfile
import unittest
import zipfile

from app import create_app, db
from app.models.activity_log import ActivityLog
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.category import Category
from app.models.data_management import BackupRecord, DataExportLog
from app.models.fine_payment import FinePayment
from app.models.librarian import Librarian
from app.models.library_rule import LibraryRule
from app.models.notification import StudentNotification
from app.models.reading_goal import ReadingGoal
from app.models.student import Student
from app.models.user import User
from app.services.backup_service import run_scheduled_backup_if_due


class Phase12BackupRecoveryTestCase(unittest.TestCase):
    """End-to-end verification of Phase 12 Backup, Recovery & Data Management."""

    def setUp(self):
        self.app = create_app("testing")
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app.config["BACKUP_DIR"] = self.temp_dir.name
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()

        # Users
        self.admin = User(full_name="P12 Admin", email="p12admin@inst.edu", role=User.ROLE_ADMIN, is_active=True)
        self.admin.set_password("AdminSecret123!")
        self.librarian = User(full_name="P12 Librarian", email="p12lib@inst.edu", role=User.ROLE_LIBRARIAN, is_active=True)
        self.librarian.set_password("LibSecret123!")
        self.u_stu = User(full_name="=Formula Student", email="p12stu@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        self.u_stu.set_password("StuSecret123!")
        db.session.add_all([self.admin, self.librarian, self.u_stu])
        db.session.flush()

        self.lib_prof = Librarian(user_id=self.librarian.id, staff_id="LIB-1201", department="Archives")
        self.stu = Student(
            user_id=self.u_stu.id,
            student_id="STU-1201",
            roll_number="R-1201",
            department="Computer Science",
            academic_year="2026",
        )
        db.session.add_all([self.lib_prof, self.stu])

        db.session.add(LibraryRule(id=1, max_books_per_student=5, default_borrow_days=14, fine_per_day=Decimal("5.00")))
        self.cat = Category(name="Computer Science")
        db.session.add(self.cat)
        db.session.flush()

        self.book = Book(
            title="Database Internals",
            isbn="978-1200000001",
            author="Alex Petrov",
            publisher="OReilly",
            category_id=self.cat.id,
            publication_year=2023,
            total_copies=5,
            available_copies=4,
        )
        db.session.add(self.book)
        db.session.flush()

        today = date.today()
        self.issue = BookIssue(
            transaction_code="TXN-P12-01",
            student_id=self.stu.id,
            book_id=self.book.id,
            issue_date=today - timedelta(days=20),
            due_date=today - timedelta(days=5),
            return_date=today,
            status=BookIssue.STATUS_RETURNED,
            fine_amount=Decimal("25.00"),
        )
        db.session.add(self.issue)
        db.session.flush()

        db.session.add(
            FinePayment(
                book_issue_id=self.issue.id,
                student_id=self.stu.id,
                recorded_by_user_id=self.admin.id,
                amount_paid=Decimal("25.00"),
                payment_method="Cash",
                receipt_number="RCPT-P12-01",
                paid_at=datetime.now(timezone.utc),
            )
        )
        db.session.add(ReadingGoal(student_id=self.stu.id, goal_month=today.strftime("%Y-%m"), target_books=4))
        db.session.add(
            StudentNotification(
                student_id=self.stu.id,
                notification_type=StudentNotification.TYPE_BOOK_ISSUED,
                title="Book Issued Notice",
                message="Sample notification",
                dedup_key="TEST-P12",
            )
        )
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()
        self.temp_dir.cleanup()

    def _login(self, email: str, password: str, path: str = "/auth/login"):
        return self.client.post(path, data={"email": email, "password": password}, follow_redirects=True)

    def _logout(self):
        return self.client.get("/auth/logout", follow_redirects=True)

    # 1, 2 & 3. Manual backup, protected storage, admin download & verified ZIP contents
    def test_01_manual_backup_download_and_verified_contents(self):
        self._login("p12admin@inst.edu", "AdminSecret123!")

        page = self.client.get("/admin/backups")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Database Backup, Recovery", page.data)

        resp = self.client.post("/admin/backups/create", data={"notes": "Baseline snapshot"}, follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"completed successfully", resp.data)

        rec = BackupRecord.query.filter_by(backup_type=BackupRecord.TYPE_MANUAL).first()
        self.assertIsNotNone(rec)
        self.assertEqual(rec.status, BackupRecord.STATUS_SUCCESS)
        self.assertGreater(rec.file_size_bytes, 0)

        # Backup must live outside app/static/
        file_path = os.path.join(self.temp_dir.name, rec.filename)
        self.assertTrue(os.path.isfile(file_path))
        self.assertNotIn("static", file_path.lower())

        # Admin download works
        dl = self.client.get(f"/admin/backups/download/{rec.filename}")
        self.assertEqual(dl.status_code, 200)
        archive_bytes = dl.data
        dl.close()

        # Verify archive contents & zero plaintext secrets
        raw_text_check = archive_bytes.decode("latin1")
        self.assertNotIn("AdminSecret123!", raw_text_check)
        self.assertNotIn("StuSecret123!", raw_text_check)
        self.assertNotIn("dev-secret-key", raw_text_check)

        with zipfile.ZipFile(BytesIO(archive_bytes), "r") as zf:
            names = set(zf.namelist())
            self.assertEqual(names, {"manifest.json", "schema.json", "data.json"})
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            data = json.loads(zf.read("data.json").decode("utf-8"))
            self.assertEqual(manifest["format"], "SLMS_BACKUP_V1")
            self.assertEqual(len(data["books"]), 1)
            self.assertEqual(data["books"][0]["title"], "Database Internals")
            self.assertEqual(len(data["students"]), 1)
            self.assertEqual(len(data["book_issues"]), 1)
            self.assertEqual(len(data["fine_payments"]), 1)
            self.assertEqual(len(data["reading_goals"]), 1)
            self.assertEqual(len(data["student_notifications"]), 1)

        # Path traversal attempts rejected safely (404 from router on %2F, rejected on dot-dots)
        trav_slash = self.client.get("/admin/backups/download/..%2F..%2Fconfig.py")
        self.assertEqual(trav_slash.status_code, 404)
        trav_dot = self.client.get("/admin/backups/download/..evil.zip", follow_redirects=True)
        self.assertIn(b"Invalid backup filename", trav_dot.data)
        self._logout()

    # 4, 5 & 6. Invalid files rejected, explicit confirmation required, safety backup + exact restore
    def test_02_invalid_restore_confirmation_and_full_recovery(self):
        self._login("p12admin@inst.edu", "AdminSecret123!")

        # Create Baseline Backup #1
        self.client.post("/admin/backups/create", data={"notes": "Pre-change backup"}, follow_redirects=True)
        baseline = BackupRecord.query.filter_by(backup_type=BackupRecord.TYPE_MANUAL).first()
        dl = self.client.get(f"/admin/backups/download/{baseline.filename}")
        baseline_bytes = dl.data
        dl.close()

        # Mutate live database after backup (add extra book)
        extra_book = Book(
            title="Temporary Added Book",
            isbn="978-1200000099",
            author="Temp Author",
            publisher="Temp Press",
            category_id=self.cat.id,
            publication_year=2025,
            total_copies=2,
            available_copies=2,
        )
        db.session.add(extra_book)
        db.session.commit()
        self.assertEqual(Book.query.count(), 2)

        # Missing explicit confirmation rejected cleanly without changing DB
        no_conf = self.client.post(
            "/admin/backups/restore",
            data={
                "existing_filename": baseline.filename,
                "confirm_text": "YES",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Explicit confirmation is required", no_conf.data)
        self.assertEqual(Book.query.count(), 2)

        # Non-ZIP invalid file rejected cleanly
        bad_zip = self.client.post(
            "/admin/backups/restore",
            data={
                "confirm_checkbox": "on",
                "confirm_text": "RESTORE",
                "backup_file": (BytesIO(b"not-a-zip-archive"), "corrupt.zip"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertIn(b"Invalid backup file format", bad_zip.data)
        self.assertEqual(Book.query.count(), 2)

        # Tampered checksum inside valid ZIP rejected cleanly
        tampered_buf = BytesIO()
        with zipfile.ZipFile(BytesIO(baseline_bytes), "r") as src_zf, zipfile.ZipFile(tampered_buf, "w") as dst_zf:
            dst_zf.writestr("manifest.json", src_zf.read("manifest.json"))
            dst_zf.writestr("schema.json", src_zf.read("schema.json"))
            dst_zf.writestr("data.json", src_zf.read("data.json") + b" ")
        tampered_resp = self.client.post(
            "/admin/backups/restore",
            data={
                "confirm_checkbox": "on",
                "confirm_text": "RESTORE",
                "backup_file": (BytesIO(tampered_buf.getvalue()), "tampered.zip"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertIn(b"SHA-256 checksum mismatch", tampered_resp.data)
        self.assertEqual(Book.query.count(), 2)

        # Valid restoration succeeds -> creates PRE_RESTORE_SAFETY backup + reverts Book count to 1!
        ok_restore = self.client.post(
            "/admin/backups/restore",
            data={
                "confirm_checkbox": "on",
                "confirm_text": "RESTORE",
                "backup_file": (BytesIO(baseline_bytes), baseline.filename),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertIn(b"Database restored successfully", ok_restore.data)
        self.assertEqual(Book.query.count(), 1)
        self.assertIsNone(Book.query.filter_by(isbn="978-1200000099").first())

        safety = BackupRecord.query.filter_by(backup_type=BackupRecord.TYPE_SAFETY).first()
        self.assertIsNotNone(safety)
        self.assertTrue(os.path.isfile(os.path.join(self.temp_dir.name, safety.filename)))
        self.assertGreaterEqual(ActivityLog.query.filter_by(action=ActivityLog.ACTION_DATABASE_RESTORED).count(), 1)
        self._logout()

    # 7 & 8. Scheduled backup retention & unauthorized role restrictions
    def test_03_scheduled_backup_retention_and_rbac(self):
        self._login("p12admin@inst.edu", "AdminSecret123!")
        self.client.post(
            "/admin/backups/schedule",
            data={"is_enabled": "on", "frequency": "DAILY", "retention_count": "2"},
            follow_redirects=True,
        )
        for _ in range(3):
            res = run_scheduled_backup_if_due(force=True)
            self.assertTrue(res["ran"])
            self.assertNotIn("error", res)

        kept = BackupRecord.query.filter_by(backup_type=BackupRecord.TYPE_SCHEDULED).count()
        self.assertEqual(kept, 2)
        self._logout()

        # Unauthenticated, Librarian, Student all blocked
        self.assertEqual(self.client.get("/admin/backups").status_code, 302)
        self.assertEqual(self.client.get("/admin/data-management/export/students").status_code, 302)

        self._login("p12lib@inst.edu", "LibSecret123!")
        self.assertEqual(self.client.get("/admin/backups").status_code, 403)
        self.assertEqual(self.client.post("/admin/backups/create").status_code, 403)
        self.assertEqual(self.client.get("/admin/data-management/export/books").status_code, 403)
        self._logout()

        self._login("p12stu@inst.edu", "StuSecret123!", path="/student/login")
        self.assertEqual(self.client.get("/admin/backups").status_code, 403)
        self.assertEqual(self.client.post("/admin/backups/create").status_code, 403)
        self.assertEqual(self.client.get("/admin/data-management/export/fines").status_code, 403)
        self._logout()

    # 9. CSV Data Exports safe, accurate & logged
    def test_04_csv_data_exports_and_audit_logging(self):
        self._login("p12admin@inst.edu", "AdminSecret123!")

        for dataset, expected_snippet in (
            ("students", "STU-1201"),
            ("librarians", "LIB-1201"),
            ("books", "Database Internals"),
            ("borrowing", "TXN-P12-01"),
            ("fines", "RCPT-P12-01"),
            ("analytics", "Total Books"),
        ):
            r = self.client.get(f"/admin/data-management/export/{dataset}")
            self.assertEqual(r.status_code, 200)
            text_body = r.data.decode("utf-8-sig")
            r.close()
            self.assertIn(expected_snippet, text_body)
            self.assertNotIn("password_hash", text_body)
            self.assertNotIn("scrypt:", text_body)

        # Verify CSV formula neutralization on '=Formula Student'
        r_stu = self.client.get("/admin/data-management/export/students")
        stu_csv = r_stu.data.decode("utf-8-sig")
        r_stu.close()
        self.assertIn("'=Formula Student", stu_csv)

        self.assertEqual(DataExportLog.query.count(), 7)
        self._logout()


if __name__ == "__main__":
    unittest.main()
