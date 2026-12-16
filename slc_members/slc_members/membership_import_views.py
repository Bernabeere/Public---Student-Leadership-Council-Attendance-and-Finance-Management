
from datetime import date, datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.workbook.defined_name import DefinedName

from .models import Member, AnnualMembership
from .membership_fee_utils import apply_membership_fee_snapshot
from slc_authentication.permissions import groups_required
from .attendance_views import sync_membership_attendance
from .stop_utils import apply_stop_cleanup


# =====================================================
# EXCEL TEMPLATE SETTINGS
# =====================================================

SHEET_NAME = "Annual Membership Data"

HEADERS = [
    "Student ID Number",
    "First Name",
    "Middle Name",
    "Last Name",
    "Gender",
    "Suffix",
    "Contact Number",
    "Email",
    "School Year",
    "Program",
    "Year Level",
    "Bloc / Section",
    "Position",
    "Enrollment Status",
    "Date Joined",
]

# Newer template: one extra, optional column used for STOPPED students.
# Files made with the earlier template (without this column) still work.
DATE_STOPPED_HEADER = "Date Stopped"

TEMPLATE_HEADERS = HEADERS + [DATE_STOPPED_HEADER]


def headers_match(uploaded_headers):
    """Accept the current template and the earlier, shorter one."""

    trimmed = list(uploaded_headers)

    while trimmed and not trimmed[-1]:
        trimmed.pop()

    return trimmed in (HEADERS, TEMPLATE_HEADERS)


GENDER_CHOICES = [
    "Male",
    "Female",
]

SCHOOL_YEAR_CHOICES = [
    f"{year}-{year + 1}"
    for year in range(2021, 2052)
]

PROGRAM_CHOICES = [
    "Bachelor of Science in Information Systems (BSIS)",
    "Bachelor of Science in Accountancy (BSA)",
    "Bachelor of Science in Accounting Information Systems (BSAIS)",
    "Bachelor of Science in Tourism Management (BSTM)",
    "Bachelor of Science in Entrepreneurship with Specialization in Microfinance (BSE)",
    "Bachelor of Science in Criminology (BSCRIM)",
]

YEAR_LEVEL_CHOICES = [
    "First Year",
    "First Year Irregular",
    "Second Year",
    "Second Year Irregular",
    "Third Year",
    "Third Year Irregular",
    "Fourth Year",
    "Fourth Year Irregular",
]

POSITION_CHOICES = [
    "President",
    "Vice President",
    "Secretary",
    "Assistant Secretary",
    "Treasurer",
    "Assistant Treasurer",
    "Auditor",
    "Public Information Officer (PIO)",
    "Peace Officer",
    "Grade / Year Level Representative",
    "Member",
]


# =====================================================
# DOWNLOAD ANNUAL MEMBERSHIP EXCEL TEMPLATE
# =====================================================

