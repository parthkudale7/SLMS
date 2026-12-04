# Backup, Recovery & Data Export Guide

SLMS includes built-in database archiving, integrity verification, retention pruning, CSV data export, and full restoration for Administrators (`/admin/backups`).

---

## 1. Manual Backups (Admin Portal)

1. Sign in as an `ADMIN` and navigate to **Backup & Recovery** (`/admin/backups`).
2. Review **Last Successful Backup**, status summary, total records, and archive history.
3. Click **Create Manual Backup** (optionally add a descriptive note).
   - Backups create a compressed `.zip` archive containing structured JSON snapshots of library tables (`users`, `students`, `librarians`, `categories`, `books`, `book_issues`, `fine_payments`, `library_rules`, `activity_logs`, `student_notifications`, `notification_preferences`, `reading_goals`, `library_announcements`, `admin_dashboard_preferences`) plus a `manifest.json` with SHA-256 verification checksums.
4. Download any completed archive cleanly from the history table (`/admin/backups/<id>/download`).

---

## 2. Scheduled Automated Backups

Configure automated schedule interval and retention policy in `/admin/backups` (or run via server cron / Windows Task Scheduler):

```bash
# Runs only if scheduled backups are enabled & interval has elapsed
flask run-scheduled-backup

# Force an immediate CLI backup regardless of elapsed interval
flask run-scheduled-backup --force
```

Old archives exceeding the configured retention limit are pruned safely once a new verified backup succeeds.

---

## 3. CSV Data Exports

Administrators can export clean CSV files for external reporting or archiving directly from `/admin/backups`:
- **Books Catalog CSV**
- **Students CSV**
- **Borrowing & Circulation Records CSV**

---

## 4. Restoring from a Backup Archive

> **Caution**: Restoring replaces current table contents with the verified archive snapshot inside a database transaction (rolling back automatically if validation or checksum verification fails). Always create a fresh manual backup first.

1. Open `/admin/backups`.
2. Select a verified backup row or upload a valid SLMS `.zip` archive.
3. Confirm integrity verification and explicitly enter the required confirmation phrase (`RESTORE`) to prevent accidental overwrites.
4. Every backup creation, download, export, and restore attempt is recorded in **Audit Logs** (`/admin/logs`).
