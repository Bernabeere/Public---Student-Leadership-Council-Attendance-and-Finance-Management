
from decimal import Decimal
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Q, Sum
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_sameorigin

from slc_authentication.permissions import (
    group_required,
    groups_required,
)

from .stop_utils import memberships_in_school
from .models import (
    Member,
    AnnualMembership,
    AnnualMembershipPayment,
    AttendanceFineCharge,
    AttendanceFinePayment,
    AttendanceFinePaymentAllocation,
    ContributionEvent,
    ContributionEventRequest,
    StudentContribution,
    EventContributionPayment,
    PaymentAuditLog,
)

from .forms import (
    AnnualMembershipPaymentForm,
    AttendanceFinePaymentForm,
    ContributionEventRequestForm,
    EventContributionPaymentForm,
    AnnualMembershipPaymentEditForm,
    AttendanceFinePaymentEditForm,
    EventContributionPaymentEditForm,
    PaymentVoidForm,
)


# =====================================================
# PAYMENT AUDIT HELPERS
# =====================================================

def payment_snapshot(payment):
    """
    Return important payment fields in a JSON-compatible format.
    """

    return {
        "receipt_number": payment.receipt_number or "",
        "payment_date": (
            payment.payment_date.isoformat()
            if payment.payment_date else ""
        ),
        "amount": str(payment.amount),
        "payment_method": payment.payment_method,
        "reference_number": payment.reference_number or "",
        "remarks": payment.remarks or "",
        "status": payment.status,
    }


def create_payment_audit_log(
    payment,
    action,
    user,
    reason="",
    old_values=None,
    new_values=None,
):
    """
    Create an audit entry for a payment action.
    """

    content_type = ContentType.objects.get_for_model(payment)

    return PaymentAuditLog.objects.create(
        content_type=content_type,
        object_id=payment.pk,
        action=action,
        performed_by=user,
        reason=reason,
        old_values=old_values or {},
        new_values=new_values or {},
    )


def payment_report_redirect(payment):
    """
    Return the student financial report for the payment's student.
    """

    if isinstance(payment, AnnualMembershipPayment):

        student_id = payment.annual_membership.member_id
        school_year = payment.annual_membership.school_year

    elif isinstance(payment, AttendanceFinePayment):

        student_id = payment.member_id
        school_year = payment.school_year

    elif isinstance(payment, EventContributionPayment):

        student_id = payment.student_contribution.member_id
        school_year = payment.student_contribution.school_year

    else:
        return redirect(reverse("student_financial_report"))

    params = {
        "student_id": student_id,
        "school_year": school_year,
    }

    return redirect(
        f"{reverse('student_financial_report')}?{urlencode(params)}"
    )


def edit_payment_view(
    request,
    payment_model,
    payment_form,
    payment_id,
    page_title,
):
    """
    Shared edit workflow for all three payment types.

    Only active payments can be edited.
    """

    if request.method == "POST":

        with transaction.atomic():

            payment = get_object_or_404(
                payment_model.objects.select_for_update(),
                pk=payment_id,
            )

            if payment.status == "VOIDED":
                messages.error(
                    request,
                    "A voided payment cannot be edited.",
                )
                return payment_report_redirect(payment)

            old_values = payment_snapshot(payment)

            form = payment_form(
                request.POST,
                instance=payment,
            )

            if form.is_valid():

                if isinstance(payment, AttendanceFinePayment):

                    allocated_amount = payment.allocations.aggregate(
                        total=Sum("amount")
                    )["total"] or Decimal("0.00")

                    new_amount = form.cleaned_data["amount"]

                    if new_amount < allocated_amount:
                        messages.error(
                            request,
                            (
                                "The revised payment amount cannot be lower "
                                "than the amount already allocated to "
                                "attendance fines. Existing allocations "
                                f"total ₱{allocated_amount:,.2f}."
                            ),
                        )
                        return payment_report_redirect(payment)

                edited_payment = form.save(commit=False)

                edited_payment.last_edited_by = request.user
                edited_payment.last_edited_at = timezone.now()
                edited_payment.last_edit_reason = (
                    form.cleaned_data["edit_reason"]
                )

                edited_payment.save()

                new_values = payment_snapshot(edited_payment)

                create_payment_audit_log(
                    payment=edited_payment,
                    action="EDITED",
                    user=request.user,
                    reason=form.cleaned_data["edit_reason"],
                    old_values=old_values,
                    new_values=new_values,
                )

                messages.success(
                    request,
                    (
                        f"Payment {edited_payment.receipt_number} "
                        "was updated successfully. The changes were "
                        "recorded in the payment audit trail."
                    ),
                )

                return payment_report_redirect(edited_payment)

            messages.error(
                request,
                "Please correct the errors in the payment form.",
            )

    else:

        payment = get_object_or_404(
            payment_model,
            pk=payment_id,
        )

        if payment.status == "VOIDED":
            messages.error(
                request,
                "A voided payment cannot be edited.",
            )
            return payment_report_redirect(payment)

        form = payment_form(instance=payment)

    return render(
        request,
        "payment_edit_form.html",
        {
            "form": form,
            "payment": payment,
            "page_title": page_title,
        },
    )


