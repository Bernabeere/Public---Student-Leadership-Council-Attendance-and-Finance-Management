"""
Builds the filterable Financial Report.

The report has two parts, always built from the same filters:

* summary  - one row per student: membership fee, attendance fines and
             event contributions (amount, paid, balance) plus totals;
* payments - every payment transaction (the money actually collected).

What is shown on screen, printed and downloaded therefore always agree.
"""

import re
from datetime import date
from decimal import Decimal

from django.db.models import Q

from .forms import AnnualMembershipForm
from .models import (
    AnnualMembership,
    AnnualMembershipPayment,
    AttendanceFineCharge,
    AttendanceFinePayment,
    AttendanceSession,
    ContributionEvent,
    ContributionEventRequest,
    EventContributionPayment,
    Member,
    StudentContribution,
)

ZERO = Decimal("0.00")

# Every academic year the system can be used for.
FIRST_START_YEAR = 2021
LAST_START_YEAR = 2051

SCHOOL_YEAR_CHOICES = [
    f"{year}-{year + 1}"
    for year in range(FIRST_START_YEAR, LAST_START_YEAR + 1)
]


def current_school_year(today=None):
    """The school year that starts in June and ends the next May."""

    today = today or date.today()
    start = today.year if today.month >= 6 else today.year - 1
    start = min(max(start, FIRST_START_YEAR), LAST_START_YEAR)

    return f"{start}-{start + 1}"


def natural_key(value):
    """Sort 'Block 2' before 'Block 10'."""

    return [
        int(part) if part.isdigit() else part.lower()
        for part in re.split(r"(\d+)", str(value))
    ]


COLLECTION_CHOICES = [
    ("", "All"),
    ("with_balance", "With outstanding balance"),
    ("unpaid", "Nothing paid yet"),
    ("partial", "Partially paid"),
    ("paid", "Fully paid"),
]


# =====================================================
# FILTERS
# =====================================================

def parse_date(value):
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def parse_filters(params):
    """Turn the request's query string into one clean dictionary."""

    submitted = "submitted" in params

    def flag(name):
        # Before the form is first submitted, everything is included.
        return (name in params) if submitted else True

    school_year = params.get("school_year", "").strip()

    if school_year not in SCHOOL_YEAR_CHOICES:
        # Default to the newest year that has records, otherwise to the
        # school year we are in now.
        latest = (
            AnnualMembership.objects
            .filter(school_year__in=SCHOOL_YEAR_CHOICES)
            .order_by("-school_year")
            .values_list("school_year", flat=True)
            .first()
        )
        school_year = latest or current_school_year()

    # One combined "Session / Activity" choice:
    #   session:<id>              an attendance session
    #   activity:request:<id>     an approved contribution proposal
    #   activity:event:<id>       a legacy contribution event
    session = params.get("session", "").strip()
    activity = params.get("activity", "").strip()
    item = params.get("item", "").strip()

    if item.startswith("session:"):
        session, activity = item.split(":", 1)[1], ""
    elif item.startswith("activity:"):
        session, activity = "", item.split(":", 1)[1]

    if session:
        item = f"session:{session}"
    elif activity:
        item = f"activity:{activity}"
    else:
        item = ""

    return {
        "school_year": school_year,
        "program": params.get("program", "").strip(),
        "year_level": params.get("year_level", "").strip(),
        "block_section": params.get("block_section", "").strip(),
        "gender": params.get("gender", "").strip(),
        "status": params.get("status", "").strip(),
        "item": item,
        "session": session,
        "activity": activity,
        "collection": params.get("collection", "").strip(),
        "include_membership": flag("include_membership"),
        "include_fines": flag("include_fines"),
        "include_contributions": flag("include_contributions"),
        "date_from": parse_date(params.get("date_from", "").strip()),
        "date_to": parse_date(params.get("date_to", "").strip()),
        "date_from_raw": params.get("date_from", "").strip(),
        "date_to_raw": params.get("date_to", "").strip(),
    }


