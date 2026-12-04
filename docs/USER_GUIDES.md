# User Guides — Admin, Librarian & Student Portals

All workflows below reflect actual routes, permissions, and features implemented in SLMS.

---

## 1. Admin User Guide

Admins hold system-wide oversight at `/admin/dashboard`. Sign in via `/auth/login`.

- **Dashboard & Analytics (`/admin/dashboard`)**:
  - View live KPI cards (students, librarians, titles, total/available copies, currently issued, overdue books, unpaid fines, categories) and interactive Chart.js trends.
  - Filter dashboard intelligence by date preset (`7d`, `30d`, `6m`, `12m`, or custom dates) and customize widget visibility/order.
  - Monitor real-time **System Health** (database connection latency, backup freshness, alert status).
- **Student Management (`/admin/students`)**:
  - Add (`/admin/students/add`), edit, inspect profiles (`/admin/students/<id>`), filter by department/year/status, sort ascending/descending, change rows per page, or activate/deactivate student accounts.
- **Librarian Management (`/admin/staff`)**:
  - Create librarian profiles (`/admin/staff/add`), update staff details, reset librarian passwords, toggle active status, and review librarian activity summaries.
- **Book & Category Management (`/admin/books`, `/admin/categories`)**:
  - Add/edit/delete categories and books (`title`, `isbn`, `author`, `publisher`, `publication_year`, `total_copies`, optional cover upload <= 2 MB JPG/PNG/WEBP).
  - SLMS prevents reducing `total_copies` below currently issued count and blocks deleting books with active loans.
- **Circulation & Fine Oversight (`/admin/issue-return`, `/circulation/overdue`, `/circulation/fines`)**:
  - Issue and return books, review accrued daily fines, record verified payments (`Cash`, `Card`, `UPI`, `Bank Transfer`), and print/view transaction receipts (`/circulation/<issue_id>`).
- **Borrowing Rules Settings (`/admin/settings`)**:
  - Configure institution-wide `max_books_per_student`, `default_borrow_days`, and daily `fine_per_day`.
- **Audit Logs (`/admin/logs`)**:
  - Search and filter immutable security and operational logs by actor, role, action type, status (`SUCCESS`/`FAILED`), and date range.
- **Reports & Exports (`/admin/reports`)**:
  - Generate real-time reports (Borrowing Summary, Overdue, Fines, Inventory, Student Activity) and download **PDF** or **Excel (`.xlsx`)** exports.
- **Announcements (`/admin/announcements`) & Backups (`/admin/backups`)**:
  - Publish targeted notices to all students or active borrowers, manage ZIP database backups, schedule automated retention, and export CSV tables.
- **Global Search (`/admin/search`)**:
  - Search simultaneously across books, categories, students, librarians, borrowing records, audit logs, and reports from the topbar search field.

---

## 2. Librarian User Guide

Librarians operate daily circulation and catalog tasks at `/librarian/dashboard`. Sign in via `/librarian/login` (or `/auth/login`). Librarians are strictly blocked (`403`) from Admin-only modules (`/admin/staff`, `/admin/logs`, `/admin/settings`, `/admin/backups`).

- **Operational Dashboard (`/librarian/dashboard`)**:
  - Track 8 live library metrics (Total/Available/Issued/Overdue Books, Registered Students, Pending Returns, Today's Issues & Returns) plus recent transactions and personal logs.
- **Catalog & Categories (`/books/`, `/books/categories`)**:
  - Search with natural-language Smart Search, filter by category, availability, or publication year, sort results, add/edit books, and maintain categories.
- **Issue & Return Terminal (`/circulation/issue`, `/circulation/return`, `/circulation/`)**:
  - Issue available copies to active students (automatically enforcing max loan limits and copy availability), process returns, and trigger real-time student notifications (`BOOK_ISSUED`, `BOOK_RETURNED`).
- **Overdue & Fine Collection (`/circulation/overdue`, `/circulation/fines`)**:
  - Filter/sort overdue loans, record verified fine payments, and review receipt history.
- **Student Directory (`/librarian/students`)**:
  - Read-only directory with department/year/status filters, sorting, and individual borrowing summaries (`/librarian/students/<id>`).
- **Reports (`/reports/`) & Announcements (`/librarian/announcements`)**:
  - Run permitted operational reports/exports and send library announcements to students.
- **Global Search (`/librarian/search`)**:
  - Unified search across books, categories, students, borrowing records, and reports (never exposes Admin staff accounts or system audit logs).

---

## 3. Student User Guide

Students can register at `/auth/register` or sign in at `/student/login`. Every student view is strictly isolated to that student's own profile and history.

- **Student Dashboard (`/student/dashboard`)**:
  - View personalized **My Reading Insights** (total borrowed, active loans, return rate, reading consistency streak, category radar/breakdown, and editable **Monthly Reading Goal**).
  - Explore **Recommended For You** AI book suggestions tailored to your borrowing history, interests, and popular catalog trends.
- **AI Smart Book Search (`/student/books`)**:
  - Search naturally (e.g., *"books for artificial intelligence beginners"*), by title, author, category, or exact ISBN.
  - Filter simultaneously by Category, Availability, and Publication Year Range (`year_from`–`year_to`), sort results (relevance, popularity, availability, title, author, year), click popular category pills, or use autocomplete and recent searches.
- **AI Library Assistant Chatbot (`/student/assistant`)**:
  - Ask questions in plain English about available books, library borrowing rules/fine rates, personal active loans, due dates, or unpaid fines. Use quick-prompt pills or **Clear Conversation** anytime.
- **Borrowing History (`/student/history`) & Fines (`/student/fines`)**:
  - Filter transactions by status (`Issued`, `Overdue`, `Returned`), search by book or transaction code, sort history, change page size, and review fine calculation receipts.
- **Notification Center (`/student/notifications`)**:
  - Filter alerts (`All`, `Unread`, `Read`), search alerts, filter by notification type (`Due Soon`, `Due Today`, `Overdue`, `Book Issued`, `Fine Updated`, etc.), mark read/unread, clear read notices, and manage opt-in preferences (recommendations, goal reminders, new-book alerts).
- **Global Search (`/student/search`) & Profile (`/student/profile`)**:
  - Use topbar Global Search to search books, categories, your own loans, and your own alerts. Update reading interests or change your password cleanly at `/student/profile`.
