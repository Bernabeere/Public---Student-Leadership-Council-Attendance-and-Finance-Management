
"""Filterable Financial Report: on-screen, print and Excel download."""

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from slc_authentication.permissions import groups_required

from .financial_report_utils import (
    build_report,
    describe_filters,
    filter_options,
    parse_filters,
    payments_table,
    summary_table,
)

REPORT_TITLE = "SLC Financial Report"


def _file_name(filters):
    school_year = filters["school_year"] or "All"

    return (
        f"SLC_Financial_Report_{school_year}_"
        f"{timezone.localdate():%Y%m%d}.xlsx"
    )


def _money_columns(columns):
    """Indexes of the columns that hold peso amounts."""

    money_words = (
        "Fee", "Paid", "Balance", "Fines", "Contributions",
        "Obligations", "Amount",
    )

    return {
        index
        for index, name in enumerate(columns)
        if any(word in name for word in money_words)
        and name not in ("Student ID", "Name")
    }


def _write_sheet(sheet, title, summary_lines, columns, rows, footer):
    sheet.append([REPORT_TITLE])
    sheet.append([title])
    sheet.append([f"Generated {timezone.localtime():%B %d, %Y %I:%M %p}"])

    for line in summary_lines:
        sheet.append([line])

    sheet.append([])

    sheet["A1"].font = Font(bold=True, size=14)
    sheet["A2"].font = Font(bold=True, size=12)

    header_row = sheet.max_row + 1
    sheet.append(columns)

    header_fill = PatternFill("solid", fgColor="17365D")

    for cell in sheet[header_row]:
        cell.fill = header_fill
        cell.font = Font(bold=True, color="FFFFFF")
        cell.alignment = Alignment(
            horizontal="center", vertical="center", wrap_text=True
        )

    money = _money_columns(columns)

    for row in rows:
        sheet.append([
            float(value) if index in money else value
            for index, value in enumerate(row)
        ])

    sheet.append([
        float(value) if index in money else value
        for index, value in enumerate(footer)
    ])

    last_row = sheet.max_row

    for cell in sheet[last_row]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="E8EEF7")

    for row in sheet.iter_rows(min_row=header_row + 1, max_row=last_row):
        for index in money:
            row[index].number_format = "#,##0.00"

    for index, name in enumerate(columns, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = (
            34 if name in ("Name", "Program", "Description") else 16
        )

    sheet.freeze_panes = sheet.cell(row=header_row + 1, column=1)


def export_excel(filters, report, summary_lines):
    """One workbook: a sheet of obligations and a sheet of payments."""

    workbook = Workbook()

    obligations = workbook.active
    obligations.title = "Obligations"

    columns, rows, footer = summary_table(report["summary"])
    _write_sheet(
        obligations, "Obligations per Student",
        summary_lines, columns, rows, footer,
    )

    payments = workbook.create_sheet("Payments")

    columns, rows, footer = payments_table(report["payments"])
    _write_sheet(
        payments, "Payment Transactions",
        summary_lines, columns, rows, footer,
    )

    response = HttpResponse(
        content_type=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        )
    )
    response["Content-Disposition"] = (
        f'attachment; filename="{_file_name(filters)}"'
    )
    workbook.save(response)

    return response


@login_required
@groups_required("Treasurer", "Administrator")
def financial_filter_report(request):

    filters = parse_filters(request.GET)
    options = filter_options(filters)
    report = build_report(filters)
    summary_lines = describe_filters(filters, options)

    if request.GET.get("download") == "xlsx":
        return export_excel(filters, report, summary_lines)

    # The Download button reuses exactly the applied filters.
    query = request.GET.copy()
    query.pop("download", None)

    return render(
        request,
        "financial_filter_report.html",
        {
            "filters": filters,
            "options": options,
            "summary": report["summary"],
            "payments": report["payments"],
            "summary_lines": summary_lines,
            "query_string": query.urlencode(),
            "generated_at": timezone.localtime(),
        },
    )