def void_payment_view(
    request,
    payment_model,
    payment_id,
    page_title,
):
    """
    Shared void workflow for all three payment types.

    Voiding does not delete the payment or its receipt number.
    """

    if request.method == "POST":

        with transaction.atomic():

            payment = get_object_or_404(
                payment_model.objects.select_for_update(),
                pk=payment_id,
            )

            if payment.status == "VOIDED":
                messages.error(
                    request,
                    "This payment has already been voided.",
                )
                return payment_report_redirect(payment)

            form = PaymentVoidForm(request.POST)

            if form.is_valid():

                old_values = payment_snapshot(payment)

                payment.status = "VOIDED"
                payment.voided_by = request.user
                payment.voided_at = timezone.now()
                payment.void_reason = form.cleaned_data["void_reason"]

                payment.save()

                new_values = payment_snapshot(payment)

                create_payment_audit_log(
                    payment=payment,
                    action="VOIDED",
                    user=request.user,
                    reason=payment.void_reason,
                    old_values=old_values,
                    new_values=new_values,
                )

                messages.success(
                    request,
                    (
                        f"Payment {payment.receipt_number} was voided. "
                        "The payment and its receipt number were retained "
                        "for audit purposes."
                    ),
                )

                return payment_report_redirect(payment)

            messages.error(
                request,
                "Please provide a valid reason for voiding this payment.",
            )

    else:

        payment = get_object_or_404(
            payment_model,
            pk=payment_id,
        )

        if payment.status == "VOIDED":
            messages.error(
                request,
                "This payment has already been voided.",
            )
            return payment_report_redirect(payment)

        form = PaymentVoidForm()

    return render(
        request,
        "payment_void_form.html",
        {
            "form": form,
            "payment": payment,
            "page_title": page_title,
        },
    )


def payment_audit_history_view(
    request,
    payment_model,
    payment_id,
    page_title,
):
    """
    Display the audit history of one payment.
    """

    payment = get_object_or_404(
        payment_model,
        pk=payment_id,
    )

    content_type = ContentType.objects.get_for_model(payment)

    audit_logs = PaymentAuditLog.objects.filter(
        content_type=content_type,
        object_id=payment.pk,
    ).select_related(
        "performed_by",
    ).order_by(
        "-date_performed",
    )

    return render(
        request,
        "payment_audit_history.html",
        {
            "payment": payment,
            "audit_logs": audit_logs,
            "page_title": page_title,
        },
    )


def reprint_payment_receipt(
    request,
    payment_model,
    payment_id,
    receipt_view_name,
):
    """
    Record a deliberate receipt reprint action.

    The POST response redirects to the receipt page in the hidden
    same-origin iframe. The audit log records the reprint without
    displaying a success message on the main financial report.
    """

    if request.method != "POST":
        messages.error(
            request,
            "Please use the Reprint Receipt button.",
        )
        return redirect(reverse("student_financial_report"))

    with transaction.atomic():

        payment = get_object_or_404(
            payment_model.objects.select_for_update(),
            pk=payment_id,
        )

        create_payment_audit_log(
            payment=payment,
            action="REPRINTED",
            user=request.user,
            reason="Receipt reprinted.",
            old_values={},
            new_values={
                "receipt_number": payment.receipt_number or "",
                "status": payment.status,
            },
        )

    receipt_url = reverse(
        receipt_view_name,
        args=[payment.pk],
    )

    return redirect(f"{receipt_url}?reprint=1")


# =====================================================
# TREASURER / ADMINISTRATOR - STUDENT FINANCIAL REPORT
# =====================================================