@login_required
def download_annual_membership_template(request):

    workbook = Workbook()

    worksheet = workbook.active
    worksheet.title = SHEET_NAME

    # -------------------------------------------------
    # INSTRUCTIONS SHEET
    # -------------------------------------------------

    instructions = workbook.create_sheet("Instructions")

    instructions["A1"] = "SLC ANNUAL MEMBERSHIP EXCEL TEMPLATE"
    instructions["A1"].font = Font(
        bold=True,
        size=16,
        color="FFFFFF"
    )
    instructions["A1"].fill = PatternFill(
        "solid",
        fgColor="17365D"
    )

    instructions.merge_cells("A1:B1")

    instruction_rows = [
        ("PURPOSE", "Use this template to upload Annual Membership Records."),
        ("STEP 1", "Open the Annual Membership Data sheet."),
        ("STEP 2", "Paste or encode student information beginning on Row 2."),
        ("STEP 3", "Do not rename, delete, or rearrange the column headers."),
        ("STEP 4", "Complete all required fields."),
        ("STEP 5", "Select values from the dropdowns for Gender, School Year, Program, Year Level, Position, and Enrollment Status."),
        ("STEP 6", "Enter any valid Bloc / Section name. This field does not use a dropdown."),
        ("STEP 7", "Save the completed file in .xlsx format."),
        ("STEP 8", "Upload the completed file through the SLC system."),
        ("", ""),
        ("REQUIRED FIELDS", "Student ID Number, First Name, Last Name, Gender, School Year, Program, Year Level, Bloc / Section, Position, Enrollment Status, Date Joined."),
        ("OPTIONAL FIELDS", "Middle Name, Suffix, Contact Number, Email."),
        ("STOPPED STUDENTS", "Choose STOPPED as the Enrollment Status for a student who stopped schooling, and enter the Date Stopped (YYYY-MM-DD). Fines, activities and contributions from that date onward will not be charged to the student. Date Stopped is required only for STOPPED."),
        ("GENDER", "Select either Male or Female from the dropdown list."),
        ("DATE FORMAT", "Use YYYY-MM-DD, for example: 2026-06-15."),
        ("STUDENT ID CONFLICT", "If a Student ID Number already has an Annual Membership for the same School Year, the row will be skipped. Existing records will not be changed."),
        ("DUPLICATE IN FILE", "If the same Student ID Number appears more than once in the uploaded file, only its first occurrence will be processed."),
        ("INVALID ROWS", "Rows with missing or invalid required information will not be imported."),
        ("FINANCIAL RECORDS", "Membership fee amounts and payment histories are not imported or overwritten. Approved fee settings will be applied by the system."),
        ("IMPORTANT", "Do not include payment amounts or attendance fine information in this template."),
    ]

    for row_number, (label, description) in enumerate(
        instruction_rows,
        start=3
    ):
        instructions.cell(row_number, 1, label)
        instructions.cell(row_number, 2, description)

        instructions.cell(row_number, 1).font = Font(
            bold=True,
            color="17365D"
        )

        instructions.cell(row_number, 2).alignment = Alignment(
            wrap_text=True,
            vertical="top"
        )

    instructions.column_dimensions["A"].width = 24
    instructions.column_dimensions["B"].width = 100

    # -------------------------------------------------
    # DATA SHEET HEADERS
    # -------------------------------------------------

    worksheet.append(TEMPLATE_HEADERS)

    header_fill = PatternFill(
        "solid",
        fgColor="17365D"
    )

    header_font = Font(
        bold=True,
        color="FFFFFF"
    )

    header_alignment = Alignment(
        horizontal="center",
        vertical="center",
        wrap_text=True
    )

    for cell in worksheet[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = header_alignment

    worksheet.row_dimensions[1].height = 35

    # -------------------------------------------------
    # COLUMN WIDTHS
    # -------------------------------------------------

    column_widths = {
        "A": 22,
        "B": 20,
        "C": 20,
        "D": 20,
        "E": 14,
        "F": 12,
        "G": 20,
        "H": 30,
        "I": 18,
        "J": 75,
        "K": 25,
        "L": 22,
        "M": 38,
        "N": 22,
        "O": 18,
        "P": 18,
    }

    for column, width in column_widths.items():
        worksheet.column_dimensions[column].width = width

    worksheet.freeze_panes = "A2"
    worksheet.auto_filter.ref = "A1:P1001"

    for row_number in range(2, 1002):
        worksheet.cell(row_number, 1).number_format = "@"
        worksheet.cell(row_number, 15).number_format = "yyyy-mm-dd"
        worksheet.cell(row_number, 16).number_format = "yyyy-mm-dd"

    # -------------------------------------------------
    # DROPDOWN LISTS
    # -------------------------------------------------

    lists_sheet = workbook.create_sheet("Lists")

    list_definitions = {
        "GenderChoices": GENDER_CHOICES,
        "SchoolYearChoices": SCHOOL_YEAR_CHOICES,
        "ProgramChoices": PROGRAM_CHOICES,
        "YearLevelChoices": YEAR_LEVEL_CHOICES,
        "PositionChoices": POSITION_CHOICES,
        "EnrollmentStatusChoices": [
            value
            for value, label in AnnualMembership.ENROLLMENT_CHOICES
        ],
    }

    for column_number, (list_name, values) in enumerate(
        list_definitions.items(),
        start=1
    ):
        column_letter = lists_sheet.cell(
            row=1,
            column=column_number
        ).column_letter

        for row_number, value in enumerate(values, start=1):
            lists_sheet.cell(
                row=row_number,
                column=column_number,
                value=value
            )

        final_row = len(values)

        workbook.defined_names.add(
            DefinedName(
                list_name,
                attr_text=(
                    f"'Lists'!${column_letter}$1:"
                    f"${column_letter}${final_row}"
                )
            )
        )

    lists_sheet.sheet_state = "hidden"

    # -------------------------------------------------
    # APPLY STRICT DROPDOWN VALIDATION
    # -------------------------------------------------

    validations = [
        ("E2:E1001", "=GenderChoices"),
        ("I2:I1001", "=SchoolYearChoices"),
        ("J2:J1001", "=ProgramChoices"),
        ("K2:K1001", "=YearLevelChoices"),
        ("M2:M1001", "=PositionChoices"),
        ("N2:N1001", "=EnrollmentStatusChoices"),
    ]

    for cell_range, formula in validations:

        validation = DataValidation(
            type="list",
            formula1=formula,
            allow_blank=False
        )

        validation.errorTitle = "Invalid Selection"
        validation.error = (
            "Please select a valid value from the dropdown list."
        )

        validation.showErrorMessage = True
        validation.errorStyle = "stop"

        validation.showInputMessage = True
        validation.promptTitle = "Select a Value"
        validation.prompt = (
            "Please select one of the available dropdown choices."
        )

        worksheet.add_data_validation(validation)
        validation.add(cell_range)

    # -------------------------------------------------
    # REQUIRED-FIELD HIGHLIGHTING
    # -------------------------------------------------

    required_columns = [
        "A", "B", "D", "E", "I",
        "J", "K", "L", "M", "N", "O"
    ]

    required_fill = PatternFill(
        "solid",
        fgColor="FFF2CC"
    )

    for column in required_columns:
        for row_number in range(2, 1002):
            worksheet[f"{column}{row_number}"].fill = required_fill

    # -------------------------------------------------
    # DOWNLOAD RESPONSE
    # -------------------------------------------------

    response = HttpResponse(
        content_type=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        )
    )

    response["Content-Disposition"] = (
        'attachment; filename="SLC_Annual_Membership_Template.xlsx"'
    )

    workbook.save(response)

    return response


