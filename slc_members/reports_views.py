
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import render
from django.utils import timezone

from .models import (
    AnnualMembership,
    AnnualMembershipPayment,
    AttendanceSession,
    AttendanceRecord,
    AttendanceFineCharge,
    AttendanceFinePayment,
    StudentContribution,
    EventContributionPayment,
)


ZERO = Decimal("0.00")


@login_required
def reports(request):
    """
    SLC Reports.

    Accessible to all authenticated user accounts.

    This view is read-only. It does not create, edit, or delete
    memberships, attendance records, obligations, or payments.
    """

    # =====================================================
    # SCHOOL YEAR FILTER
    # =====================================================

    school_year_options = [
        f"{year}-{year + 1}"
        for year in range(2021, 2052)
    ]

    current_year = timezone.localdate().year
    default_school_year = f"{current_year}-{current_year + 1}"

    selected_school_year = request.GET.get(
        "school_year",
        default_school_year
    ).strip()

    if selected_school_year not in school_year_options:
        selected_school_year = default_school_year

    # =====================================================
    # MEMBERSHIP REPORT
    # =====================================================

    memberships = list(
        AnnualMembership.objects.filter(
            school_year=selected_school_year
        )
        .select_related("member")
        .prefetch_related("membership_payments")
        .order_by(
            "member__last_name",
            "member__first_name"
        )
    )

    enrolled_memberships = [
        membership
        for membership in memberships
        if membership.enrollment_status == "ENROLLED"
    ]

    non_enrolled_memberships = [
        membership
        for membership in memberships
        if membership.enrollment_status == "NOT_ENROLLED"
    ]

    stopped_memberships = [
        membership
        for membership in memberships
        if membership.enrollment_status == "STOPPED"
    ]

    total_membership_fees = ZERO
    total_membership_collections = ZERO
    membership_balance = ZERO
    membership_review_count = 0

    for membership in memberships:

        membership.report_total_paid = sum(
            (
                payment.amount
                for payment in membership.membership_payments.all()
            ),
            ZERO
        )

        membership.report_balance = None
        membership.report_payment_status = "NOT_REQUIRED"

        if membership.membership_fee_required:

            if membership.membership_fee_amount is None:
                membership.report_payment_status = "REVIEW_REQUIRED"
                membership_review_count += 1

            else:
                membership.report_balance = (
                    membership.membership_fee_amount
                    - membership.report_total_paid
                )

                membership.report_payment_status = (
                    "UNPAID"
                    if membership.report_total_paid <= ZERO
                    else
                    "FULLY_PAID"
                    if membership.report_balance <= ZERO
                    else
                    "PARTIALLY_PAID"
                )

                total_membership_fees += membership.membership_fee_amount
                membership_balance += membership.report_balance

        total_membership_collections += membership.report_total_paid

    membership_payments = list(
        AnnualMembershipPayment.objects.filter(
            annual_membership__school_year=selected_school_year
        )
        .select_related(
            "annual_membership__member",
            "recorded_by"
        )
        .order_by("-payment_date", "-date_created")
    )

    # =====================================================
    # ATTENDANCE REPORT
    # =====================================================

    sessions = AttendanceSession.objects.filter(
        school_year=selected_school_year
    ).annotate(
        report_present_count=Count(
            "attendance_records",
            filter=Q(attendance_records__status="PRESENT"),
            distinct=True
        ),
        report_late_count=Count(
            "attendance_records",
            filter=Q(attendance_records__status="LATE"),
            distinct=True
        ),
        report_absent_count=Count(
            "attendance_records",
            filter=Q(attendance_records__status="ABSENT"),
            distinct=True
        ),
        report_incomplete_count=Count(
            "attendance_records",
            filter=Q(attendance_records__status="INCOMPLETE"),
            distinct=True
        ),
        report_record_count=Count(
            "attendance_records",
            distinct=True
        )
    ).order_by("-date", "-scheduled_start_time")

    attendance_summary = {
        "total_sessions": sessions.count(),
        "total_records": 0,
        "present_count": 0,
        "late_count": 0,
        "absent_count": 0,
        "incomplete_count": 0,
    }

    for session in sessions:
        attendance_summary["total_records"] += session.report_record_count
        attendance_summary["present_count"] += session.report_present_count
        attendance_summary["late_count"] += session.report_late_count
        attendance_summary["absent_count"] += session.report_absent_count
        attendance_summary["incomplete_count"] += session.report_incomplete_count

    attendance_records = list(
        AttendanceRecord.objects.filter(
            session__school_year=selected_school_year
        )
        .select_related(
            "session",
            "member"
        )
        .prefetch_related(
            "fine_charges"
        )
        .order_by(
            "-session__date",
            "member__last_name",
            "member__first_name"
        )
    )

    for record in attendance_records:
        record.report_fine_charges = list(record.fine_charges.all())

        record.report_fine_assessed = sum(
            (
                charge.payable_amount
                for charge in record.report_fine_charges
            ),
            ZERO
        )

    # =====================================================
    # ATTENDANCE FINE REPORT
    # =====================================================

    fine_charges = list(
        AttendanceFineCharge.objects.filter(
            attendance_record__session__school_year=selected_school_year
        )
        .select_related(
            "attendance_record__member",
            "attendance_record__session"
        )
        .prefetch_related(
            "payment_allocations"
        )
        .order_by(
            "-attendance_record__session__date",
            "attendance_record__member__last_name"
        )
    )

    total_fines_assessed = ZERO
    fine_balance = ZERO
    total_fines_for_refund = ZERO

    for charge in fine_charges:

        charge.report_total_paid = sum(
            (
                allocation.amount
                for allocation in charge.payment_allocations.all()
            ),
            ZERO
        )

        # A fine for a session on or after the student's Date Stopped is
        # not a payable; what was paid for it is tagged FOR REFUND.
        out_of_coverage = charge.is_out_of_coverage

        charge.report_balance = (
            ZERO
            if out_of_coverage
            else charge.amount - charge.report_total_paid
        )

        charge.report_payment_status = (
            ("FOR_REFUND" if charge.report_total_paid > ZERO else "NOT_PAYABLE")
            if out_of_coverage
            else
            "UNPAID"
            if charge.report_total_paid <= ZERO
            else
            "PAID"
            if charge.report_balance <= ZERO
            else
            "PARTIALLY_PAID"
        )

        total_fines_assessed += charge.payable_amount
        fine_balance += charge.report_balance

        if out_of_coverage:
            total_fines_for_refund += charge.report_total_paid

    attendance_fine_payments = list(
        AttendanceFinePayment.objects.filter(
            school_year=selected_school_year
        )
        .select_related(
            "member",
            "recorded_by"
        )
        .prefetch_related("allocations")
        .order_by("-payment_date", "-date_created")
    )

    total_fines_collected = sum(
        (
            payment.amount
            for payment in attendance_fine_payments
        ),
        ZERO
    )

    # =====================================================
    # CONTRIBUTION REPORT
    # =====================================================

    contributions = list(
        StudentContribution.objects.filter(
            Q(contribution_event__school_year=selected_school_year)
            | Q(contribution_request__school_year=selected_school_year)
        )
        .distinct()
        .select_related(
            "member",
            "contribution_event",
            "contribution_request"
        )
        .prefetch_related("contribution_payments")
        .order_by(
            "member__last_name",
            "member__first_name"
        )
    )

    total_contributions_assessed = ZERO
    total_contributions_collected = ZERO
    contribution_balance = ZERO
    total_contributions_for_refund = ZERO

    for contribution in contributions:

        contribution.report_title = contribution.title

        contribution.report_total_paid = sum(
            (
                payment.amount
                for payment in contribution.contribution_payments.all()
            ),
            ZERO
        )

        out_of_coverage = contribution.is_out_of_coverage

        contribution.report_balance = (
            ZERO
            if out_of_coverage
            else contribution.amount - contribution.report_total_paid
        )

        contribution.report_payment_status = (
            (
                "FOR_REFUND"
                if contribution.report_total_paid > ZERO
                else "NOT_PAYABLE"
            )
            if out_of_coverage
            else
            "UNPAID"
            if contribution.report_total_paid <= ZERO
            else
            "PAID"
            if contribution.report_balance <= ZERO
            else
            "PARTIALLY_PAID"
        )

        total_contributions_assessed += contribution.payable_amount
        total_contributions_collected += contribution.report_total_paid
        contribution_balance += contribution.report_balance

        if out_of_coverage:
            total_contributions_for_refund += contribution.report_total_paid

    contribution_payments = list(
        EventContributionPayment.objects.filter(
            Q(
                student_contribution__contribution_event__school_year=(
                    selected_school_year
                )
            )
            | Q(
                student_contribution__contribution_request__school_year=(
                    selected_school_year
                )
            )
        )
        .distinct()
        .select_related(
            "student_contribution__member",
            "student_contribution__contribution_event",
            "student_contribution__contribution_request",
            "recorded_by"
        )
        .order_by("-payment_date", "-date_created")
    )

    # =====================================================
    # CONSOLIDATED FINANCIAL SUMMARY
    # =====================================================

    total_collections = (
        total_membership_collections
        + total_fines_collected
        + total_contributions_collected
    )

    total_outstanding_balance = (
        membership_balance
        + fine_balance
        + contribution_balance
    )

    # =====================================================
    # ACTIVITIES AND EVENTS
    # =====================================================

    recent_sessions = sessions[:10]

    # =====================================================
    # PAGE CONTEXT
    # =====================================================

    context = {

        # SCHOOL YEAR
        "school_year_options": school_year_options,
        "selected_school_year": selected_school_year,

        # MEMBERSHIP SUMMARY
        "total_memberships": len(memberships),
        "enrolled_members": len(enrolled_memberships),
        "non_enrolled_members": len(non_enrolled_memberships),
        "stopped_members": len(stopped_memberships),
        "total_membership_fees": total_membership_fees,
        "total_membership_collections": total_membership_collections,
        "membership_balance": membership_balance,
        "membership_review_count": membership_review_count,

        # MEMBERSHIP DETAILS
        "memberships": memberships,
        "membership_payments": membership_payments,

        # ATTENDANCE SUMMARY
        "attendance_summary": attendance_summary,

        # ATTENDANCE DETAILS
        "sessions": sessions,
        "attendance_records": attendance_records,

        # ATTENDANCE FINES
        "fine_charges": fine_charges,
        "total_fines_assessed": total_fines_assessed,
        "total_fines_for_refund": total_fines_for_refund,
        "total_contributions_for_refund": total_contributions_for_refund,
        "total_for_refund": total_fines_for_refund + total_contributions_for_refund,
        "total_fines_collected": total_fines_collected,
        "fine_balance": fine_balance,
        "attendance_fine_payments": attendance_fine_payments,

        # CONTRIBUTIONS
        "contributions": contributions,
        "total_contributions_assessed": total_contributions_assessed,
        "total_contributions_collected": total_contributions_collected,
        "contribution_balance": contribution_balance,
        "contribution_payments": contribution_payments,

        # CONSOLIDATED FINANCIAL SUMMARY
        "total_collections": total_collections,
        "total_outstanding_balance": total_outstanding_balance,

        # ACTIVITIES AND EVENTS
        "recent_sessions": recent_sessions,
    }

    return render(
        request,
        "reports.html",
        context
    )
