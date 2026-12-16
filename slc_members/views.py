
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.db.models import Q, Value, CharField
from django.db.models.functions import Concat
from django.db import transaction
from django.utils import timezone
from django.core.exceptions import ValidationError

from .models import (
    Member,
    AnnualMembership,
    AnnualMembershipPayment,
    AttendanceFinePayment,
    EventContributionPayment,
    FeeSettings,
    AttendanceRecord,
)

from .forms import (
    MemberForm,
    AnnualMembershipForm,
    FeeSettingsForm,
)

from .membership_fee_utils import apply_membership_fee_snapshot
from slc_authentication.permissions import group_required, groups_required

from .attendance_views import sync_membership_attendance
from .stop_utils import apply_stop_cleanup, describe_cleanup


# =====================================================
# ACADEMIC YEAR SELECTION PRESERVATION
# =====================================================

def get_selected_school_year(request, fallback=None):
    """
    Retrieves the Academic Year currently selected by the user.

    Priority:
    1. Academic Year in the URL.
    2. Academic Year submitted through a form.
    3. Academic Year stored in the user's session.
    4. Supplied fallback Academic Year.
    """

    school_year_options = [
        f"{year}-{year + 1}"
        for year in range(2021, 2052)
    ]

    selected_school_year = (
        request.GET.get("school_year", "").strip()
        or request.POST.get("school_year", "").strip()
        or request.session.get("members_selected_school_year", "").strip()
        or (fallback or "").strip()
    )

    if selected_school_year not in school_year_options:
        selected_school_year = fallback or "2026-2027"

    if selected_school_year not in school_year_options:
        selected_school_year = "2026-2027"

    return selected_school_year


def redirect_to_members(request, fallback=None):
    """
    Returns the user to the Members page while preserving
    the previously selected Academic Year.
    """

    selected_school_year = get_selected_school_year(
        request,
        fallback=fallback
    )

    request.session["members_selected_school_year"] = (
        selected_school_year
    )

    return redirect(
        f"/members/?school_year={selected_school_year}"
    )


# =====================================================
# ANNUAL MEMBERSHIP FINANCIAL PROTECTION
# =====================================================

def membership_has_payments(membership):
    """
    Checks whether the student has any actual payment records
    for the Annual Membership's Academic Year.

    Payment types checked:
    1. Annual Membership Fee Payments
    2. Attendance Fine Payments
    3. Event Contribution Payments

    Unpaid obligations and unpaid fine charges do not prevent
    deletion of the Annual Membership.
    """

    # 1. ANNUAL MEMBERSHIP FEE PAYMENTS

    has_membership_payments = (
        AnnualMembershipPayment.objects.filter(
            annual_membership=membership
        ).exists()
    )

    if has_membership_payments:
        return True

    # 2. ATTENDANCE FINE PAYMENTS

    has_attendance_fine_payments = (
        AttendanceFinePayment.objects.filter(
            member=membership.member,
            school_year=membership.school_year
        ).exists()
    )

    if has_attendance_fine_payments:
        return True

    # 3. EVENT CONTRIBUTION PAYMENTS

    has_event_contribution_payments = (
        EventContributionPayment.objects.filter(
            student_contribution__member=membership.member
        ).filter(
            Q(
                student_contribution__contribution_event__school_year=(
                    membership.school_year
                )
            ) |
            Q(
                student_contribution__contribution_request__school_year=(
                    membership.school_year
                )
            )
        ).exists()
    )

    if has_event_contribution_payments:
        return True

    return False


def membership_financial_details_changed(membership, cleaned_data):
    """
    Checks whether any field affecting the membership's
    financial identity has changed.
    """

    new_member = cleaned_data.get("member")
    new_school_year = cleaned_data.get("school_year")
    new_enrollment_status = cleaned_data.get("enrollment_status")
    new_date_joined = cleaned_data.get("date_joined")

    fee_required = AnnualMembership.FEE_REQUIRED_STATUSES

    # Moving between ENROLLED and STOPPED keeps the membership fee, so it
    # is not a change to the financial identity of the record.
    fee_requirement_changed = (
        membership.enrollment_status in fee_required
    ) != (
        new_enrollment_status in fee_required
    )

    return any([
        membership.member_id != getattr(new_member, "pk", None),
        membership.school_year != new_school_year,
        fee_requirement_changed,
        membership.date_joined != new_date_joined,
    ])


