"""
Reports & Analytics Routes (Phase 6).

Provides:
- Interactive Analytics & Reports Dashboard (/reports/ and /admin/reports)
- Date-filtered JSON Chart API (/reports/api/charts)
- Downloadable PDF & Excel (`.xlsx`) exports (/reports/export/pdf, /reports/export/excel)

Accessible to ADMIN and authorized LIBRARIAN staff via `@staff_required` / `@staff_api_required`.
Students receive 403 Forbidden; unauthenticated visitors redirect to login / 401 JSON.
"""

from datetime import datetime, timezone

from flask import Blueprint, current_app, flash, jsonify, render_template, request, send_file
from flask_login import current_user, login_required

from app.models.activity_log import ActivityLog
from app.services.audit_service import record_activity
from app.services.export_service import build_excel_report, build_pdf_report
from app.services.report_service import (
    DATE_PRESETS,
    REPORT_TYPES,
    get_report_charts_payload,
    get_report_summary_metrics,
    get_report_table_data,
    resolve_date_range,
)
from app.utils.decorators import staff_api_required, staff_required


reports_bp = Blueprint("reports", __name__, url_prefix="/reports")


def _base_template_for_user() -> str:
    if current_user.is_authenticated and current_user.is_admin:
        return "admin/base_admin.html"
    return "librarian/base_librarian.html"


def _allowed_report_types_for_user() -> dict[str, str]:
    """Return operational report types permitted for the current staff user."""
    if current_user.is_authenticated and current_user.is_admin:
        return dict(REPORT_TYPES)
    # Librarians get full library operational reports (borrowing, overdue, fines, inventory)
    return {
        k: v
        for k, v in REPORT_TYPES.items()
        if k in ("borrowing", "overdue", "fines", "inventory", "students")
    }


def _extract_report_filters():
    """Extract and validate query filter parameters."""
    preset = request.args.get("preset", "6m", type=str).strip().lower()
    date_from_raw = request.args.get("date_from", "", type=str).strip()
    date_to_raw = request.args.get("date_to", "", type=str).strip()
    report_type = request.args.get("report_type", "borrowing", type=str).strip().lower()
    search = request.args.get("q", "", type=str).strip()
    status_filter = request.args.get("status", "", type=str).strip()
    sort_by = request.args.get("sort", "newest", type=str).strip().lower()
    page = request.args.get("page", 1, type=int)

    date_ctx = resolve_date_range(
        preset=preset,
        date_from_raw=date_from_raw,
        date_to_raw=date_to_raw,
    )
    if report_type not in REPORT_TYPES:
        report_type = "borrowing"

    return {
        "date_ctx": date_ctx,
        "report_type": report_type,
        "search": search,
        "status_filter": status_filter,
        "sort_by": sort_by,
        "page": page or 1,
    }


def render_reports_dashboard(active_page: str = "reports"):
    """Shared Reports & Analytics view renderer (used by /reports/ and /admin/reports)."""
    params = _extract_report_filters()
    date_ctx = params["date_ctx"]
    if not date_ctx["valid"] and date_ctx["error"]:
        flash(date_ctx["error"], "warning")

    date_from = date_ctx["date_from"]
    date_to = date_ctx["date_to"]

    metrics = get_report_summary_metrics(date_from=date_from, date_to=date_to)
    charts = get_report_charts_payload(date_from=date_from, date_to=date_to)
    table_data = get_report_table_data(
        report_type=params["report_type"],
        date_from=date_from,
        date_to=date_to,
        search=params["search"],
        status_filter=params["status_filter"],
        sort_by=params["sort_by"],
        page=params["page"],
        per_page=15,
        paginate=True,
    )

    generated_at_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    library_name = current_app.config.get("APP_NAME", "Smart Library Management System")

    return render_template(
        "reports/index.html",
        base_template=_base_template_for_user(),
        user=current_user,
        active_page=active_page,
        library_name=library_name,
        generated_at_str=generated_at_str,
        date_presets=DATE_PRESETS,
        report_types=_allowed_report_types_for_user(),
        date_ctx=date_ctx,
        metrics=metrics,
        charts=charts,
        table_data=table_data,
        selected_report_type=params["report_type"],
        search=params["search"],
        selected_status=params["status_filter"],
        selected_sort=params["sort_by"],
    )


@reports_bp.route("/")
@login_required
@staff_required
def dashboard():
    """Reports & Analytics Dashboard for staff (ADMIN & LIBRARIAN)."""
    return render_reports_dashboard(active_page="reports")


