
from django.contrib.auth.decorators import login_required
from django.contrib.contenttypes.models import ContentType
from django.shortcuts import render

from slc_authentication.permissions import groups_required

from .models import (
    AnnualMembershipPayment,
    AttendanceFinePayment,
    EventContributionPayment,
    PaymentAuditLog,
)


@login_required
@groups_required("Treasurer", "Administrator")
def all_payment_audit_history(request):
    """
    Display the combined audit history of all payment types.

    Includes:
    - Annual Membership Payments
    - Attendance Fine Payments
    - Event Contribution Payments
    """

    payment_models = [
        {
            "model": AnnualMembershipPayment,
            "label": "Annual Membership",
        },
        {
            "model": AttendanceFinePayment,
            "label": "Attendance Fine",
        },
        {
            "model": EventContributionPayment,
            "label": "Event Contribution",
        },
    ]

    content_types = ContentType.objects.get_for_models(
        AnnualMembershipPayment,
        AttendanceFinePayment,
        EventContributionPayment,
    )

    content_type_ids = [
        content_type.pk
        for content_type in content_types.values()
    ]

    audit_logs = (
        PaymentAuditLog.objects.filter(
            content_type_id__in=content_type_ids,
        )
        .select_related(
            "performed_by",
            "content_type",
        )
        .order_by(
            "-date_performed",
        )
    )

    audit_entries = []

    for audit_log in audit_logs:

        payment = audit_log.payment

        if payment is None:
            continue

        student = None
        school_year = ""
        payment_type = "Payment"
        description = ""

        if isinstance(payment, AnnualMembershipPayment):

            payment_type = "Annual Membership"

            membership = payment.annual_membership
            student = membership.member
            school_year = membership.school_year

            description = (
                f"Annual Membership Fee ({school_year})"
            )

        elif isinstance(payment, AttendanceFinePayment):

            payment_type = "Attendance Fine"

            student = payment.member
            school_year = payment.school_year

            description = "Attendance fine payment"

            allocations = payment.allocations.select_related(
                "fine_charge",
                "fine_charge__attendance_record",
                "fine_charge__attendance_record__session",
            ).all()

            applied_to = []

            for allocation in allocations:

                session = (
                    allocation.fine_charge
                    .attendance_record.session
                )

                fine_type = (
                    allocation.fine_charge.get_fine_type_display()
                )

                applied_to.append(
                    f"{session.title} - {fine_type}"
                )

            if applied_to:
                description = ", ".join(applied_to)

        elif isinstance(payment, EventContributionPayment):

            payment_type = "Event Contribution"

            contribution = payment.student_contribution
            student = contribution.member
            school_year = contribution.school_year

            description = contribution.title

        if student:

            student_name = (
                f"{student.last_name}, "
                f"{student.first_name}"
            )

            if getattr(student, "middle_name", ""):
                student_name += (
                    f" {student.middle_name}"
                )

        else:
            student_name = "Student information unavailable"

        audit_entries.append({
            "audit_log": audit_log,
            "payment": payment,
            "student": student,
            "student_name": student_name,
            "payment_type": payment_type,
            "school_year": school_year,
            "description": description,
            "receipt_number": payment.receipt_number or "",
            "amount": payment.amount,
            "payment_status": payment.status,
            "performed_by": audit_log.performed_by,
            "action": audit_log.action,
            "date_performed": audit_log.date_performed,
            "reason": audit_log.reason,
            "old_values": audit_log.old_values,
            "new_values": audit_log.new_values,
        })

    context = {
        "page_title": "Payment Audit History",
        "audit_entries": audit_entries,
        "total_audit_entries": len(audit_entries),
    }

    return render(
        request,
        "payment_audit_history.html",
        context,
    )
