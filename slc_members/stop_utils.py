"""
Helpers for students whose enrollment status is STOPPED.

A stopped student has a Date Stopped: the first day they were no longer
in school. Attendance sessions, fines, activities and contributions from
that date onward must not become part of the student's payables.
"""

from django.db.models import Q
from django.utils import timezone

from .models import (
    AnnualMembership,
    AttendanceRecord,
    StudentContribution,
)


def local_date(value):
    """Convert a stored date-time to the local calendar date."""

    if value is None:
        return None

    return timezone.localtime(value).date()


def memberships_in_school(school_year, on_date):
    """
    Annual memberships of a school year whose student is expected to be
    in school (and chargeable) on on_date.
    """

    memberships = AnnualMembership.objects.filter(
        school_year=school_year,
        enrollment_status__in=["ENROLLED", "STOPPED"],
    ).select_related("member")

    return [
        membership
        for membership in memberships
        if membership.is_in_school_on(on_date)
    ]


def contribution_date(contribution):
    """
    The date a contribution became payable: when the adviser approved the
    proposal (or when a legacy event obligation was created).
    """

    if contribution.contribution_request_id:
        request = contribution.contribution_request

        return local_date(request.date_reviewed or request.date_requested)

    return local_date(contribution.date_created)


def apply_stop_cleanup(membership):
    """
    Remove, from a STOPPED student's payables, everything dated on or
    after the Date Stopped that has not yet been acted on:

    - attendance records (and their unpaid fines) of sessions on or after
      the Date Stopped that were never scanned;
    - contribution obligations approved on or after the Date Stopped that
      have no payments.

    Anything with a scan or a recorded payment is kept so financial
    history is never destroyed; it is counted so the user can review it.
    """

    summary = {
        "attendance_removed": 0,
        "attendance_kept": 0,
        "contributions_removed": 0,
        "contributions_kept": 0,
    }

    if (
        membership.enrollment_status != "STOPPED"
        or membership.date_stopped is None
    ):
        return summary

    stopped_on = membership.date_stopped
    member = membership.member

    # ---------- attendance records and fines ----------

    records = AttendanceRecord.objects.filter(
        member=member,
        session__school_year=membership.school_year,
        session__date__gte=stopped_on,
    ).prefetch_related("fine_charges")

    for record in records:

        charges = list(record.fine_charges.all())

        has_payment = any(
            charge.total_paid > 0 for charge in charges
        )

        was_scanned = bool(record.time_in or record.time_out)

        if has_payment or was_scanned:
            summary["attendance_kept"] += 1
            continue

        for charge in charges:
            charge.delete()

        record.delete()
        summary["attendance_removed"] += 1

    # ---------- contribution obligations ----------

    contributions = StudentContribution.objects.filter(
        member=member
    ).filter(
        Q(contribution_request__school_year=membership.school_year)
        | Q(contribution_event__school_year=membership.school_year)
    ).select_related("contribution_request", "contribution_event")

    for contribution in contributions:

        payable_date = contribution_date(contribution)

        if payable_date is None or payable_date < stopped_on:
            continue

        if contribution.total_paid > 0:
            summary["contributions_kept"] += 1
            continue

        contribution.delete()
        summary["contributions_removed"] += 1

    return summary


def describe_cleanup(summary):
    """Human-friendly message for the result of apply_stop_cleanup."""

    removed = (
        summary["attendance_removed"]
        + summary["contributions_removed"]
    )

    kept = (
        summary["attendance_kept"]
        + summary["contributions_kept"]
    )

    parts = []

    if removed:
        parts.append(
            f"{summary['attendance_removed']} attendance record(s) and "
            f"{summary['contributions_removed']} contribution(s) dated on "
            "or after the Date Stopped were removed from this student's "
            "payables."
        )

    if kept:
        parts.append(
            f"{kept} item(s) were kept because they already have a scan "
            "or a recorded payment. They are no longer payable, and any "
            "payment already made for them is tagged FOR REFUND in the "
            "Student Financial Report."
        )

    return " ".join(parts)