def filter_options(filters):
    """Choices offered by the filter form (only values that exist)."""

    memberships = AnnualMembership.objects.all()
    school_year = filters["school_year"]

    def distinct(field, queryset=memberships):
        # order_by() clears the model's default sort order: it would be
        # added to the DISTINCT query and repeat the same value once for
        # every different student name.
        values = queryset.order_by().values_list(field, flat=True)

        return sorted(
            {value.strip() for value in values if value and value.strip()},
            key=natural_key,
        )

    # Blocs come from the membership records of the chosen academic year,
    # so only blocs that really exist are offered, in natural order.
    block_sections = distinct(
        "block_section",
        memberships.filter(school_year=school_year),
    )

    sessions = AttendanceSession.objects.filter(
        school_year=school_year
    ).order_by("-date", "title")

    activities = []

    for request in ContributionEventRequest.objects.filter(
        school_year=school_year,
        approval_status="APPROVED",
    ).order_by("title"):
        activities.append((f"request:{request.pk}", request.title))

    for event in ContributionEvent.objects.filter(
        school_year=school_year
    ).order_by("title"):
        activities.append(
            (f"event:{event.pk}", f"{event.title} (event)")
        )

    # One searchable list for the "Session / Activity" dropdown.
    items = [
        {
            "value": f"session:{session.pk}",
            "label": f"{session.title} · {session.date:%b %d, %Y}",
            "group": "Attendance Sessions",
        }
        for session in sessions
    ] + [
        {
            "value": f"activity:{value}",
            "label": label,
            "group": "Activities & Contributions",
        }
        for value, label in activities
    ]

    selected_item = next(
        (item for item in items if item["value"] == filters["item"]),
        None,
    )

    def complete_list(field, official_choices):
        """
        Every program / year level the system offers (in the order used by
        the membership forms), plus any other value found in the records.
        """

        official = [value for value, _label in official_choices if value]
        extras = [
            value for value in distinct(field) if value not in official
        ]

        return official + extras

    return {
        "school_years": SCHOOL_YEAR_CHOICES,
        "programs": complete_list(
            "program", AnnualMembershipForm.PROGRAM_CHOICES
        ),
        "year_levels": complete_list(
            "year_level", AnnualMembershipForm.YEAR_LEVEL_CHOICES
        ),
        "block_sections": block_sections,
        "items": items,
        "selected_item": selected_item,
        "genders": [
            value for value, label in Member.GENDER_CHOICES
        ],
        "statuses": AnnualMembership.ENROLLMENT_CHOICES,
        "sessions": sessions,
        "activities": activities,
        "collection_choices": COLLECTION_CHOICES,
    }


def describe_filters(filters, options):
    """Readable summary of the filters, used on print and downloads."""

    parts = [f"School Year: {filters['school_year'] or 'All'}"]

    for label, key in (
        ("Program", "program"),
        ("Year Level", "year_level"),
        ("Bloc", "block_section"),
        ("Gender", "gender"),
    ):
        if filters[key]:
            parts.append(f"{label}: {filters[key]}")

    if filters["status"]:
        parts.append(
            "Status: "
            + dict(AnnualMembership.ENROLLMENT_CHOICES).get(
                filters["status"], filters["status"]
            )
        )

    included = [
        label
        for label, key in (
            ("Membership Fee", "include_membership"),
            ("Attendance Fines", "include_fines"),
            ("Contributions", "include_contributions"),
        )
        if filters[key]
    ]
    parts.append("Includes: " + (", ".join(included) or "nothing"))

    if filters["session"]:
        session = AttendanceSession.objects.filter(
            pk=filters["session"]
        ).first()

        if session:
            parts.append(f"Session: {session.title} ({session.date:%b %d, %Y})")

    if filters["activity"]:
        label = dict(options["activities"]).get(filters["activity"])

        if label:
            parts.append(f"Activity: {label}")

    if filters["collection"]:
        parts.append(
            "Collection: "
            + dict(COLLECTION_CHOICES).get(filters["collection"], "")
        )

    if filters["date_from"]:
        parts.append(f"Payments from: {filters['date_from']:%b %d, %Y}")

    if filters["date_to"]:
        parts.append(f"Payments to: {filters['date_to']:%b %d, %Y}")

    return parts


# =====================================================
# SHARED QUERIES
# =====================================================

