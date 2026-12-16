
import re
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.contrib.staticfiles import finders
from django.db.models import Prefetch
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone

from openpyxl import Workbook
from openpyxl.drawing.image import Image as ExcelImage
from openpyxl.styles import (
    Alignment,
    Border,
    Font,
    PatternFill,
    Side,
)
from openpyxl.worksheet.page import PageMargins

from .models import (
    AnnualMembership,
    AttendanceSession,
    AttendanceRecord,
)


@login_required
def export_attendance_report(request, session_id):
    """
    Export a formal Excel attendance report for one attendance session.
    """

    session = get_object_or_404(
        AttendanceSession.objects.select_related(
            "created_by",
            "fee_settings",
        ),
        id=session_id,
    )

    attendance_records = (
        AttendanceRecord.objects.filter(session=session)
        .select_related("member")
        .prefetch_related(
            Prefetch(
                "member__memberships",
                queryset=AnnualMembership.objects.filter(
                    school_year=session.school_year
                ),
                to_attr="session_memberships",
            )
        )
        .order_by(
            "member__last_name",
            "member__first_name",
        )
    )

    # -------------------------------------------------
    # ATTENDANCE SUMMARY
    # -------------------------------------------------

    total_records = attendance_records.count()

    present_count = attendance_records.filter(
        status="PRESENT"
    ).count()

    late_count = attendance_records.filter(
        status="LATE"
    ).count()

    absent_count = attendance_records.filter(
        status="ABSENT"
    ).count()

    incomplete_count = attendance_records.filter(
        status="INCOMPLETE"
    ).count()

    total_fines = sum(
        (
            record.total_fine or Decimal("0.00")
            for record in attendance_records
        ),
        Decimal("0.00"),
    )

    prepared_at = timezone.localtime()

    # -------------------------------------------------
    # CREATE EXCEL WORKBOOK
    # -------------------------------------------------

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Attendance Report"

    # -------------------------------------------------
    # COLORS AND STYLES
    # -------------------------------------------------

    navy = "17365D"
    blue = "1F4E78"
    light_blue = "D9EAF7"
    very_light_blue = "EEF4FA"
    light_gray = "F2F2F2"
    white = "FFFFFF"
    dark_gray = "404040"
    green = "E2F0D9"
    yellow = "FFF2CC"
    red = "FCE4D6"

    thin_gray = Side(
        style="thin",
        color="BFBFBF",
    )

    all_thin_border = Border(
        left=thin_gray,
        right=thin_gray,
        top=thin_gray,
        bottom=thin_gray,
    )

    # -------------------------------------------------
    # PAGE SETTINGS
    # -------------------------------------------------

    worksheet.sheet_view.showGridLines = False

    worksheet.page_setup.orientation = "landscape"
    worksheet.page_setup.paperSize = worksheet.PAPERSIZE_A4
    worksheet.page_setup.fitToWidth = 1
    worksheet.page_setup.fitToHeight = 0

    worksheet.sheet_properties.pageSetUpPr.fitToPage = True

    worksheet.page_margins = PageMargins(
        left=0.25,
        right=0.25,
        top=0.50,
        bottom=0.50,
        header=0.20,
        footer=0.20,
    )

    worksheet.print_title_rows = "1:14"

    # -------------------------------------------------
    # COLUMN WIDTHS
    # -------------------------------------------------

    column_widths = {
        "A": 16,  # Student ID
        "B": 30,  # Student Name
        "C": 22,  # Course / Program
        "D": 18,  # Year Level
        "E": 14,  # Bloc
        "F": 15,  # Time In
        "G": 15,  # Time Out
        "H": 19,  # Attendance Status
        "I": 15,  # Total Fine
        "J": 28,  # Remarks
    }

    for column, width in column_widths.items():
        worksheet.column_dimensions[column].width = width

    # -------------------------------------------------
    # SLC LOGO
    # -------------------------------------------------

    logo_path = finders.find("images/slc-logo.png")

    if logo_path:
        logo = ExcelImage(logo_path)

        max_logo_width = 90
        max_logo_height = 90

        scale = min(
            max_logo_width / logo.width,
            max_logo_height / logo.height,
        )

        logo.width = int(logo.width * scale)
        logo.height = int(logo.height * scale)

        worksheet.add_image(logo, "A1")

    # -------------------------------------------------
    # REPORT HEADER
    # -------------------------------------------------

    worksheet.merge_cells("B1:J1")
    worksheet["B1"] = "CARD-MRI DEVELOPMENT INSTITUTE, INC."
    worksheet["B1"].font = Font(
        name="Arial",
        size=15,
        bold=True,
        color=navy,
    )
    worksheet["B1"].alignment = Alignment(
        horizontal="center",
        vertical="center",
    )
    worksheet.row_dimensions[1].height = 30

    worksheet.merge_cells("B2:J2")
    worksheet["B2"] = "STUDENT LEADERSHIP COUNCIL MANAGEMENT SYSTEM"
    worksheet["B2"].font = Font(
        name="Arial",
        size=11,
        bold=True,
        color=blue,
    )
    worksheet["B2"].alignment = Alignment(
        horizontal="center",
        vertical="center",
        wrap_text=True,
    )
    worksheet.row_dimensions[2].height = 25

    worksheet.merge_cells("B4:J4")
    worksheet["B4"] = "OFFICIAL ATTENDANCE REPORT"
    worksheet["B4"].font = Font(
        name="Arial",
        size=14,
        bold=True,
        color=white,
    )
    worksheet["B4"].fill = PatternFill(
        "solid",
        fgColor=navy,
    )
    worksheet["B4"].alignment = Alignment(
        horizontal="center",
        vertical="center",
    )
    worksheet.row_dimensions[4].height = 28

    worksheet.merge_cells("B5:J5")
    worksheet["B5"] = session.title
    worksheet["B5"].font = Font(
        name="Arial",
        size=12,
        bold=True,
        color=dark_gray,
    )
    worksheet["B5"].alignment = Alignment(
        horizontal="center",
        vertical="center",
        wrap_text=True,
    )
    worksheet.row_dimensions[5].height = 25

    # -------------------------------------------------
    # SESSION INFORMATION
    # -------------------------------------------------

    worksheet.merge_cells("A7:J7")
    worksheet["A7"] = "SESSION INFORMATION"
    worksheet["A7"].font = Font(
        name="Arial",
        size=10,
        bold=True,
        color=white,
    )
    worksheet["A7"].fill = PatternFill(
        "solid",
        fgColor=blue,
    )
    worksheet["A7"].alignment = Alignment(
        horizontal="left",
        vertical="center",
    )

    session_information = [
        ("Academic Year", str(session.school_year)),
        (
            "Attendance Date",
            session.date.strftime("%B %d, %Y"),
        ),
        (
            "Scheduled Start",
            session.scheduled_start_time.strftime("%I:%M %p"),
        ),
        (
            "Time-in Deadline",
            session.time_in_deadline.strftime("%I:%M %p"),
        ),
        (
            "Expected Time-out",
            session.expected_time_out.strftime("%I:%M %p"),
        ),
        (
            "Session Status",
            session.get_status_display(),
        ),
        (
            "Created By",
            str(session.created_by),
        ),
        (
            "Applicable Fee Settings",
            str(session.fee_settings),
        ),
    ]

    if session.remarks:
        session_information.append(
            ("Remarks", session.remarks)
        )

    row = 8

    for label, value in session_information:
        worksheet.cell(row=row, column=1, value=label)
        worksheet.cell(row=row, column=2, value=value)

        worksheet.merge_cells(
            start_row=row,
            start_column=2,
            end_row=row,
            end_column=10,
        )

        label_cell = worksheet.cell(row=row, column=1)
        value_cell = worksheet.cell(row=row, column=2)

        label_cell.font = Font(
            name="Arial",
            size=9,
            bold=True,
            color=dark_gray,
        )
        label_cell.fill = PatternFill(
            "solid",
            fgColor=light_blue,
        )

        value_cell.font = Font(
            name="Arial",
            size=9,
            color=dark_gray,
        )

        for column in range(1, 11):
            worksheet.cell(
                row=row,
                column=column,
            ).border = all_thin_border

        label_cell.alignment = Alignment(
            vertical="center",
        )
        value_cell.alignment = Alignment(
            vertical="center",
            wrap_text=True,
        )

        worksheet.row_dimensions[row].height = 20
        row += 1

    # -------------------------------------------------
    # ATTENDANCE SUMMARY
    # -------------------------------------------------

    summary_title_row = row + 1

    worksheet.merge_cells(
        start_row=summary_title_row,
        start_column=1,
        end_row=summary_title_row,
        end_column=10,
    )

    summary_title = worksheet.cell(
        row=summary_title_row,
        column=1,
        value="ATTENDANCE SUMMARY",
    )

    summary_title.font = Font(
        name="Arial",
        size=10,
        bold=True,
        color=white,
    )
    summary_title.fill = PatternFill(
        "solid",
        fgColor=blue,
    )
    summary_title.alignment = Alignment(
        horizontal="left",
        vertical="center",
    )

    summary_headers_row = summary_title_row + 1

    summary_items = [
        ("Total Records", total_records),
        ("Present", present_count),
        ("Late", late_count),
        ("Absent", absent_count),
        ("Incomplete", incomplete_count),
        ("Total Assessed Fines", float(total_fines)),
    ]

    summary_column = 1

    for label, value in summary_items:
        label_cell = worksheet.cell(
            row=summary_headers_row,
            column=summary_column,
            value=label,
        )

        value_cell = worksheet.cell(
            row=summary_headers_row + 1,
            column=summary_column,
            value=value,
        )

        label_cell.font = Font(
            name="Arial",
            size=9,
            bold=True,
            color=white,
        )
        label_cell.fill = PatternFill(
            "solid",
            fgColor=navy,
        )
        label_cell.alignment = Alignment(
            horizontal="center",
            vertical="center",
            wrap_text=True,
        )

        value_cell.font = Font(
            name="Arial",
            size=11,
            bold=True,
            color=dark_gray,
        )
        value_cell.fill = PatternFill(
            "solid",
            fgColor=very_light_blue,
        )
        value_cell.alignment = Alignment(
            horizontal="center",
            vertical="center",
        )

        label_cell.border = all_thin_border
        value_cell.border = all_thin_border

        if label == "Total Assessed Fines":
            value_cell.number_format = '"₱"#,##0.00'

        summary_column += 1

    worksheet.row_dimensions[summary_headers_row].height = 32
    worksheet.row_dimensions[summary_headers_row + 1].height = 25

    # -------------------------------------------------
    # DETAILED ATTENDANCE RECORDS
    # -------------------------------------------------

    details_title_row = summary_headers_row + 3

    worksheet.merge_cells(
        start_row=details_title_row,
        start_column=1,
        end_row=details_title_row,
        end_column=10,
    )

    details_title = worksheet.cell(
        row=details_title_row,
        column=1,
        value="DETAILED STUDENT ATTENDANCE RECORDS",
    )

    details_title.font = Font(
        name="Arial",
        size=10,
        bold=True,
        color=white,
    )
    details_title.fill = PatternFill(
        "solid",
        fgColor=blue,
    )
    details_title.alignment = Alignment(
        horizontal="left",
        vertical="center",
    )

    headers_row = details_title_row + 1

    headers = [
        "Student ID",
        "Student Name",
        "Course / Program",
        "Year Level",
        "Bloc",
        "Time In",
        "Time Out",
        "Attendance Status",
        "Total Fine",
        "Remarks",
    ]

    for column, header in enumerate(headers, start=1):
        cell = worksheet.cell(
            row=headers_row,
            column=column,
            value=header,
        )

        cell.font = Font(
            name="Arial",
            size=9,
            bold=True,
            color=white,
        )
        cell.fill = PatternFill(
            "solid",
            fgColor=navy,
        )
        cell.alignment = Alignment(
            horizontal="center",
            vertical="center",
            wrap_text=True,
        )
        cell.border = all_thin_border

    worksheet.row_dimensions[headers_row].height = 32

    # -------------------------------------------------
    # STUDENT RECORD ROWS
    # -------------------------------------------------

    current_row = headers_row + 1

    status_fills = {
        "PRESENT": green,
        "LATE": yellow,
        "ABSENT": red,
        "INCOMPLETE": light_gray,
    }

    for record in attendance_records:

        member = record.member

        middle_name = (
            f" {member.middle_name}"
            if member.middle_name
            else ""
        )

        suffix = (
            f" {member.suffix}"
            if getattr(member, "suffix", None)
            else ""
        )

        student_name = (
            f"{member.last_name}, "
            f"{member.first_name}"
            f"{middle_name}"
            f"{suffix}"
        ).strip()

        # Get the AnnualMembership matching this session's school year.
        memberships = member.session_memberships

        membership = memberships[0] if memberships else None

        program = membership.program if membership else ""
        year_level = membership.year_level if membership else ""
        block_section = membership.block_section if membership else ""

        time_in = (
            timezone.localtime(record.time_in).strftime("%I:%M %p")
            if record.time_in
            else "Not recorded"
        )

        time_out = (
            timezone.localtime(record.time_out).strftime("%I:%M %p")
            if record.time_out
            else "Not recorded"
        )

        status = record.get_status_display()

        row_values = [
            member.student_id_number,
            student_name,
            program,
            year_level,
            block_section,
            time_in,
            time_out,
            status,
            float(record.total_fine or Decimal("0.00")),
            record.remarks or "",
        ]

        for column, value in enumerate(row_values, start=1):
            cell = worksheet.cell(
                row=current_row,
                column=column,
                value=value,
            )

            cell.font = Font(
                name="Arial",
                size=9,
                color=dark_gray,
            )

            cell.border = all_thin_border
            cell.alignment = Alignment(
                vertical="center",
                horizontal=(
                    "center"
                    if column in [1, 4, 5, 6, 7, 8, 9]
                    else "left"
                ),
                wrap_text=True,
            )

            if column == 9:
                cell.number_format = '"₱"#,##0.00'

            if column == 8:
                cell.font = Font(
                    name="Arial",
                    size=9,
                    bold=True,
                    color=dark_gray,
                )

                status_key = record.status
                fill_color = status_fills.get(
                    status_key,
                    white,
                )

                cell.fill = PatternFill(
                    "solid",
                    fgColor=fill_color,
                )

        if current_row % 2 == 0:
            for column in range(1, 11):
                cell = worksheet.cell(
                    row=current_row,
                    column=column,
                )

                if column != 8:
                    cell.fill = PatternFill(
                        "solid",
                        fgColor="F8FAFC",
                    )

        worksheet.row_dimensions[current_row].height = 22
        current_row += 1

    if total_records == 0:
        worksheet.merge_cells(
            start_row=current_row,
            start_column=1,
            end_row=current_row,
            end_column=10,
        )

        empty_cell = worksheet.cell(
            row=current_row,
            column=1,
            value="No attendance records found for this session.",
        )

        empty_cell.font = Font(
            name="Arial",
            size=10,
            italic=True,
            color=dark_gray,
        )
        empty_cell.alignment = Alignment(
            horizontal="center",
            vertical="center",
        )
        empty_cell.border = all_thin_border

        current_row += 1

    # -------------------------------------------------
    # REPORT FOOTER
    # -------------------------------------------------

    footer_row = current_row + 2

    worksheet.merge_cells(
        start_row=footer_row,
        start_column=1,
        end_row=footer_row,
        end_column=10,
    )

    footer = worksheet.cell(
        row=footer_row,
        column=1,
        value=(
            "Report generated by the Student Leadership Council "
            "Management System "
            f"on {prepared_at.strftime('%B %d, %Y at %I:%M %p')}."
        ),
    )

    footer.font = Font(
        name="Arial",
        size=8,
        italic=True,
        color="666666",
    )
    footer.alignment = Alignment(
        horizontal="right",
        vertical="center",
    )

    worksheet.merge_cells(
        start_row=footer_row + 3,
        start_column=1,
        end_row=footer_row + 3,
        end_column=4,
    )

    worksheet.cell(
        row=footer_row + 3,
        column=1,
        value="Prepared by: __________________________",
    ).font = Font(
        name="Arial",
        size=9,
        bold=True,
    )

    worksheet.merge_cells(
        start_row=footer_row + 3,
        start_column=6,
        end_row=footer_row + 3,
        end_column=10,
    )

    worksheet.cell(
        row=footer_row + 3,
        column=6,
        value="Verified by: __________________________",
    ).font = Font(
        name="Arial",
        size=9,
        bold=True,
    )

    # -------------------------------------------------
    # PRINT AREA
    # -------------------------------------------------

    # No freeze panes: all rows and columns remain unfrozen.

    worksheet.print_area = f"A1:J{footer_row + 3}"

    worksheet.sheet_properties.pageSetUpPr.fitToPage = True

    # -------------------------------------------------
    # GENERATE DOWNLOAD RESPONSE
    # -------------------------------------------------

    safe_title = re.sub(
        r"[^A-Za-z0-9_-]+",
        "_",
        session.title,
    ).strip("_")

    safe_date = session.date.strftime("%Y%m%d")

    filename = (
        f"Attendance_Report_{safe_title}_{safe_date}.xlsx"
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