# =====================================================
# MEMBERS - ANNUAL MEMBERSHIP RECORDS
# =====================================================

@login_required
def members_list(request):

    school_year_options = [
        f"{year}-{year + 1}"
        for year in range(2021, 2052)
    ]

    academic_years_with_records = list(
        AnnualMembership.objects
        .values_list("school_year", flat=True)
        .distinct()
    )

    available_record_years = [
        year for year in academic_years_with_records
        if year in school_year_options
    ]

    if available_record_years:
        default_school_year = max(
            available_record_years,
            key=lambda year: int(year.split("-")[0])
        )
    else:
        default_school_year = "2026-2027"

    selected_school_year = request.GET.get(
        "school_year",
        ""
    ).strip()

    if not selected_school_year:
        selected_school_year = (
            request.session.get(
                "members_selected_school_year",
                ""
            ).strip()
        )

    if not selected_school_year:
        selected_school_year = default_school_year

    if selected_school_year not in school_year_options:
        selected_school_year = default_school_year

    request.session["members_selected_school_year"] = (
        selected_school_year
    )

    memberships = (
        AnnualMembership.objects
        .select_related("member")
        .filter(school_year=selected_school_year)
        .order_by(
            "member__last_name",
            "member__first_name"
        )
    )

    context = {
        "memberships": memberships,
        "total_memberships": memberships.count(),
        "school_year_options": school_year_options,
        "selected_school_year": selected_school_year,
    }

    return render(
        request,
        "members.html",
        context
    )


# =====================================================
# STUDENT MANAGEMENT
# =====================================================

@login_required
def student_management(request):
    students = Member.objects.all().order_by(
        "last_name",
        "first_name"
    )

    context = {
        "students": students,
        "total_students": students.count(),
    }

    return render(
        request,
        "student_management.html",
        context
    )


# =====================================================
# STUDENT PROFILE
# =====================================================

@login_required
def student_profile(request, student_id):
    student = get_object_or_404(
        Member,
        id=student_id
    )

    memberships = AnnualMembership.objects.filter(
        member=student
    ).order_by("-school_year")

    context = {
        "student": student,
        "memberships": memberships,
        "total_memberships": memberships.count(),
    }

    return render(
        request,
        "student_profile.html",
        context
    )


# =====================================================
# ADD STUDENT
# =====================================================

@login_required
def add_student(request):
    if request.method == "POST":
        form = MemberForm(request.POST)

        if form.is_valid():
            form.save()

            messages.success(
                request,
                "Student successfully registered!"
            )

            return redirect_to_members(request)

    else:
        form = MemberForm()

    return render(
        request,
        "add_student.html",
        {"form": form}
    )


# =====================================================
# EDIT STUDENT
# =====================================================

@login_required
def edit_student(request, student_id):
    student = get_object_or_404(
        Member,
        id=student_id
    )

    if request.method == "POST":
        form = MemberForm(
            request.POST,
            instance=student
        )

        if form.is_valid():
            form.save()

            messages.success(
                request,
                "Student information successfully updated!"
            )

            return redirect_to_members(request)

    else:
        form = MemberForm(instance=student)

    return render(
        request,
        "edit_student.html",
        {
            "form": form,
            "student": student
        }
    )


# =====================================================
# DELETE STUDENT
# =====================================================