@login_required
@groups_required("Treasurer", "Administrator")
def student_financial_report(request):

    student_id = request.GET.get("student_id", "").strip()
    school_year = request.GET.get("school_year", "").strip()

    students = Member.objects.all().order_by(
        "last_name",
        "first_name",
    )

    student = None

    memberships = AnnualMembership.objects.none()
    membership_payments = AnnualMembershipPayment.objects.none()
    fine_charges = AttendanceFineCharge.objects.none()
    fine_payments = AttendanceFinePayment.objects.none()
    student_contributions = StudentContribution.objects.none()
    event_contribution_payments = EventContributionPayment.objects.none()

    total_membership_fees = Decimal("0.00")
    total_membership_paid = Decimal("0.00")
    total_membership_balance = Decimal("0.00")

    total_attendance_fines = Decimal("0.00")
    total_fines_paid = Decimal("0.00")
    total_fines_balance = Decimal("0.00")

    total_event_contributions = Decimal("0.00")
    total_event_contributions_paid = Decimal("0.00")
    total_event_contributions_balance = Decimal("0.00")

    total_obligations = Decimal("0.00")
    total_paid = Decimal("0.00")
    overall_balance = Decimal("0.00")

    total_for_refund = Decimal("0.00")
    review_required_count = 0

    if student_id:

        student = get_object_or_404(
            Member,
            id=student_id,
        )

        memberships = AnnualMembership.objects.filter(
            member=student,
        ).select_related(
            "fee_settings",
        ).prefetch_related(
            "membership_payments",
        ).order_by(
            "-school_year",
        )

        if school_year:
            memberships = memberships.filter(
                school_year=school_year,
            )

        membership_payments = AnnualMembershipPayment.objects.filter(
            annual_membership__member=student,
        ).select_related(
            "annual_membership",
            "recorded_by",
            "last_edited_by",
            "voided_by",
        ).order_by(
            "-payment_date",
            "-date_created",
        )

        if school_year:
            membership_payments = membership_payments.filter(
                annual_membership__school_year=school_year,
            )

        for membership in memberships:

            if not membership.membership_fee_required:
                continue

            if membership.membership_fee_amount is None:
                review_required_count += 1
                continue

            total_membership_fees += membership.membership_fee_amount
            total_membership_paid += membership.total_membership_fee_paid
            total_membership_balance += membership.membership_fee_balance

        fine_charges = AttendanceFineCharge.objects.filter(
            attendance_record__member=student,
        ).select_related(
            "attendance_record",
            "attendance_record__session",
        ).prefetch_related(
            "payment_allocations",
        ).order_by(
            "-attendance_record__session__date",
            "-date_assessed",
        )

        if school_year:
            fine_charges = fine_charges.filter(
                attendance_record__session__school_year=school_year,
            )

        for fine in fine_charges:
            total_attendance_fines += fine.payable_amount
            total_fines_paid += fine.credited_paid
            total_fines_balance += fine.balance
            total_for_refund += fine.refund_amount

        fine_payments = AttendanceFinePayment.objects.filter(
            member=student,
        ).select_related(
            "member",
            "recorded_by",
            "last_edited_by",
            "voided_by",
        ).prefetch_related(
            "allocations",
            "allocations__fine_charge",
            "allocations__fine_charge__attendance_record",
            "allocations__fine_charge__attendance_record__session",
        ).order_by(
            "-payment_date",
            "-date_created",
        )

        if school_year:
            fine_payments = fine_payments.filter(
                school_year=school_year,
            )

        student_contributions = StudentContribution.objects.filter(
            member=student,
        ).select_related(
            "contribution_event",
            "contribution_request",
        ).prefetch_related(
            "contribution_payments",
            "contribution_payments__recorded_by",
        ).order_by(
            "-contribution_request__school_year",
            "-contribution_event__school_year",
            "contribution_request__title",
            "contribution_event__title",
        )

        if school_year:
            student_contributions = student_contributions.filter(
                Q(contribution_request__school_year=school_year)
                | Q(contribution_event__school_year=school_year),
            )

        for contribution in student_contributions:
            total_event_contributions += contribution.payable_amount
            total_event_contributions_paid += contribution.credited_paid
            total_event_contributions_balance += contribution.balance
            total_for_refund += contribution.refund_amount

        event_contribution_payments = EventContributionPayment.objects.filter(
            student_contribution__member=student,
        ).select_related(
            "student_contribution",
            "student_contribution__member",
            "student_contribution__contribution_event",
            "student_contribution__contribution_request",
            "recorded_by",
            "last_edited_by",
            "voided_by",
        ).order_by(
            "-payment_date",
            "-date_created",
        )

        if school_year:
            event_contribution_payments = event_contribution_payments.filter(
                Q(student_contribution__contribution_request__school_year=school_year)
                | Q(student_contribution__contribution_event__school_year=school_year),
            )

        total_obligations = (
            total_membership_fees
            + total_attendance_fines
            + total_event_contributions
        )

        total_paid = (
            total_membership_paid
            + total_fines_paid
            + total_event_contributions_paid
        )

        overall_balance = (
            total_membership_balance
            + total_fines_balance
            + total_event_contributions_balance
        )

    membership_years = set(
        AnnualMembership.objects.values_list(
            "school_year",
            flat=True,
        ).distinct()
    )

    fine_years = set(
        AttendanceFineCharge.objects.values_list(
            "attendance_record__session__school_year",
            flat=True,
        ).distinct()
    )

    legacy_contribution_years = set(
        ContributionEvent.objects.values_list(
            "school_year",
            flat=True,
        ).distinct()
    )

    proposal_contribution_years = set(
        ContributionEventRequest.objects.filter(
            approval_status="APPROVED",
        ).values_list(
            "school_year",
            flat=True,
        ).distinct()
    )

    school_years = sorted(
        membership_years
        | fine_years
        | legacy_contribution_years
        | proposal_contribution_years,
        reverse=True,
    )

    membership_payment_form = AnnualMembershipPaymentForm()
    fine_payment_form = AttendanceFinePaymentForm()
    event_contribution_payment_form = EventContributionPaymentForm()

    payment_transactions = []

    for payment in membership_payments:

        payment_transactions.append({
            "date": payment.payment_date,
            "created": payment.date_created,
            "type": "Membership Fee",
            "description": (
                f"Annual Membership Fee ({payment.school_year})"
            ),
            "receipt": payment.receipt_number,
            "method": payment.get_payment_method_display(),
            "amount": payment.amount,
            "refund": Decimal("0.00"),
            "status": payment.status,
        })

    for payment in fine_payments:

        applied_to = ", ".join(
            (
                f"{allocation.fine_charge.attendance_record.session.title} - "
                f"{allocation.fine_charge.get_fine_type_display()}"
            )
            for allocation in payment.allocations.all()
        )

        payment_transactions.append({
            "date": payment.payment_date,
            "created": payment.date_created,
            "type": "Attendance Fine",
            "description": applied_to or "Attendance fine payment",
            "receipt": payment.receipt_number,
            "method": payment.get_payment_method_display(),
            "amount": payment.amount,
            "refund": payment.refund_amount,
            "status": payment.status,
        })

    for payment in event_contribution_payments:

        payment_transactions.append({
            "date": payment.payment_date,
            "created": payment.date_created,
            "type": "Contribution",
            "description": payment.contribution_title,
            "receipt": payment.receipt_number,
            "method": payment.get_payment_method_display(),
            "amount": payment.amount,
            "refund": payment.refund_amount,
            "status": payment.status,
        })

    payment_transactions.sort(
        key=lambda item: (item["date"], item["created"]),
        reverse=True,
    )

    context = {
        "total_for_refund": total_for_refund,
        "payment_transactions": payment_transactions,
        "students": students,
        "student": student,
        "student_id": student_id,
        "selected_school_year": school_year,
        "school_years": school_years,

        "memberships": memberships,
        "membership_payments": membership_payments,

        "fine_charges": fine_charges,
        "fine_payments": fine_payments,

        "student_contributions": student_contributions,
        "event_contribution_payments": event_contribution_payments,

        "total_membership_fees": total_membership_fees,
        "total_membership_paid": total_membership_paid,
        "total_membership_balance": total_membership_balance,

        "total_attendance_fines": total_attendance_fines,
        "total_fines_paid": total_fines_paid,
        "total_fines_balance": total_fines_balance,

        "total_event_contributions": total_event_contributions,
        "total_event_contributions_paid": total_event_contributions_paid,
        "total_event_contributions_balance": total_event_contributions_balance,

        "total_obligations": total_obligations,
        "total_paid": total_paid,
        "overall_balance": overall_balance,

        "review_required_count": review_required_count,

        "membership_payment_form": membership_payment_form,
        "fine_payment_form": fine_payment_form,
        "event_contribution_payment_form": event_contribution_payment_form,

        # Used by the template to hide payment recording controls
        # from Administrators.
        "is_treasurer": (
            request.user.is_superuser
            or request.user.groups.filter(name="Treasurer").exists()
        ),
    }

    return render(
        request,
        "student_financial_report.html",
        context,
    )