def filtered_memberships(filters):
    """Annual memberships that match the student-level filters."""

    memberships = AnnualMembership.objects.filter(
        school_year=filters["school_year"]
    ).select_related("member").prefetch_related("membership_payments")

    if filters["program"]:
        memberships = memberships.filter(program=filters["program"])

    if filters["year_level"]:
        memberships = memberships.filter(
            year_level=filters["year_level"]
        )

    if filters["block_section"]:
        memberships = memberships.filter(
            block_section=filters["block_section"]
        )

    if filters["gender"]:
        memberships = memberships.filter(
            member__gender=filters["gender"]
        )

    if filters["status"]:
        memberships = memberships.filter(
            enrollment_status=filters["status"]
        )

    return memberships.order_by(
        "member__last_name",
        "member__first_name",
        "member__student_id_number",
    )


def _fine_charges(filters, member_ids):
    charges = AttendanceFineCharge.objects.filter(
        attendance_record__member_id__in=member_ids,
        attendance_record__session__school_year=filters["school_year"],
    ).select_related(
        "attendance_record__session"
    ).prefetch_related("payment_allocations")

    if filters["session"]:
        charges = charges.filter(
            attendance_record__session_id=filters["session"]
        )

    return charges


def _contributions(filters, member_ids):
    school_year = filters["school_year"]

    contributions = StudentContribution.objects.filter(
        member_id__in=member_ids
    ).filter(
        Q(contribution_request__school_year=school_year)
        | Q(contribution_event__school_year=school_year)
    ).select_related(
        "contribution_request", "contribution_event"
    ).prefetch_related("contribution_payments")

    activity = filters["activity"]

    if activity.startswith("request:"):
        contributions = contributions.filter(
            contribution_request_id=activity.split(":", 1)[1]
        )
    elif activity.startswith("event:"):
        contributions = contributions.filter(
            contribution_event_id=activity.split(":", 1)[1]
        )

    return contributions


def _sum(items, attribute="amount"):
    return sum((getattr(item, attribute) for item in items), ZERO)


def _passes_collection(row, collection):
    amount, paid, balance = (
        row["total_amount"], row["total_paid"], row["total_balance"]
    )

    if collection == "with_balance":
        return balance > ZERO

    if collection == "unpaid":
        return amount > ZERO and paid <= ZERO

    if collection == "partial":
        return paid > ZERO and balance > ZERO

    if collection == "paid":
        return amount > ZERO and balance <= ZERO

    return True


# =====================================================
# SUMMARY VIEW (one row per student)
# =====================================================

SUMMARY_COLUMNS = [
    "Student ID", "Name", "Program", "Year Level", "Bloc", "Gender",
    "Status",
    "Membership Fee", "Membership Paid", "Membership Balance",
    "Fines", "Fines Paid", "Fines Balance",
    "Contributions", "Contributions Paid", "Contributions Balance",
    "Total Obligations", "Total Paid", "Total Balance",
    "For Refund",
]