@login_required
@groups_required("Administrator", "Treasurer", "President")
def delete_student(request, student_id):
    student = get_object_or_404(
        Member,
        id=student_id
    )

    if request.method == "POST":
        student_name = (
            f"{student.last_name}, {student.first_name}"
        )

        membership_count = AnnualMembership.objects.filter(
            member=student
        ).count()

        attendance_count = AttendanceRecord.objects.filter(
            member=student
        ).count()

        if membership_count or attendance_count:
            messages.error(
                request,
                "This student cannot be deleted because the student "
                "has annual membership or attendance records. "
                "These records must be preserved for historical "
                "and financial reporting."
            )

            return redirect_to_members(request)

        student.delete()

        messages.success(
            request,
            f"{student_name} was successfully deleted."
        )

        return redirect_to_members(request)

    return render(
        request,
        "delete_student.html",
        {"student": student}
    )


# =====================================================
# ADD ANNUAL MEMBERSHIP
# =====================================================

@login_required
def add_annual_membership(request):
    if request.method == "POST":
        form = AnnualMembershipForm(request.POST)

        if form.is_valid():
            try:
                with transaction.atomic():
                    membership = form.save(commit=False)

                    apply_membership_fee_snapshot(membership)

                    membership.save()
                    form.save_m2m()

                    added_count = sync_membership_attendance(
                        membership
                    )

                    stop_summary = apply_stop_cleanup(membership)

                messages.success(
                    request,
                    "Annual membership successfully registered!"
                )

                stop_message = describe_cleanup(stop_summary)

                if stop_message:
                    messages.info(request, stop_message)

                if membership.membership_fee_required:
                    messages.info(
                        request,
                        f"Membership fee obligation recorded: "
                        f"₱{membership.membership_fee_amount:,.2f}."
                    )

                if added_count:
                    messages.info(
                        request,
                        f"The student was automatically added to "
                        f"{added_count} matching attendance session(s)."
                    )

                return redirect_to_members(request)

            except ValidationError as error:
                for error_message in error.messages:
                    form.add_error(
                        "date_joined",
                        error_message
                    )

    else:
        form = AnnualMembershipForm()

    return render(
        request,
        "add_annual_membership.html",
        {"form": form}
    )


# =====================================================
# EDIT ANNUAL MEMBERSHIP
# =====================================================