@reports_bp.route("/api/charts")
@staff_api_required
def charts_api():
    """JSON endpoint returning date-filtered summary metrics and 6 chart series."""
    preset = request.args.get("preset", "6m", type=str).strip().lower()
    date_from_raw = request.args.get("date_from", "", type=str).strip()
    date_to_raw = request.args.get("date_to", "", type=str).strip()

    date_ctx = resolve_date_range(
        preset=preset,
        date_from_raw=date_from_raw,
        date_to_raw=date_to_raw,
    )
    if not date_ctx["valid"]:
        return jsonify({"status": "error", "message": date_ctx["error"]}), 400

    date_from = date_ctx["date_from"]
    date_to = date_ctx["date_to"]
    return jsonify(
        {
            "status": "success",
            "date_range": {
                "preset": date_ctx["preset"],
                "label": date_ctx["label"],
                "date_from": date_from.isoformat(),
                "date_to": date_to.isoformat(),
                "display_range": date_ctx["display_range"],
            },
            "metrics": get_report_summary_metrics(date_from=date_from, date_to=date_to),
            "charts": get_report_charts_payload(date_from=date_from, date_to=date_to),
        }
    )


@reports_bp.route("/export/pdf")
@login_required
@staff_required
def export_pdf():
    """Download the currently selected & filtered report as a formatted PDF file."""
    params = _extract_report_filters()
    date_ctx = params["date_ctx"]
    if not date_ctx["valid"]:
        flash(date_ctx["error"] or "Invalid date range for PDF export.", "danger")
        return render_reports_dashboard(active_page="reports"), 400

    table_data = get_report_table_data(
        report_type=params["report_type"],
        date_from=date_ctx["date_from"],
        date_to=date_ctx["date_to"],
        search=params["search"],
        status_filter=params["status_filter"],
        sort_by=params["sort_by"],
        paginate=False,
    )

    library_name = current_app.config.get("APP_NAME", "Smart Library Management System")
    generated_at_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    pdf_buf = build_pdf_report(
        library_name=library_name,
        report_title=table_data["title"],
        date_range_label=date_ctx["display_range"],
        generated_at_str=generated_at_str,
        columns=table_data["columns"],
        rows=table_data["rows"],
        summary_note=table_data["summary_note"],
    )

    record_activity(
        action=ActivityLog.ACTION_REPORT_EXPORTED,
        description=(
            f"Exported PDF report '{table_data['title']}' "
            f"({date_ctx['display_range']}, {table_data['total_count']} rows)."
        ),
        user=current_user._get_current_object(),
        related_record_type="Report",
    )

    filename = f"slms_{params['report_type']}_report_{date_ctx['date_to'].isoformat()}.pdf"
    return send_file(
        pdf_buf,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=filename,
    )


@reports_bp.route("/export/excel")
@login_required
@staff_required
def export_excel():
    """Download the currently selected & filtered report as a styled `.xlsx` workbook."""
    params = _extract_report_filters()
    date_ctx = params["date_ctx"]
    if not date_ctx["valid"]:
        flash(date_ctx["error"] or "Invalid date range for Excel export.", "danger")
        return render_reports_dashboard(active_page="reports"), 400

    table_data = get_report_table_data(
        report_type=params["report_type"],
        date_from=date_ctx["date_from"],
        date_to=date_ctx["date_to"],
        search=params["search"],
        status_filter=params["status_filter"],
        sort_by=params["sort_by"],
        paginate=False,
    )

    library_name = current_app.config.get("APP_NAME", "Smart Library Management System")
    generated_at_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    xlsx_buf = build_excel_report(
        library_name=library_name,
        report_title=table_data["title"],
        date_range_label=date_ctx["display_range"],
        generated_at_str=generated_at_str,
        columns=table_data["columns"],
        rows=table_data["rows"],
        summary_note=table_data["summary_note"],
    )

    record_activity(
        action=ActivityLog.ACTION_REPORT_EXPORTED,
        description=(
            f"Exported Excel report '{table_data['title']}' "
            f"({date_ctx['display_range']}, {table_data['total_count']} rows)."
        ),
        user=current_user._get_current_object(),
        related_record_type="Report",
    )

    filename = f"slms_{params['report_type']}_report_{date_ctx['date_to'].isoformat()}.xlsx"
    return send_file(
        xlsx_buf,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=filename,
    )