def build_summary(filters):
    memberships = list(filtered_memberships(filters))
    member_ids = [m.member_id for m in memberships]

    membership_by_member = {m.member_id: m for m in memberships}

    # Each bucket is [amount owed, amount paid, paid for refund]. Items
    # dated on or after a STOPPED student's Date Stopped are not owed; what
    # was already paid for them is "for refund".
    fines_by_member = {}
    for charge in _fine_charges(filters, member_ids):
        member_id = charge.attendance_record.member_id
        bucket = fines_by_member.setdefault(member_id, [ZERO, ZERO, ZERO])
        paid = _sum(charge.payment_allocations.all())

        if membership_by_member[member_id].is_outside_coverage_on(
            charge.attendance_record.session.date
        ):
            bucket[2] += paid
        else:
            bucket[0] += charge.amount
            bucket[1] += paid

    contributions_by_member = {}
    for contribution in _contributions(filters, member_ids):
        bucket = contributions_by_member.setdefault(
            contribution.member_id, [ZERO, ZERO, ZERO]
        )
        paid = _sum(contribution.contribution_payments.all())
        day = contribution.obligation_date

        if (
            day is not None
            and membership_by_member[contribution.member_id]
            .is_outside_coverage_on(day)
        ):
            bucket[2] += paid
        else:
            bucket[0] += contribution.amount
            bucket[1] += paid

    rows = []

    for membership in memberships:

        member = membership.member

        fee = fee_paid = ZERO
        if (
            filters["include_membership"]
            and membership.membership_fee_required
            and membership.membership_fee_amount is not None
        ):
            fee = membership.membership_fee_amount
            fee_paid = _sum(membership.membership_payments.all())

        fine = fine_paid = fine_refund = ZERO
        if filters["include_fines"]:
            fine, fine_paid, fine_refund = fines_by_member.get(
                member.pk, [ZERO, ZERO, ZERO]
            )

        contribution = contribution_paid = contribution_refund = ZERO
        if filters["include_contributions"]:
            (
                contribution, contribution_paid, contribution_refund
            ) = contributions_by_member.get(
                member.pk, [ZERO, ZERO, ZERO]
            )

        total_amount = fee + fine + contribution
        total_paid = fee_paid + fine_paid + contribution_paid

        row = {
            "student_id": member.student_id_number,
            "name": (
                f"{member.last_name}, {member.first_name}"
                + (f" {member.middle_name}" if member.middle_name else "")
                + (f" {member.suffix}" if member.suffix else "")
            ),
            "program": membership.program,
            "year_level": membership.year_level,
            "block_section": membership.block_section or "—",
            "gender": member.gender,
            "status": membership.get_enrollment_status_display(),
            "is_stopped": membership.enrollment_status == "STOPPED",
            "date_stopped": membership.date_stopped,
            "fee": fee,
            "fee_paid": fee_paid,
            "fee_balance": fee - fee_paid,
            "fine": fine,
            "fine_paid": fine_paid,
            "fine_balance": fine - fine_paid,
            "contribution": contribution,
            "contribution_paid": contribution_paid,
            "contribution_balance": contribution - contribution_paid,
            "total_amount": total_amount,
            "total_paid": total_paid,
            "total_balance": total_amount - total_paid,
            "refund": fine_refund + contribution_refund,
        }

        narrowed = bool(filters["session"] or filters["activity"])

        # Students with no charges are listed, unless the report is
        # narrowed to one session / activity or to a collection status.
        if total_amount <= ZERO and (narrowed or filters["collection"]):
            continue

        if not _passes_collection(row, filters["collection"]):
            continue

        rows.append(row)

    totals = {
        key: sum((row[key] for row in rows), ZERO)
        for key in (
            "fee", "fee_paid", "fee_balance",
            "fine", "fine_paid", "fine_balance",
            "contribution", "contribution_paid", "contribution_balance",
            "total_amount", "total_paid", "total_balance", "refund",
        )
    }

    return {"rows": rows, "totals": totals}


def summary_table(report):
    """The summary as plain lists (for Excel and CSV downloads)."""

    table = []

    for row in report["rows"]:
        status = row["status"]
        if row["is_stopped"] and row["date_stopped"]:
            status = f"Stopped ({row['date_stopped']:%Y-%m-%d})"

        table.append([
            row["student_id"], row["name"], row["program"],
            row["year_level"], row["block_section"], row["gender"],
            status,
            row["fee"], row["fee_paid"], row["fee_balance"],
            row["fine"], row["fine_paid"], row["fine_balance"],
            row["contribution"], row["contribution_paid"],
            row["contribution_balance"],
            row["total_amount"], row["total_paid"], row["total_balance"],
            row["refund"],
        ])

    totals = report["totals"]
    footer = [
        "", "TOTAL", "", "", "", "", "",
        totals["fee"], totals["fee_paid"], totals["fee_balance"],
        totals["fine"], totals["fine_paid"], totals["fine_balance"],
        totals["contribution"], totals["contribution_paid"],
        totals["contribution_balance"],
        totals["total_amount"], totals["total_paid"],
        totals["total_balance"], totals["refund"],
    ]

    return SUMMARY_COLUMNS, table, footer


# =====================================================
# PAYMENTS VIEW (money collected)
# =====================================================

PAYMENT_COLUMNS = [
    "Date", "Receipt No.", "Student ID", "Name", "Program",
    "Year Level", "Bloc", "Type", "Description", "Method", "Amount",
    "Remarks",
]