@login_required
def edit_annual_membership(request, membership_id):
    membership = get_object_or_404(
        AnnualMembership.objects.select_related(
            "member",
            "fee_settings"
        ),
        id=membership_id
    )

    student = membership.member

    return_school_year = get_selected_school_year(
        request,
        fallback=membership.school_year
    )

    if request.method == "POST":

        member_form = MemberForm(
            request.POST,
            instance=student
        )

        form = AnnualMembershipForm(
            request.POST,
            instance=membership
        )

        if "member" in form.fields:
            form.fields["member"].queryset = Member.objects.filter(
                pk=student.pk
            )

        member_is_valid = member_form.is_valid()
        membership_is_valid = form.is_valid()

        if member_is_valid and membership_is_valid:

            try:
                with transaction.atomic():

                    locked_membership = (
                        AnnualMembership.objects
                        .select_for_update()
                        .select_related("fee_settings")
                        .get(id=membership_id)
                    )

                    # Lock the student row while saving. The edited
                    # values were already applied to member_form.instance
                    # during validation, so that instance must be the one
                    # that is saved (do not swap in a fresh copy).
                    Member.objects.select_for_update().get(id=student.pk)

                    financial_details_changed = (
                        membership_financial_details_changed(
                            locked_membership,
                            form.cleaned_data
                        )
                    )

                    has_payments = membership_has_payments(
                        locked_membership
                    )

                    if financial_details_changed and has_payments:
                        raise ValidationError(
                            "This membership cannot be changed because "
                            "payment history already exists. Its student, "
                            "school year, enrollment status, and Date Joined "
                            "must remain unchanged to protect financial records."
                        )

                    # SAVE STUDENT INFORMATION

                    updated_student = member_form.save()

                    # SAVE ANNUAL MEMBERSHIP INFORMATION

                    updated_membership = form.save(commit=False)
                    updated_membership.member = updated_student

                    # PRESERVE FINANCIAL SNAPSHOT

                    if financial_details_changed:

                        apply_membership_fee_snapshot(
                            updated_membership,
                            original=locked_membership
                        )

                    else:

                        updated_membership.fee_settings = (
                            locked_membership.fee_settings
                        )

                        updated_membership.membership_fee_amount = (
                            locked_membership.membership_fee_amount
                        )

                    updated_membership.save()
                    form.save_m2m()

                    # SYNCHRONIZE ATTENDANCE

                    added_count = sync_membership_attendance(
                        updated_membership
                    )

                    stop_summary = apply_stop_cleanup(
                        updated_membership
                    )

                messages.success(
                    request,
                    "Student Information and Annual Membership "
                    "were successfully updated!"
                )

                stop_message = describe_cleanup(stop_summary)

                if stop_message:
                    messages.info(request, stop_message)

                if financial_details_changed:

                    if updated_membership.membership_fee_required:
                        messages.info(
                            request,
                            "The membership fee obligation was updated "
                            "based on the approved fee settings effective "
                            "on the Date Joined."
                        )

                    else:
                        messages.info(
                            request,
                            "This membership is marked as NOT ENROLLED "
                            "and no membership fee obligation is assigned."
                        )

                if added_count:
                    messages.info(
                        request,
                        f"The student was automatically added to "
                        f"{added_count} matching attendance session(s)."
                    )

                request.session["members_selected_school_year"] = (
                    return_school_year
                )

                return redirect(
                    f"/members/?school_year={return_school_year}"
                )

            except ValidationError as error:

                for error_message in error.messages:
                    form.add_error(
                        None,
                        error_message
                    )

        else:
            messages.error(
                request,
                "Please review the highlighted fields. "
                "The records were not saved because the form contains errors."
            )

    else:

        member_form = MemberForm(
            instance=student
        )

        form = AnnualMembershipForm(
            instance=membership
        )

        if "member" in form.fields:
            form.fields["member"].queryset = Member.objects.filter(
                pk=student.pk
            )

        form.fields["member_search"].initial = (
            f"{student.last_name}, {student.first_name}"
        )

        if student.middle_name:
            form.fields["member_search"].initial += (
                f" {student.middle_name}"
            )

        if student.suffix:
            form.fields["member_search"].initial += (
                f" {student.suffix}"
            )

        # Do not override block_section or position here.
        # AnnualMembershipForm.__init__ handles custom values
        # by selecting "Others" and populating the custom fields.

    return render(
        request,
        "edit_annual_membership.html",
        {
            "member_form": member_form,
            "form": form,
            "membership": membership,
            "student": student,
            "selected_school_year": return_school_year,
        }
    )


# =====================================================
# DELETE ANNUAL MEMBERSHIP
# =====================================================

@login_required
@groups_required("Administrator", "Treasurer", "President")
def delete_annual_membership(request, membership_id):
    membership = get_object_or_404(
        AnnualMembership.objects.select_related(
            "member",
            "fee_settings"
        ),
        id=membership_id
    )

    return_school_year = get_selected_school_year(
        request,
        fallback=membership.school_year
    )

    if request.method == "POST":

        with transaction.atomic():

            locked_membership = (
                AnnualMembership.objects
                .select_for_update()
                .select_related("member", "fee_settings")
                .get(id=membership_id)
            )

            has_payments = membership_has_payments(
                locked_membership
            )

            if has_payments:
                messages.error(
                    request,
                    "This annual membership cannot be deleted because "
                    "the student has payment transactions for this "
                    "Academic Year. Financial records must be preserved."
                )

                return redirect_to_members(
                    request,
                    fallback=return_school_year
                )

            school_year = locked_membership.school_year

            student_name = (
                f"{locked_membership.member.last_name}, "
                f"{locked_membership.member.first_name}"
            )

            locked_membership.delete()

        messages.success(
            request,
            f"Annual membership for {student_name} "
            f"({school_year}) was successfully deleted. "
            "The permanent student record and attendance history "
            "were preserved."
        )

        return redirect_to_members(
            request,
            fallback=return_school_year
        )

    return render(
        request,
        "delete_annual_membership.html",
        {
            "membership": membership,
            "selected_school_year": return_school_year,
        }
    )


