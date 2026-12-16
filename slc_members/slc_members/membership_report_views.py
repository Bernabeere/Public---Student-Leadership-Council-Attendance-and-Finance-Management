
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import redirect
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

from .models import AnnualMembership


@login_required
def export_annual_membership_report(request):

    # -------------------------------------------------
    # ALLOW POST REQUESTS ONLY
    # -------------------------------------------------

    if request.method != "POST":
        return redirect("members")

    # -------------------------------------------------
    # ACADEMIC YEAR VALIDATION
    # -------------------------------------------------

    school_year_options = [
        f"{year}-{year + 1}"
        for year in range(2021, 2052)
    ]

    selected_school_year = request.POST.get(
        "school_year",
        ""
    ).strip()

    if selected_school_year not in school_year_options:
        return redirect("members")

    # -------------------------------------------------
    # GET FILTERED MEMBERSHIP IDS
    # -------------------------------------------------

    membership_ids_raw = request.POST.get(
        "membership_ids",
        ""
    ).strip()

    if not membership_ids_raw:
        return redirect("members")

    membership_ids = []

    for membership_id in membership_ids_raw.split(","):
        membership_id = membership_id.strip()

        if membership_id.isdigit():
            membership_ids.append(int(membership_id))

    # Remove duplicate IDs while preserving their order
    membership_ids = list(dict.fromkeys(membership_ids))

    if not membership_ids:
        return redirect("members")

    # -------------------------------------------------
    # RETRIEVE ONLY THE FILTERED RECORDS
    # -------------------------------------------------

    memberships = list(
        AnnualMembership.objects
        .select_related("member")
        .filter(
            school_year=selected_school_year,
            id__in=membership_ids
        )
        .order_by(
            "member__last_name",
            "member__first_name"
        )
    )

    if not memberships:
        return redirect("members")

    # -------------------------------------------------
    # CREATE EXCEL WORKBOOK
    # -------------------------------------------------

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Annual Membership"

    # Report title
    worksheet.merge_cells("A1:H1")
    worksheet["A1"] = (
        f"ANNUAL MEMBERSHIP RECORDS - A.Y. {selected_school_year}"
    )
    worksheet["A1"].font = Font(
        bold=True,
        size=14,
        color="FFFFFF"
    )
    worksheet["A1"].fill = PatternFill(
        fill_type="solid",
        fgColor="198754"
    )
    worksheet["A1"].alignment = Alignment(
        horizontal="center",
        vertical="center"
    )
    worksheet.row_dimensions[1].height = 30

    # Record count
    worksheet.merge_cells("A2:H2")
    worksheet["A2"] = f"Total Records: {len(memberships)}"
    worksheet["A2"].font = Font(
        bold=True,
        size=11
    )
    worksheet["A2"].alignment = Alignment(
        horizontal="left"
    )

    # Column headers
    headers = [
        "Student ID",
        "Full Name",
        "School Year",
        "Program",
        "Year Level",
        "Block / Section",
        "Position",
        "Enrollment Status",
    ]

    header_row = 4

    for column_number, header in enumerate(headers, start=1):
        cell = worksheet.cell(
            row=header_row,
            column=column_number,
            value=header
        )

        cell.font = Font(
            bold=True,
            color="FFFFFF"
        )
        cell.fill = PatternFill(
            fill_type="solid",
            fgColor="198754"
        )
        cell.alignment = Alignment(
            horizontal="center",
            vertical="center"
        )

    # -------------------------------------------------
    # INSERT MEMBERSHIP DATA
    # -------------------------------------------------

    for row_number, membership in enumerate(
        memberships,
        start=header_row + 1
    ):

        member = membership.member

        full_name_parts = [
            member.last_name,
            member.first_name,
        ]

        if member.middle_name:
            full_name_parts.append(member.middle_name)

        if member.suffix:
            full_name_parts.append(member.suffix)

        full_name = ", ".join(
            full_name_parts[:2]
        )

        if member.middle_name:
            full_name += f" {member.middle_name}"

        if member.suffix:
            full_name += f" {member.suffix}"

        row_data = [
            member.student_id_number,
            full_name,
            membership.school_year,
            membership.program,
            membership.year_level,
            membership.block_section or "—",
            membership.position,
            membership.get_enrollment_status_display(),
        ]

        for column_number, value in enumerate(
            row_data,
            start=1
        ):
            cell = worksheet.cell(
                row=row_number,
                column=column_number,
                value=value
            )

            cell.alignment = Alignment(
                vertical="center"
            )

    # -------------------------------------------------
    # FORMAT WORKSHEET
    # -------------------------------------------------

    thin_gray = Side(
        style="thin",
        color="D9E2F3"
    )

    for row in worksheet.iter_rows(
        min_row=header_row,
        max_row=worksheet.max_row,
        min_col=1,
        max_col=8
    ):
        for cell in row:
            cell.border = Border(
                bottom=thin_gray
            )

    column_widths = {
        "A": 18,
        "B": 35,
        "C": 18,
        "D": 22,
        "E": 18,
        "F": 22,
        "G": 20,
        "H": 22,
    }

    for column, width in column_widths.items():
        worksheet.column_dimensions[column].width = width

    worksheet.freeze_panes = "A5"
    worksheet.auto_filter.ref = (
        f"A{header_row}:H{worksheet.max_row}"
    )

    # -------------------------------------------------
    # RETURN EXCEL FILE
    # -------------------------------------------------

    filename = (
        f"Annual_Membership_Records_{selected_school_year}.xlsx"
    )

    response = HttpResponse(
        content_type=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        )
    )

    response["Content-Disposition"] = (
        f'attachment; filename="{filename}"'
    )

    workbook.save(response)

    return response