def build_payments(filters):
    memberships = list(filtered_memberships(filters))
    by_member = {m.member_id: m for m in memberships}
    member_ids = list(by_member)

    date_from, date_to = filters["date_from"], filters["date_to"]

    def in_range(day):
        return (
            (not date_from or day >= date_from)
            and (not date_to or day <= date_to)
        )

    rows = []

    def add(
        payment_date, receipt, member_id, kind, description, method, amount,
        refund=ZERO,
    ):
        membership = by_member.get(member_id)

        if membership is None or not in_range(payment_date):
            return

        member = membership.member

        rows.append({
            "date": payment_date,
            "receipt": receipt or "",
            "student_id": member.student_id_number,
            "name": f"{member.last_name}, {member.first_name}",
            "program": membership.program,
            "year_level": membership.year_level,
            "block_section": membership.block_section or "—",
            "type": kind,
            "description": description,
            "method": method,
            "amount": amount,
            "refund": refund,
        })

    # ---- membership fee payments ----
    if filters["include_membership"]:
        for payment in AnnualMembershipPayment.objects.filter(
            annual_membership__in=memberships
        ):
            add(
                payment.payment_date, payment.receipt_number,
                payment.annual_membership.member_id,
                "Membership Fee",
                f"Annual Membership Fee ({filters['school_year']})",
                payment.get_payment_method_display(), payment.amount,
            )

    # ---- attendance fine payments ----
    if filters["include_fines"]:
        payments = AttendanceFinePayment.objects.filter(
            member_id__in=member_ids,
            school_year=filters["school_year"],
        ).prefetch_related(
            "allocations__fine_charge__attendance_record__session"
        )

        for payment in payments:
            allocations = list(payment.allocations.all())

            if filters["session"]:
                allocations = [
                    a for a in allocations
                    if str(
                        a.fine_charge.attendance_record.session_id
                    ) == filters["session"]
                ]

                if not allocations:
                    continue

                amount = _sum(allocations)
            else:
                amount = payment.amount

            description = ", ".join(
                f"{a.fine_charge.attendance_record.session.title} - "
                f"{a.fine_charge.get_fine_type_display()}"
                for a in allocations
            ) or "Attendance fine payment"

            # The part paid for sessions on or after the student's Date
            # Stopped is tagged FOR REFUND.
            membership = by_member.get(payment.member_id)
            refund = (
                _sum(
                    a for a in allocations
                    if membership is not None
                    and membership.is_outside_coverage_on(
                        a.fine_charge.attendance_record.session.date
                    )
                )
                if membership is not None
                else ZERO
            )

            add(
                payment.payment_date, payment.receipt_number,
                payment.member_id, "Attendance Fine", description,
                payment.get_payment_method_display(), amount,
                refund=refund,
            )

    # ---- contribution payments ----
    if filters["include_contributions"]:
        payments = EventContributionPayment.objects.filter(
            student_contribution__in=_contributions(filters, member_ids)
        ).select_related("student_contribution")

        for payment in payments:
            contribution = payment.student_contribution
            membership = by_member.get(contribution.member_id)
            day = contribution.obligation_date

            refund = (
                payment.amount
                if (
                    membership is not None
                    and day is not None
                    and membership.is_outside_coverage_on(day)
                )
                else ZERO
            )

            add(
                payment.payment_date, payment.receipt_number,
                contribution.member_id,
                "Contribution", payment.contribution_title,
                payment.get_payment_method_display(), payment.amount,
                refund=refund,
            )

    rows.sort(key=lambda row: (row["date"], row["receipt"]), reverse=True)

    totals = {
        "all": sum((row["amount"] for row in rows), ZERO),
        "refund": sum((row["refund"] for row in rows), ZERO),
    }

    for key, kind in (
        ("membership", "Membership Fee"),
        ("fines", "Attendance Fine"),
        ("contributions", "Contribution"),
    ):
        totals[key] = sum(
            (r["amount"] for r in rows if r["type"] == kind), ZERO
        )

    return {"rows": rows, "totals": totals}


def payments_table(report):
    table = [
        [
            row["date"].strftime("%Y-%m-%d"), row["receipt"],
            row["student_id"], row["name"], row["program"],
            row["year_level"], row["block_section"], row["type"],
            row["description"], row["method"], row["amount"],
            f"FOR REFUND ({row['refund']:.2f})" if row["refund"] else "",
        ]
        for row in report["rows"]
    ]

    footer = [
        "", "", "", "TOTAL COLLECTED", "", "", "", "", "", "",
        report["totals"]["all"],
        (
            f"For refund: {report['totals']['refund']:.2f}"
            if report["totals"]["refund"] else ""
        ),
    ]

    return PAYMENT_COLUMNS, table, footer


def build_report(filters):
    """Both parts of the report, built from the same filters."""

    return {
        "summary": build_summary(filters),
        "payments": build_payments(filters),
    }