# =====================================================
# SEARCH STUDENTS
# =====================================================

@login_required
def search_students(request):
    query = request.GET.get("q", "").strip()

    if len(query) < 2:
        return JsonResponse({"results": []})

    students = Member.objects.annotate(
        full_name=Concat(
            "last_name",
            Value(", "),
            "first_name",
            Value(" "),
            "middle_name",
            Value(" "),
            "suffix",
            output_field=CharField()
        )
    ).filter(
        Q(student_id_number__icontains=query) |
        Q(full_name__icontains=query)
    ).order_by(
        "last_name",
        "first_name"
    )[:10]

    results = []

    for student in students:
        results.append({
            "id": student.id,
            "student_id": student.student_id_number,
            "name": student.full_name.strip()
        })

    return JsonResponse({"results": results})


# =====================================================
# PRESIDENT - SUBMIT FEE PROPOSAL
# =====================================================

@login_required
@group_required("President")
def submit_fee_proposal(request):
    if request.method == "POST":
        form = FeeSettingsForm(request.POST)

        if form.is_valid():
            proposal = form.save(commit=False)
            proposal.proposed_by = request.user
            proposal.status = "PENDING"
            proposal.save()

            messages.success(
                request,
                "Fee proposal successfully submitted for Adviser approval."
            )

            return redirect("dashboard")

    else:
        form = FeeSettingsForm()

    return render(
        request,
        "submit_fee_proposal.html",
        {"form": form}
    )


# =====================================================
# ADVISER - VIEW FEE PROPOSALS
# =====================================================

@login_required
@group_required("Adviser")
def adviser_fee_proposals(request):
    proposals = FeeSettings.objects.select_related(
        "proposed_by",
        "reviewed_by"
    ).all().order_by("-date_proposed")

    context = {
        "proposals": proposals,
        "pending_count": proposals.filter(
            status="PENDING"
        ).count(),
        "approved_count": proposals.filter(
            status="APPROVED"
        ).count(),
        "rejected_count": proposals.filter(
            status="REJECTED"
        ).count(),
    }

    return render(
        request,
        "adviser_fee_proposals.html",
        context
    )


# =====================================================
# ADVISER - REVIEW FEE PROPOSAL
# =====================================================

@login_required
@group_required("Adviser")
def review_fee_proposal(request, proposal_id):
    proposal = get_object_or_404(
        FeeSettings.objects.select_related(
            "proposed_by",
            "reviewed_by"
        ),
        id=proposal_id
    )

    if request.method == "POST":
        decision = request.POST.get("decision")
        review_remarks = request.POST.get(
            "review_remarks",
            ""
        ).strip()

        if decision not in ["APPROVED", "REJECTED"]:
            messages.error(
                request,
                "Invalid review decision."
            )
            return redirect(
                "review_fee_proposal",
                proposal_id=proposal.id
            )

        with transaction.atomic():
            locked_proposal = FeeSettings.objects.select_for_update().get(
                id=proposal_id
            )

            if locked_proposal.status != "PENDING":
                messages.warning(
                    request,
                    "This proposal has already been reviewed."
                )
                return redirect("adviser_fee_proposals")

            locked_proposal.status = decision
            locked_proposal.review_remarks = review_remarks
            locked_proposal.reviewed_by = request.user
            locked_proposal.date_reviewed = timezone.now()

            locked_proposal.save(
                update_fields=[
                    "status",
                    "review_remarks",
                    "reviewed_by",
                    "date_reviewed",
                ]
            )

        if decision == "APPROVED":
            messages.success(
                request,
                "Fee proposal successfully approved."
            )
        else:
            messages.success(
                request,
                "Fee proposal successfully rejected."
            )

        return redirect("adviser_fee_proposals")

    return render(
        request,
        "review_fee_proposal.html",
        {"proposal": proposal}
    )