# =====================================================
# TREASURER - RECORD ANNUAL MEMBERSHIP PAYMENT
# =====================================================

@login_required
@group_required("Treasurer")
def record_membership_payment(request, membership_id):

    if request.method != "POST":
        messages.error(
            request,
            "Please submit the payment form to record a payment.",
        )
        return redirect(reverse("student_financial_report"))

    school_year = request.POST.get("school_year", "").strip()

    with transaction.atomic():

        membership = get_object_or_404(
            AnnualMembership.objects.select_for_update().select_related(
                "member",
            ),
            pk=membership_id,
        )

        student_id = membership.member_id

        form = AnnualMembershipPaymentForm(
            request.POST,
            membership=membership,
        )

        if form.is_valid():

            balance = membership.membership_fee_balance
            payment_amount = form.cleaned_data["amount"]

            if balance is None or balance <= Decimal("0.00"):

                messages.error(
                    request,
                    "This membership fee has no outstanding balance.",
                )

            elif payment_amount > balance:

                messages.error(
                    request,
                    "The payment amount exceeds the remaining membership balance.",
                )

            else:

                payment = form.save(commit=False)

                payment.annual_membership = membership
                payment.payment_date = timezone.localdate()
                payment.amount = payment_amount
                payment.recorded_by = request.user
                payment.save()

                payment.reference_number = payment.receipt_number
                payment.save(update_fields=["reference_number"])

                create_payment_audit_log(
                    payment=payment,
                    action="CREATED",
                    user=request.user,
                    reason="Initial payment recording.",
                    new_values=payment_snapshot(payment),
                )

                messages.success(
                    request,
                    (
                        "Membership fee payment recorded successfully. "
                        f"Amount: ₱{payment.amount:,.2f}. "
                        f"Receipt Number: {payment.receipt_number}"
                    ),
                )

        else:

            for field_errors in form.errors.values():
                for error in field_errors:
                    messages.error(request, error)

    report_params = {"student_id": student_id}

    if school_year:
        report_params["school_year"] = school_year

    report_url = (
        f"{reverse('student_financial_report')}?{urlencode(report_params)}"
    )

    return redirect(report_url)


# =====================================================
# TREASURER - RECORD ATTENDANCE FINE PAYMENT
# =====================================================