# =====================================================
# EXCEL VALUE HELPERS
# =====================================================

def clean_excel_value(value):

    if value is None:
        return ""

    return str(value).strip()


def parse_excel_date(value, label="Date Joined"):

    if isinstance(value, datetime):
        return value.date()

    if isinstance(value, date):
        return value

    if not value:
        return None

    value = str(value).strip()

    try:
        return datetime.strptime(
            value,
            "%Y-%m-%d"
        ).date()

    except ValueError:
        raise ValueError(
            f"{label} must use YYYY-MM-DD format."
        )


def validate_membership_row(row):

    errors = []

    student_id = clean_excel_value(row.get("Student ID Number"))
    first_name = clean_excel_value(row.get("First Name"))
    middle_name = clean_excel_value(row.get("Middle Name"))
    last_name = clean_excel_value(row.get("Last Name"))
    gender = clean_excel_value(row.get("Gender"))
    suffix = clean_excel_value(row.get("Suffix"))
    contact_number = clean_excel_value(row.get("Contact Number"))
    email = clean_excel_value(row.get("Email"))
    school_year = clean_excel_value(row.get("School Year"))
    program = clean_excel_value(row.get("Program"))
    year_level = clean_excel_value(row.get("Year Level"))
    block_section = clean_excel_value(row.get("Bloc / Section"))
    position = clean_excel_value(row.get("Position"))
    enrollment_status = clean_excel_value(
        row.get("Enrollment Status")
    ).upper()

    try:
        date_joined = parse_excel_date(
            row.get("Date Joined")
        )
    except ValueError as error:
        date_joined = None
        errors.append(str(error))

    try:
        date_stopped = parse_excel_date(
            row.get(DATE_STOPPED_HEADER),
            label=DATE_STOPPED_HEADER
        )
    except ValueError as error:
        date_stopped = None
        errors.append(str(error))

    required_values = {
        "Student ID Number": student_id,
        "First Name": first_name,
        "Last Name": last_name,
        "Gender": gender,
        "School Year": school_year,
        "Program": program,
        "Year Level": year_level,
        "Bloc / Section": block_section,
        "Position": position,
        "Enrollment Status": enrollment_status,
        "Date Joined": date_joined,
    }

    for field_name, value in required_values.items():
        if not value:
            errors.append(
                f"{field_name} is required."
            )

    if student_id and len(student_id) > 30:
        errors.append(
            "Student ID Number must not exceed 30 characters."
        )

    if gender and gender not in GENDER_CHOICES:
        errors.append(
            "Gender must be either Male or Female."
        )

    if school_year and school_year not in SCHOOL_YEAR_CHOICES:
        errors.append("Invalid School Year.")

    if program and program not in PROGRAM_CHOICES:
        errors.append("Invalid Course / Program.")

    if year_level and year_level not in YEAR_LEVEL_CHOICES:
        errors.append("Invalid Year Level.")

    if position and position not in POSITION_CHOICES:
        errors.append("Invalid Position.")

    valid_enrollment_statuses = {
        value
        for value, label in AnnualMembership.ENROLLMENT_CHOICES
    }

    if (
        enrollment_status
        and enrollment_status not in valid_enrollment_statuses
    ):
        errors.append(
            "Enrollment Status must be ENROLLED, NOT_ENROLLED or STOPPED."
        )

    if enrollment_status == "STOPPED":

        if not date_stopped:
            errors.append(
                "Date Stopped is required for a STOPPED student."
            )

        elif date_joined and date_stopped < date_joined:
            errors.append(
                "Date Stopped cannot be earlier than Date Joined."
            )

    else:
        # Only STOPPED students have a Date Stopped.
        date_stopped = None

    if email:
        try:
            validate_email(email)
        except ValidationError:
            errors.append("Invalid Email Address.")

    return {
        "student_id_number": student_id,
        "first_name": first_name,
        "middle_name": middle_name,
        "last_name": last_name,
        "gender": gender,
        "suffix": suffix,
        "contact_number": contact_number,
        "email": email,
        "school_year": school_year,
        "program": program,
        "year_level": year_level,
        "block_section": block_section,
        "position": position,
        "enrollment_status": enrollment_status,
        "date_joined": date_joined,
        "date_stopped": date_stopped,
        "errors": errors,
    }


