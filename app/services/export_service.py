"""
Report Export Service — PDF (ReportLab) & Excel (OpenPyXL) Generators (Phase 6).

Produces print-ready PDF and `.xlsx` reports containing:
- Library / Institution Name
- Report Title
- Selected Date Range
- Generation Timestamp
- Tabular Data & Summary Footer
"""

from io import BytesIO
from typing import Any
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


NAVY_HEX = "0F2A4A"
BLUE_HEX = "EEF4FB"
BORDER_HEX = "CBD5E1"


def build_excel_report(
    library_name: str,
    report_title: str,
    date_range_label: str,
    generated_at_str: str,
    columns: list[dict[str, str]],
    rows: list[dict[str, Any]],
    summary_note: str = "",
) -> BytesIO:
    """Build a styled `.xlsx` workbook buffer in memory."""
    wb = Workbook()
    ws = wb.active
    ws.title = report_title[:31]

    col_count = max(1, len(columns))
    end_col_letter = get_column_letter(col_count)

    # Report Header Block
    ws.merge_cells(f"A1:{end_col_letter}1")
    ws["A1"] = library_name
    ws["A1"].font = Font(name="Calibri", size=15, bold=True, color=NAVY_HEX)
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center")

    ws.merge_cells(f"A2:{end_col_letter}2")
    ws["A2"] = f"Report: {report_title}"
    ws["A2"].font = Font(name="Calibri", size=12, bold=True, color="1E293B")

    ws.merge_cells(f"A3:{end_col_letter}3")
    meta_text = f"Date Range: {date_range_label}   |   Generated: {generated_at_str}"
    if summary_note:
        meta_text += f"   |   {summary_note}"
    ws["A3"] = meta_text
    ws["A3"].font = Font(name="Calibri", size=10, italic=True, color="475569")

    # Table Header Row (Row 5)
    header_fill = PatternFill(start_color=NAVY_HEX, end_color=NAVY_HEX, fill_type="solid")
    header_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    zebra_fill = PatternFill(start_color=BLUE_HEX, end_color=BLUE_HEX, fill_type="solid")
    thin_side = Side(style="thin", color=BORDER_HEX)
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    header_row_idx = 5
    for c_idx, col in enumerate(columns, start=1):
        cell = ws.cell(row=header_row_idx, column=c_idx, value=col["label"])
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="left", vertical="center")
        cell.border = cell_border
    ws.row_dimensions[header_row_idx].height = 24

    col_widths = [len(col["label"]) + 4 for col in columns]

    if rows:
        for r_offset, row_data in enumerate(rows):
            excel_row = header_row_idx + 1 + r_offset
            use_zebra = r_offset % 2 == 1
            for c_idx, col in enumerate(columns, start=1):
                val = row_data.get(col["key"], "")
                cell = ws.cell(row=excel_row, column=c_idx, value=val)
                cell.font = Font(name="Calibri", size=10, color="0F172A")
                cell.alignment = Alignment(horizontal="left", vertical="center")
                cell.border = cell_border
                if use_zebra:
                    cell.fill = zebra_fill
                col_widths[c_idx - 1] = max(col_widths[c_idx - 1], len(str(val)) + 3)
    else:
        ws.merge_cells(f"A6:{end_col_letter}6")
        empty_cell = ws["A6"]
        empty_cell.value = "No records found matching the selected date range and filters."
        empty_cell.font = Font(name="Calibri", size=10, italic=True, color="64748B")
        empty_cell.alignment = Alignment(horizontal="center", vertical="center")
        empty_cell.border = cell_border
        ws.row_dimensions[6].height = 22

    for c_idx, width in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(c_idx)].width = min(max(12, width), 42)

    ws.freeze_panes = f"A{header_row_idx + 1}"

    output = BytesIO()
    wb.save(output)
    output.seek(0)
    return output


def build_pdf_report(
    library_name: str,
    report_title: str,
    date_range_label: str,
    generated_at_str: str,
    columns: list[dict[str, str]],
    rows: list[dict[str, Any]],
    summary_note: str = "",
) -> BytesIO:
    """Build a crisp landscape A4 PDF report buffer using ReportLab."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=f"{library_name} - {report_title}",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "SLMSTitle",
        parent=styles["Heading1"],
        fontSize=15,
        leading=18,
        textColor=colors.HexColor(f"#{NAVY_HEX}"),
        spaceAfter=2,
    )
    subtitle_style = ParagraphStyle(
        "SLMSSubtitle",
        parent=styles["Heading2"],
        fontSize=11.5,
        leading=14,
        textColor=colors.HexColor("#1E293B"),
        spaceAfter=4,
    )
    meta_style = ParagraphStyle(
        "SLMSMeta",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#475569"),
        spaceAfter=8,
    )
    header_cell_style = ParagraphStyle(
        "SLMSHeaderCell",
        parent=styles["Normal"],
        fontSize=8,
        leading=10,
        textColor=colors.white,
        fontName="Helvetica-Bold",
    )
    body_cell_style = ParagraphStyle(
        "SLMSBodyCell",
        parent=styles["Normal"],
        fontSize=7.8,
        leading=9.8,
        textColor=colors.HexColor("#0F172A"),
    )

    story = [
        Paragraph(escape(library_name), title_style),
        Paragraph(escape(report_title), subtitle_style),
    ]
    meta_line = (
        f"<b>Selected Date Range:</b> {escape(date_range_label)} &nbsp;|&nbsp; "
        f"<b>Generated:</b> {escape(generated_at_str)}"
    )
    if summary_note:
        meta_line += f" &nbsp;|&nbsp; <b>Summary:</b> {escape(summary_note)}"
    story.append(Paragraph(meta_line, meta_style))
    story.append(Spacer(1, 3 * mm))

    page_usable_width = landscape(A4)[0] - (24 * mm)
    col_count = max(1, len(columns))
    col_width = page_usable_width / col_count

    header_row = [Paragraph(escape(col["label"]), header_cell_style) for col in columns]
    table_data = [header_row]

    if rows:
        for row_data in rows:
            table_data.append(
                [Paragraph(escape(str(row_data.get(col["key"], ""))), body_cell_style) for col in columns]
            )
    else:
        empty_row = [Paragraph("No records found matching the selected criteria.", body_cell_style)]
        empty_row.extend([Paragraph("", body_cell_style) for _ in range(col_count - 1)])
        table_data.append(empty_row)

    table = Table(table_data, colWidths=[col_width] * col_count, repeatRows=1)
    style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(f"#{NAVY_HEX}")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor(f"#{BORDER_HEX}")),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]
    if rows:
        for r_idx in range(1, len(table_data)):
            if r_idx % 2 == 0:
                style_cmds.append(
                    ("BACKGROUND", (0, r_idx), (-1, r_idx), colors.HexColor(f"#{BLUE_HEX}"))
                )
    else:
        style_cmds.append(("SPAN", (0, 1), (-1, 1)))
        style_cmds.append(("ALIGN", (0, 1), (-1, 1), "CENTER"))

    table.setStyle(TableStyle(style_cmds))
    story.append(table)

    doc.build(story)
    buffer.seek(0)
    return buffer