@login_required
@group_required("Treasurer")
def record_attendance_fine_payment(request, fine_charge_id):

    if request.method != "POST":
        messages.error(
            request,
            "Please submit the payment form to record a payment.",
        )
        return redirect(reverse("student_financial_report"))

    school_year = request.POST.get("school_year", "").strip()

    with transaction.atomic():

        fine_charge = get_object_or_404(
            AttendanceFineCharge.objects.select_for_update().select_related(
                "attendance_record",
                "attendance_record__member",
                "attendance_record__session",
            ),
            pk=fine_charge_id,
        )

        student = fine_charge.attendance_record.member
        student_id = student.pk

        form = AttendanceFinePaymentForm(
            request.POST,
            fine_charge=fine_charge,
        )

        if form.is_valid():

            balance = fine_charge.balance
            payment_amount = form.cleaned_data["amount"]

            if fine_charge.is_out_of_coverage:

                messages.error(
                    request,
                    "This fine is dated on or after the student's Date "
                    "Stopped, so it is no longer payable. Anything already "
                    "paid for it is tagged FOR REFUND.",
                )

            elif balance <= Decimal("0.00"):

                messages.error(
                    request,
                    "This attendance fine has no outstanding balance.",
                )

            elif payment_amount > balance:

                messages.error(
                    request,
                    "The payment amount exceeds the remaining fine balance.",
                )

            else:

                payment = form.save(commit=False)

                payment.member = student
                payment.school_year = fine_charge.school_year
                payment.payment_date = timezone.localdate()
                payment.amount = payment_amount
                payment.recorded_by = request.user
                payment.save()

                payment.reference_number = payment.receipt_number
                payment.save(update_fields=["reference_number"])

                AttendanceFinePaymentAllocation.objects.create(
                    payment=payment,
                    fine_charge=fine_charge,
                    amount=payment_amount,
                )

                create_payment_audit_log(
                    payment=payment,
                    action="CREATED",
                    user=request.user,
                    reason="Initial payment recording.",
                    new_values=payment_snapshot(payment),
                )

                messages.success(
                    request,
                    (
                        "Attendance fine payment recorded successfully. "
                        f"Amount: ₱{payment.amount:,.2f}. "
                        f"Receipt Number: {payment.receipt_number}"
                    ),
                )

        else:

            for field_errors in form.errors.values():
                for error in field_errors:
                    messages.error(request, error)

    report_params = {"student_id": student_id}

    if school_year:
        report_params["school_year"] = school_year

    report_url = (
        f"{reverse('student_financial_report')}?{urlencode(report_params)}"
    )

    return redirect(report_url)


# =====================================================
# PRESIDENT - SUBMIT CONTRIBUTION EVENT REQUEST
# =====================================================

@login_required
@group_required("President")
def create_contribution_event(request):
    """
    President submits a contribution proposal.

    No ContributionEvent or student obligations are created
    until the Adviser approves the proposal.
    """

    if request.method == "POST":

        form = ContributionEventRequestForm(request.POST)

        if form.is_valid():

            contribution_request = form.save(commit=False)
            contribution_request.requested_by = request.user
            contribution_request.approval_status = "PENDING"
            contribution_request.save()

            messages.success(
                request,
                (
                    f"Contribution proposal '{contribution_request.title}' "
                    "was submitted successfully and is pending Adviser approval."
                ),
            )

            return redirect(
                reverse("my_contribution_event_requests")
            )

    else:
        form = ContributionEventRequestForm()

    return render(
        request,
        "contribution_event_form.html",
        {
            "form": form,
            "page_title": "Submit Contribution Proposal",
        },
    )


# =====================================================
# PRESIDENT - MY CONTRIBUTION PROPOSALS
# =====================================================

@login_required
@group_required("President")
def my_contribution_event_requests(request):

    contribution_requests = ContributionEventRequest.objects.filter(
        requested_by=request.user,
    ).select_related(
        "requested_by",
        "reviewed_by",
    ).order_by(
        "-date_requested",
    )

    return render(
        request,
        "my_contribution_event_requests.html",
        {
            "contribution_requests": contribution_requests,
        },
    )


# =====================================================
# ADVISER - CONTRIBUTION EVENT REQUEST APPROVAL LIST
# =====================================================

@login_required
@group_required("Adviser")
def contribution_event_request_approvals(request):

    pending_requests = ContributionEventRequest.objects.filter(
        approval_status="PENDING",
    ).select_related(
        "requested_by",
    ).order_by(
        "-date_requested",
    )

    reviewed_requests = ContributionEventRequest.objects.exclude(
        approval_status="PENDING",
    ).select_related(
        "requested_by",
        "reviewed_by",
    ).order_by(
        "-date_reviewed",
        "-date_requested",
    )

    return render(
        request,
        "contribution_event_request_approvals.html",
        {
            "pending_requests": pending_requests,
            "reviewed_requests": reviewed_requests,
        },
    )


# =====================================================
# ADVISER - REVIEW CONTRIBUTION EVENT REQUEST
# =====================================================