# =====================================================
# FIND THE ANNUAL MEMBERSHIP DATA WORKSHEET
# =====================================================

def find_annual_membership_worksheet(workbook):

    if SHEET_NAME in workbook.sheetnames:
        return workbook[SHEET_NAME]

    for worksheet in workbook.worksheets:

        if worksheet.max_row < 1:
            continue

        uploaded_headers = [
            clean_excel_value(cell.value)
            for cell in worksheet[1]
        ]

        if headers_match(uploaded_headers):
            return worksheet

    return None


# =====================================================
# FIND OR REUSE EXISTING MEMBER
# =====================================================

def find_existing_member(student_id):

    return Member.objects.filter(
        student_id_number__iexact=student_id
    ).first()


# =====================================================
# UPLOAD ANNUAL MEMBERSHIP EXCEL FILE
# =====================================================

@login_required
@groups_required("Administrator", "Treasurer", "President")
@require_POST
def upload_annual_membership_excel(request):

    uploaded_file = request.FILES.get("excel_file")

    if not uploaded_file:
        messages.error(
            request,
            "Please select an Excel file to upload."
        )
        return redirect("members")

    if not uploaded_file.name.lower().endswith(".xlsx"):
        messages.error(
            request,
            "Invalid file format. Please upload an .xlsx Excel file."
        )
        return redirect("members")

    if uploaded_file.size > 10 * 1024 * 1024:
        messages.error(
            request,
            "The uploaded file exceeds the 10 MB limit."
        )
        return redirect("members")

    try:
        workbook = load_workbook(
            uploaded_file,
            data_only=True,
            read_only=True
        )

    except Exception:
        messages.error(
            request,
            "The Excel file could not be opened. "
            "Please use the official SLC Excel template."
        )
        return redirect("members")

    worksheet = find_annual_membership_worksheet(workbook)

    if worksheet is None:
        workbook.close()

        messages.error(
            request,
            (
                f"The required worksheet '{SHEET_NAME}' was not found, "
                "and no worksheet containing the official SLC column "
                "headers was detected. Please download a fresh template "
                "and copy your data into it."
            )
        )
        return redirect("members")

    uploaded_headers = [
        clean_excel_value(cell.value)
        for cell in worksheet[1]
    ]

    if not headers_match(uploaded_headers):
        workbook.close()

        messages.error(
            request,
            "The Excel column headers do not match the official SLC template. "
            "Please download a fresh template and copy your data into it."
        )
        return redirect("members")

    successful_rows = []
    conflict_rows = []
    duplicate_rows = []
    invalid_rows = []

    seen_student_ids = set()

    for row_number, values in enumerate(
        worksheet.iter_rows(
            min_row=2,
            values_only=True
        ),
        start=2
    ):

        if not any(
            value is not None and str(value).strip()
            for value in values
        ):
            continue

        row_data = dict(
            zip(TEMPLATE_HEADERS, values)
        )

        cleaned = validate_membership_row(row_data)

        student_id = cleaned["student_id_number"]

        if cleaned["errors"]:
            invalid_rows.append({
                "row": row_number,
                "student_id": student_id or "Not provided",
                "errors": cleaned["errors"],
            })
            continue

        normalized_id = student_id.casefold()

        if normalized_id in seen_student_ids:
            duplicate_rows.append({
                "row": row_number,
                "student_id": student_id,
                "reason": (
                    "This Student ID Number already appeared "
                    "earlier in the uploaded Excel file."
                ),
            })
            continue

        seen_student_ids.add(normalized_id)

        try:
            with transaction.atomic():

                # -------------------------------------------------
                # STEP 1: CHECK WHETHER THE MEMBER ALREADY EXISTS
                # -------------------------------------------------

                member = find_existing_member(student_id)

                # -------------------------------------------------
                # STEP 2: CREATE MEMBER ONLY IF IT DOES NOT EXIST
                # -------------------------------------------------

                if member is None:

                    member = Member.objects.create(
                        student_id_number=student_id,
                        first_name=cleaned["first_name"],
                        middle_name=cleaned["middle_name"],
                        last_name=cleaned["last_name"],
                        gender=cleaned["gender"],
                        suffix=cleaned["suffix"],
                        contact_number=cleaned["contact_number"],
                        email=cleaned["email"],
                    )

                # IMPORTANT:
                # If the Member already exists, do not update
                # any of its personal information.

                # -------------------------------------------------
                # STEP 3: CHECK MEMBERSHIP FOR THIS SCHOOL YEAR
                # -------------------------------------------------

                existing_membership = AnnualMembership.objects.filter(
                    member=member,
                    school_year=cleaned["school_year"]
                ).first()

                if existing_membership:

                    conflict_rows.append({
                        "row": row_number,
                        "student_id": student_id,
                        "reason": (
                            "This student already has an Annual Membership "
                            f"for School Year {cleaned['school_year']}. "
                            "The existing membership and financial records "
                            "were preserved."
                        ),
                    })

                    continue

                # -------------------------------------------------
                # STEP 4: CREATE THE MISSING ANNUAL MEMBERSHIP
                # -------------------------------------------------

                membership = AnnualMembership(
                    member=member,
                    school_year=cleaned["school_year"],
                    program=cleaned["program"],
                    year_level=cleaned["year_level"],
                    block_section=cleaned["block_section"],
                    position=cleaned["position"],
                    enrollment_status=cleaned["enrollment_status"],
                    date_joined=cleaned["date_joined"],
                    date_stopped=cleaned["date_stopped"],
                )

                apply_membership_fee_snapshot(membership)

                membership.save()

                # -------------------------------------------------
                # STEP 5: SYNCHRONIZE ATTENDANCE
                # -------------------------------------------------

                attendance_count = sync_membership_attendance(
                    membership
                )

                apply_stop_cleanup(membership)

                successful_rows.append({
                    "row": row_number,
                    "student_id": student_id,
                    "student_name": (
                        f"{cleaned['last_name']}, "
                        f"{cleaned['first_name']}"
                    ),
                    "school_year": cleaned["school_year"],
                    "attendance_count": attendance_count,
                })

        except IntegrityError:

            # A duplicate may have been created by another request
            # between the initial check and the database save.

            existing_member = find_existing_member(student_id)

            if existing_member and AnnualMembership.objects.filter(
                member=existing_member,
                school_year=cleaned["school_year"]
            ).exists():

                conflict_rows.append({
                    "row": row_number,
                    "student_id": student_id,
                    "reason": (
                        "An Annual Membership for this student and "
                        "School Year already exists. Existing records "
                        "were preserved."
                    ),
                })

            else:
                invalid_rows.append({
                    "row": row_number,
                    "student_id": student_id,
                    "errors": [
                        "A database conflict occurred while saving this row."
                    ],
                })

        except (ValidationError, ValueError) as error:

            if isinstance(error, ValidationError):
                error_messages = error.messages
            else:
                error_messages = [str(error)]

            invalid_rows.append({
                "row": row_number,
                "student_id": student_id,
                "errors": error_messages,
            })

        except Exception:

            invalid_rows.append({
                "row": row_number,
                "student_id": student_id,
                "errors": [
                    "An unexpected error occurred while importing this row. "
                    "No partial student or membership record was retained."
                ],
            })

    workbook.close()

    total_processed = (
        len(successful_rows)
        + len(conflict_rows)
        + len(duplicate_rows)
        + len(invalid_rows)
    )

    context = {
        "successful_rows": successful_rows,
        "conflict_rows": conflict_rows,
        "duplicate_rows": duplicate_rows,
        "invalid_rows": invalid_rows,
        "successful_count": len(successful_rows),
        "conflict_count": len(conflict_rows),
        "duplicate_count": len(duplicate_rows),
        "invalid_count": len(invalid_rows),
        "total_processed": total_processed,
    }

    if successful_rows:
        messages.success(
            request,
            f"{len(successful_rows)} student(s) successfully enrolled."
        )

    return render(
        request,
        "membership_import_results.html",
        context
    )