@login_required
@group_required("Adviser")
def review_contribution_event_request(request, request_id):

    if request.method != "POST":
        messages.error(
            request,
            "Please submit the Adviser review form.",
        )
        return redirect(
            reverse("contribution_event_request_approvals")
        )

    decision = request.POST.get("decision", "").strip().upper()
    review_remarks = request.POST.get("review_remarks", "").strip()

    if decision not in ["APPROVED", "REJECTED"]:
        messages.error(
            request,
            "Invalid review decision.",
        )
        return redirect(
            reverse("contribution_event_request_approvals")
        )

    with transaction.atomic():

        contribution_request = get_object_or_404(
            ContributionEventRequest.objects.select_for_update().select_related(
                "requested_by",
            ),
            pk=request_id,
        )

        if contribution_request.approval_status != "PENDING":

            messages.error(
                request,
                "This contribution proposal has already been reviewed.",
            )

        elif contribution_request.requested_by_id == request.user.pk:

            messages.error(
                request,
                "You cannot review your own contribution proposal.",
            )

        else:

            contribution_request.approval_status = decision
            contribution_request.reviewed_by = request.user
            contribution_request.date_reviewed = timezone.now()
            contribution_request.review_remarks = review_remarks

            contribution_request.save(
                update_fields=[
                    "approval_status",
                    "reviewed_by",
                    "date_reviewed",
                    "review_remarks",
                ],
            )

            if decision == "APPROVED":

                enrolled_memberships = memberships_in_school(
                    contribution_request.school_year,
                    timezone.localdate(),
                )

                created_count = 0

                for membership in enrolled_memberships:

                    contribution, created = StudentContribution.objects.get_or_create(
                        contribution_request=contribution_request,
                        member=membership.member,
                        defaults={
                            "amount": contribution_request.contribution_amount,
                        },
                    )

                    if created:
                        created_count += 1

                messages.success(
                    request,
                    (
                        f"Contribution proposal '{contribution_request.title}' "
                        "was approved successfully. "
                        f"{created_count} student contribution obligation(s) "
                        "were added directly to the Student Financial Report."
                    ),
                )

            else:

                messages.success(
                    request,
                    (
                        f"Contribution proposal '{contribution_request.title}' "
                        "was rejected successfully."
                    ),
                )

    return redirect(
        reverse("contribution_event_request_approvals")
    )


# =====================================================
# TREASURER - LEGACY CONTRIBUTION EVENT LIST
# =====================================================

@login_required
@group_required("Treasurer")
def contribution_event_list(request):

    events = ContributionEvent.objects.all().order_by(
        "-school_year",
        "-date_created",
    )

    return render(
        request,
        "contribution_event_list.html",
        {
            "events": events,
        },
    )


# =====================================================
# TREASURER - GENERATE / RETRY LEGACY STUDENT OBLIGATIONS
# =====================================================

@login_required
@group_required("Treasurer")
def generate_contribution_obligations(request, event_id):

    if request.method != "POST":
        messages.error(
            request,
            "Please use the Generate Obligations button.",
        )
        return redirect(
            reverse("contribution_event_detail", args=[event_id])
        )

    with transaction.atomic():

        event = get_object_or_404(
            ContributionEvent.objects.select_for_update(),
            pk=event_id,
        )

        if event.status != "OPEN":

            messages.error(
                request,
                "Obligations can only be generated for an open contribution event.",
            )

        else:

            created_count = event.generate_student_obligations()

            messages.success(
                request,
                (
                    "Obligation generation completed. "
                    f"{created_count} new student obligation(s) created. "
                    "Existing obligations and payments were preserved."
                ),
            )

    return redirect(
        reverse("contribution_event_detail", args=[event_id])
    )


# =====================================================
# TREASURER - LEGACY CONTRIBUTION EVENT DETAILS
# =====================================================

@login_required
@group_required("Treasurer")
def contribution_event_detail(request, event_id):

    event = get_object_or_404(
        ContributionEvent.objects.prefetch_related(
            "student_contributions",
            "student_contributions__member",
            "student_contributions__contribution_payments",
        ),
        pk=event_id,
    )

    contributions = event.student_contributions.select_related(
        "member",
    ).prefetch_related(
        "contribution_payments",
        "contribution_payments__recorded_by",
    ).order_by(
        "member__last_name",
        "member__first_name",
    )

    total_assigned = contributions.count()

    total_expected = sum(
        (item.amount for item in contributions),
        Decimal("0.00"),
    )

    total_collected = sum(
        (item.total_paid for item in contributions),
        Decimal("0.00"),
    )

    total_outstanding = sum(
        (item.balance for item in contributions),
        Decimal("0.00"),
    )

    return render(
        request,
        "contribution_event_detail.html",
        {
            "event": event,
            "contributions": contributions,
            "total_assigned": total_assigned,
            "total_expected": total_expected,
            "total_collected": total_collected,
            "total_outstanding": total_outstanding,
        },
    )


# =====================================================
# TREASURER - RECORD CONTRIBUTION PAYMENT
# =====================================================

@login_required
@group_required("Treasurer")
def record_event_contribution_payment(request, contribution_id):

    if request.method != "POST":
        messages.error(
            request,
            "Please submit the payment form to record a payment.",
        )
        return redirect(reverse("student_financial_report"))

    school_year = request.POST.get("school_year", "").strip()

    with transaction.atomic():

        contribution = get_object_or_404(
            StudentContribution.objects.select_for_update().select_related(
                "member",
                "contribution_event",
                "contribution_request",
            ),
            pk=contribution_id,
        )

        student = contribution.member
        student_id = student.pk

        if contribution.contribution_request_id:

            source_is_collectible = (
                contribution.contribution_request.approval_status == "APPROVED"
            )

        elif contribution.contribution_event_id:

            source_is_collectible = (
                contribution.contribution_event.status == "OPEN"
            )

        else:
            source_is_collectible = False

        form = EventContributionPaymentForm(
            request.POST,
            student_contribution=contribution,
        )

        if not source_is_collectible:

            messages.error(
                request,
                "Payments cannot be recorded for this contribution. "
                "Please verify that its proposal is approved or its legacy event is open.",
            )

        elif form.is_valid():

            balance = contribution.balance
            payment_amount = form.cleaned_data["amount"]

            if contribution.is_out_of_coverage:

                messages.error(
                    request,
                    "This contribution was approved on or after the "
                    "student's Date Stopped, so it is no longer payable. "
                    "Anything already paid for it is tagged FOR REFUND.",
                )

            elif balance <= Decimal("0.00"):

                messages.error(
                    request,
                    "This contribution has no outstanding balance.",
                )

            elif payment_amount > balance:

                messages.error(
                    request,
                    "The payment amount exceeds the remaining contribution balance.",
                )

            else:

                payment = form.save(commit=False)

                payment.student_contribution = contribution
                payment.payment_date = timezone.localdate()
                payment.amount = payment_amount
                payment.recorded_by = request.user
                payment.save()

                payment.reference_number = payment.receipt_number
                payment.save(update_fields=["reference_number"])

                create_payment_audit_log(
                    payment=payment,
                    action="CREATED",
                    user=request.user,
                    reason="Initial payment recording.",
                    new_values=payment_snapshot(payment),
                )

                messages.success(
                    request,
                    (
                        "Contribution payment recorded successfully. "
                        f"Amount: ₱{payment.amount:,.2f}. "
                        f"Receipt Number: {payment.receipt_number}"
                    ),
                )

        else:

            for field_errors in form.errors.values():
                for error in field_errors:
                    messages.error(request, error)

    report_params = {"student_id": student_id}

    if school_year:
        report_params["school_year"] = school_year

    report_url = (
        f"{reverse('student_financial_report')}?{urlencode(report_params)}"
    )

    return redirect(report_url)


# =====================================================
# TREASURER - EDIT PAYMENT VIEWS
# =====================================================

@login_required
@group_required("Treasurer")
def edit_membership_payment(request, payment_id):

    return edit_payment_view(
        request=request,
        payment_model=AnnualMembershipPayment,
        payment_form=AnnualMembershipPaymentEditForm,
        payment_id=payment_id,
        page_title="Edit Annual Membership Payment",
    )


@login_required
@group_required("Treasurer")
def edit_attendance_fine_payment(request, payment_id):

    return edit_payment_view(
        request=request,
        payment_model=AttendanceFinePayment,
        payment_form=AttendanceFinePaymentEditForm,
        payment_id=payment_id,
        page_title="Edit Attendance Fine Payment",
    )


@login_required
@group_required("Treasurer")
def edit_event_contribution_payment(request, payment_id):

    return edit_payment_view(
        request=request,
        payment_model=EventContributionPayment,
        payment_form=EventContributionPaymentEditForm,
        payment_id=payment_id,
        page_title="Edit Contribution Payment",
    )


# =====================================================
# TREASURER / ADMINISTRATOR - VOID PAYMENT VIEWS
# =====================================================

@login_required
@groups_required("Treasurer", "Administrator")
def void_membership_payment(request, payment_id):

    return void_payment_view(
        request=request,
        payment_model=AnnualMembershipPayment,
        payment_id=payment_id,
        page_title="Void Annual Membership Payment",
    )


@login_required
@groups_required("Treasurer", "Administrator")
def void_attendance_fine_payment(request, payment_id):

    return void_payment_view(
        request=request,
        payment_model=AttendanceFinePayment,
        payment_id=payment_id,
        page_title="Void Attendance Fine Payment",
    )


@login_required
@groups_required("Treasurer", "Administrator")
def void_event_contribution_payment(request, payment_id):

    return void_payment_view(
        request=request,
        payment_model=EventContributionPayment,
        payment_id=payment_id,
        page_title="Void Contribution Payment",
    )


# =====================================================
# TREASURER / ADMINISTRATOR - PAYMENT AUDIT HISTORY
# =====================================================

@login_required
@groups_required("Treasurer", "Administrator")
def membership_payment_audit_history(request, payment_id):

    return payment_audit_history_view(
        request=request,
        payment_model=AnnualMembershipPayment,
        payment_id=payment_id,
        page_title="Membership Payment Audit History",
    )


@login_required
@groups_required("Treasurer", "Administrator")
def attendance_fine_payment_audit_history(request, payment_id):

    return payment_audit_history_view(
        request=request,
        payment_model=AttendanceFinePayment,
        payment_id=payment_id,
        page_title="Attendance Fine Payment Audit History",
    )


@login_required
@groups_required("Treasurer", "Administrator")
def event_contribution_payment_audit_history(request, payment_id):

    return payment_audit_history_view(
        request=request,
        payment_model=EventContributionPayment,
        payment_id=payment_id,
        page_title="Contribution Payment Audit History",
    )


# =====================================================
# TREASURER / ADMINISTRATOR - PRINT MEMBERSHIP RECEIPT
# =====================================================

@xframe_options_sameorigin
@login_required
@groups_required("Treasurer", "Administrator")
def membership_payment_receipt(request, payment_id):

    payment = get_object_or_404(
        AnnualMembershipPayment.objects.select_related(
            "annual_membership",
            "annual_membership__member",
            "recorded_by",
            "last_edited_by",
            "voided_by",
        ),
        pk=payment_id,
    )

    membership = payment.annual_membership
    student = membership.member

    context = {
        "payment": payment,
        "membership": membership,
        "student": student,
        "receipt_type": "MEMBERSHIP FEE",
        "receipt_description": (
            f"Annual Membership Fee - School Year {membership.school_year}"
        ),
        "receipt_number": payment.receipt_number,
        "is_reprint": request.GET.get("reprint") == "1",
    }

    return render(
        request,
        "payment_receipt.html",
        context,
    )


# =====================================================
# TREASURER / ADMINISTRATOR - PRINT ATTENDANCE FINE RECEIPT
# =====================================================

@xframe_options_sameorigin
@login_required
@groups_required("Treasurer", "Administrator")
def attendance_fine_payment_receipt(request, payment_id):

    payment = get_object_or_404(
        AttendanceFinePayment.objects.select_related(
            "member",
            "recorded_by",
            "last_edited_by",
            "voided_by",
        ).prefetch_related(
            "allocations",
            "allocations__fine_charge",
            "allocations__fine_charge__attendance_record",
            "allocations__fine_charge__attendance_record__session",
        ),
        pk=payment_id,
    )

    student = payment.member
    allocations = payment.allocations.all()

    context = {
        "payment": payment,
        "student": student,
        "allocations": allocations,
        "receipt_type": "ATTENDANCE FINE",
        "receipt_number": payment.receipt_number,
        "is_reprint": request.GET.get("reprint") == "1",
    }

    return render(
        request,
        "payment_receipt.html",
        context,
    )


# =====================================================
# TREASURER / ADMINISTRATOR - PRINT CONTRIBUTION RECEIPT
# =====================================================

@xframe_options_sameorigin
@login_required
@groups_required("Treasurer", "Administrator")
def event_contribution_payment_receipt(request, payment_id):

    payment = get_object_or_404(
        EventContributionPayment.objects.select_related(
            "student_contribution",
            "student_contribution__member",
            "student_contribution__contribution_event",
            "student_contribution__contribution_request",
            "recorded_by",
            "last_edited_by",
            "voided_by",
        ),
        pk=payment_id,
    )

    contribution = payment.student_contribution
    student = contribution.member

    context = {
        "payment": payment,
        "student": student,
        "contribution": contribution,
        "receipt_type": "CONTRIBUTION",
        "receipt_description": (
            f"{contribution.title} - School Year {contribution.school_year}"
        ),
        "receipt_number": payment.receipt_number,
        "is_reprint": request.GET.get("reprint") == "1",
    }

    return render(
        request,
        "payment_receipt.html",
        context,
    )


# =====================================================
# TREASURER / ADMINISTRATOR - REPRINT RECEIPTS
# =====================================================

@xframe_options_sameorigin
@login_required
@groups_required("Treasurer", "Administrator")
def reprint_membership_payment_receipt(request, payment_id):

    return reprint_payment_receipt(
        request=request,
        payment_model=AnnualMembershipPayment,
        payment_id=payment_id,
        receipt_view_name="membership_payment_receipt",
    )


@xframe_options_sameorigin
@login_required
@groups_required("Treasurer", "Administrator")
def reprint_attendance_fine_payment_receipt(request, payment_id):

    return reprint_payment_receipt(
        request=request,
        payment_model=AttendanceFinePayment,
        payment_id=payment_id,
        receipt_view_name="attendance_fine_payment_receipt",
    )


@xframe_options_sameorigin
@login_required
@groups_required("Treasurer", "Administrator")
def reprint_event_contribution_payment_receipt(request, payment_id):

    return reprint_payment_receipt(
        request=request,
        payment_model=EventContributionPayment,
        payment_id=payment_id,
        receipt_view_name="event_contribution_payment_receipt",
    )
