
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.db.models import Q
from django.db import transaction, IntegrityError
from django.utils import timezone

from .models import (
    Member,
    AnnualMembership,
    SchoolActivity,
    AttendanceSession,
    AttendanceSessionRequest,
    AttendanceRecord,
)

from .forms import (
    SchoolActivityForm,
    AttendanceSessionRequestForm,
    AttendanceRecordForm,
)

from .fee_utils import get_active_fee_settings
from .fine_utils import assess_attendance_record_fines
from .stop_utils import memberships_in_school
from slc_authentication.permissions import group_required


# =====================================================
# COMMON PERMISSIONS
# =====================================================

def can_submit_session_request(user):
    """
    Only the President may submit attendance session requests.
    """
    return (
        user.is_authenticated
        and (
            user.is_superuser
            or user.groups.filter(name="President").exists()
        )
    )


def can_submit_school_activity(user):
    """
    Only the President may submit School Activity proposals.
    """
    return (
        user.is_authenticated
        and (
            user.is_superuser
            or user.groups.filter(name="President").exists()
        )
    )


def has_recorded_attendance(session):
    """
    Returns True if at least one attendance record has
    a recorded Time In or Time Out.
    """
    return AttendanceRecord.objects.filter(
        session=session
    ).filter(
        Q(time_in__isnull=False) |
        Q(time_out__isnull=False)
    ).exists()


def validate_school_activity_for_session(school_activity, school_year, session_date):
    """
    Validates that a School Activity is approved and that the
    attendance session falls within its approved school year
    and date range.
    """
    if not school_activity:
        return (
            False,
            "An approved School Activity must be selected "
            "before an attendance session can be created."
        )

    if school_activity.approval_status != "APPROVED":
        return (
            False,
            "This School Activity has not been approved by the Adviser."
        )

    if school_activity.school_year != school_year:
        return (
            False,
            "The selected attendance session school year does not "
            "match the School Activity's school year."
        )

    if not (
        school_activity.start_date
        <= session_date
        <= school_activity.end_date
    ):
        return (
            False,
            "The attendance session date must fall within the "
            "approved School Activity date range."
        )

    return True, ""


# =====================================================
# AUTOMATIC ATTENDANCE SYNCHRONIZATION
# =====================================================

def sync_membership_attendance(membership):
    if membership.enrollment_status not in ["ENROLLED", "STOPPED"]:
        return 0

    sessions = AttendanceSession.objects.filter(
        school_year=membership.school_year,
        status__in=["SCHEDULED", "ONGOING"]
    )

    created_count = 0

    for session in sessions:

        # A stopped student is not added to sessions on or after
        # the Date Stopped.
        if not membership.is_in_school_on(session.date):
            continue

        _, created = AttendanceRecord.objects.get_or_create(
            session=session,
            member=membership.member,
            defaults={"status": "INCOMPLETE"}
        )

        if created:
            created_count += 1

    return created_count


def sync_session_attendance(session):
    if session.status not in ["SCHEDULED", "ONGOING"]:
        return 0

    memberships = memberships_in_school(
        session.school_year,
        session.date
    )

    created_count = 0

    for membership in memberships:
        _, created = AttendanceRecord.objects.get_or_create(
            session=session,
            member=membership.member,
            defaults={"status": "INCOMPLETE"}
        )

        if created:
            created_count += 1

    return created_count


def remove_membership_attendance(membership):
    if AnnualMembership.objects.filter(
        member=membership.member,
        school_year=membership.school_year,
        enrollment_status="ENROLLED"
    ).exists():
        return 0

    active_sessions = AttendanceSession.objects.filter(
        school_year=membership.school_year,
        status__in=["SCHEDULED", "ONGOING"]
    )

    deleted_count, _ = AttendanceRecord.objects.filter(
        session__in=active_sessions,
        member=membership.member,
        time_in__isnull=True,
        time_out__isnull=True
    ).delete()

    return deleted_count


# =====================================================
# SCHOOL ACTIVITY MANAGEMENT
# PRESIDENT ONLY
# =====================================================

@login_required
def school_activity_management(request):
    if not can_submit_school_activity(request.user):
        messages.error(
            request,
            "Access denied. Only the President is authorized "
            "to submit and manage School Activity proposals."
        )
        return redirect("attendance_dashboard")

    activities = SchoolActivity.objects.filter(
        proposed_by=request.user
    ).select_related(
        "proposed_by",
        "reviewed_by"
    ).order_by(
        "-date_proposed"
    )

    context = {
        "activities": activities,
        "pending_count": activities.filter(
            approval_status="PENDING"
        ).count(),
        "approved_count": activities.filter(
            approval_status="APPROVED"
        ).count(),
        "rejected_count": activities.filter(
            approval_status="REJECTED"
        ).count(),
    }

    return render(
        request,
        "school_activity_management.html",
        context
    )


@login_required
def create_school_activity(request):
    if not can_submit_school_activity(request.user):
        messages.error(
            request,
            "Access denied. Only the President can submit "
            "School Activity proposals."
        )
        return redirect("attendance_dashboard")

    if request.method == "POST":
        form = SchoolActivityForm(request.POST)

        if form.is_valid():
            try:
                with transaction.atomic():
                    activity = form.save(commit=False)
                    activity.proposed_by = request.user
                    activity.approval_status = "PENDING"
                    activity.date_proposed = timezone.now()
                    activity.reviewed_by = None
                    activity.date_reviewed = None
                    activity.review_remarks = ""
                    activity.save()

                messages.success(
                    request,
                    f"Your School Activity proposal '{activity.title}' "
                    "has been submitted successfully and is now "
                    "awaiting Adviser approval. You may create daily "
                    "attendance sessions after it has been approved."
                )

                return redirect("school_activity_management")

            except IntegrityError:
                messages.error(
                    request,
                    "The School Activity proposal could not be saved "
                    "because of a database conflict. Please try again."
                )
    else:
        form = SchoolActivityForm()

    return render(
        request,
        "create_school_activity.html",
        {"form": form}
    )


# =====================================================
# ADVISER - SCHOOL ACTIVITY APPROVALS
# =====================================================

@login_required
@group_required("Adviser")

@login_required
@group_required("Adviser")
def school_activity_approvals(request):

    activities = SchoolActivity.objects.select_related(
        "proposed_by",
        "reviewed_by"
    ).order_by(
        "-date_proposed"
    )

    pending_activities = activities.filter(
        approval_status="PENDING"
    )

    approved_activities = activities.filter(
        approval_status="APPROVED"
    )

    rejected_activities = activities.filter(
        approval_status="REJECTED"
    )

    context = {
        "pending_activities": pending_activities,
        "approved_activities": approved_activities,
        "rejected_activities": rejected_activities,

        "pending_count": pending_activities.count(),
        "approved_count": approved_activities.count(),
        "rejected_count": rejected_activities.count(),
    }

    return render(
        request,
        "school_activity_approvals.html",
        context
    )



@login_required
@group_required("Adviser")
def review_school_activity(request, activity_id):
    activity = get_object_or_404(
        SchoolActivity.objects.select_related(
            "proposed_by",
            "reviewed_by"
        ),
        id=activity_id
    )

    if activity.proposed_by_id == request.user.id:
        messages.error(
            request,
            "You cannot approve or reject your own School Activity proposal."
        )
        return redirect("school_activity_approvals")

    if request.method == "POST":
        decision = request.POST.get("decision", "").upper()
        review_remarks = request.POST.get(
            "review_remarks",
            ""
        ).strip()

        if decision not in ["APPROVED", "REJECTED"]:
            messages.error(
                request,
                "Invalid review decision. Please select either "
                "Approve or Reject."
            )
            return redirect(
                "review_school_activity",
                activity_id=activity.id
            )

        with transaction.atomic():
            locked_activity = (
                SchoolActivity.objects
                .select_for_update()
                .get(id=activity_id)
            )

            if locked_activity.approval_status != "PENDING":
                messages.warning(
                    request,
                    "This School Activity proposal has already been "
                    "reviewed. No further action is necessary."
                )
                return redirect("school_activity_approvals")

            if locked_activity.proposed_by_id == request.user.id:
                messages.error(
                    request,
                    "You cannot approve or reject your own "
                    "School Activity proposal."
                )
                return redirect("school_activity_approvals")

            locked_activity.approval_status = decision
            locked_activity.review_remarks = review_remarks
            locked_activity.reviewed_by = request.user
            locked_activity.date_reviewed = timezone.now()

            locked_activity.save(
                update_fields=[
                    "approval_status",
                    "review_remarks",
                    "reviewed_by",
                    "date_reviewed",
                ]
            )

        if decision == "APPROVED":
            messages.success(
                request,
                f"School Activity '{activity.title}' has been approved. "
                "The President may now submit attendance session "
                "requests for its activity dates."
            )
        else:
            messages.success(
                request,
                f"School Activity '{activity.title}' has been rejected. "
                "The President will not be able to create attendance "
                "sessions for this proposal."
            )

        return redirect("school_activity_approvals")

    return render(
        request,
        "review_school_activity.html",
        {"activity": activity}
    )


# =====================================================
# ATTENDANCE MONITORING DASHBOARD
# =====================================================

@login_required
def attendance_dashboard(request):
    sessions = AttendanceSession.objects.select_related(
        "created_by",
        "fee_settings",
        "school_activity"
    ).all()

    context = {
        "total_sessions": sessions.count(),
        "recent_sessions": sessions[:5],
    }

    return render(
        request,
        "attendance_dashboard.html",
        context
    )


# =====================================================
# SESSION MANAGEMENT
# PRESIDENT ONLY
# =====================================================

@login_required
def session_management(request):
    if not can_submit_session_request(request.user):
        messages.error(
            request,
            "Access denied. Only the President is authorized "
            "to manage attendance session requests."
        )
        return redirect("attendance_dashboard")

    sessions = AttendanceSession.objects.select_related(
        "created_by",
        "fee_settings",
        "school_activity"
    ).all()

    pending_requests = AttendanceSessionRequest.objects.filter(
        approval_status="PENDING"
    ).select_related(
        "requested_by",
        "session",
        "school_activity"
    )

    context = {
        "sessions": sessions,
        "pending_requests": pending_requests,
        "pending_count": pending_requests.count(),
    }

    return render(
        request,
        "session_management.html",
        context
    )


# =====================================================
# SUBMIT ADD SESSION REQUEST
# PRESIDENT ONLY
# =====================================================

@login_required
def create_attendance_session(request):
    if not can_submit_session_request(request.user):
        messages.error(
            request,
            "Access denied. Only the President can submit "
            "attendance session requests."
        )
        return redirect("attendance_dashboard")

    if request.method == "POST":
        form = AttendanceSessionRequestForm(request.POST)

        if form.is_valid():
            try:
                with transaction.atomic():
                    session_request = form.save(commit=False)
                    session_request.request_type = "ADD"
                    session_request.session = None
                    session_request.requested_by = request.user
                    session_request.approval_status = "PENDING"
                    session_request.reviewed_by = None
                    session_request.date_reviewed = None
                    session_request.save()

                messages.success(
                    request,
                    "Your attendance session request has been submitted "
                    "successfully and is now awaiting Adviser review. "
                    "The session will only be created after approval."
                )

                return redirect("session_management")

            except IntegrityError:
                messages.error(
                    request,
                    "A session or pending request already exists for "
                    "this School Activity and date. Please review the "
                    "existing session before submitting another request."
                )
    else:
        form = AttendanceSessionRequestForm()

    return render(
        request,
        "create_attendance_session.html",
        {"form": form}
    )


# =====================================================
# SUBMIT EDIT SESSION REQUEST
# PRESIDENT ONLY
# =====================================================


@login_required
def request_edit_attendance_session(request, session_id):

    if not can_submit_session_request(request.user):
        messages.error(
            request,
            "Access denied. Only the President can submit "
            "attendance session requests."
        )
        return redirect("attendance_dashboard")

    session = get_object_or_404(
        AttendanceSession.objects.select_related(
            "fee_settings",
            "school_activity"
        ),
        id=session_id
    )

    if not session.school_activity_id:
        messages.error(
            request,
            "This is a legacy attendance session that is not linked "
            "to a School Activity. It cannot be edited through the "
            "new activity-based request workflow."
        )
        return redirect("session_management")

    if session.status != "SCHEDULED":
        messages.error(
            request,
            "This attendance session cannot be edited because "
            "only scheduled sessions are eligible for editing."
        )
        return redirect("session_management")

    if has_recorded_attendance(session):
        messages.error(
            request,
            "This attendance session cannot be edited because "
            "at least one student already has a recorded Time In "
            "or Time Out."
        )
        return redirect(
            "attendance_session_detail",
            session_id=session.id
        )

    if AttendanceSessionRequest.objects.filter(
        session=session,
        approval_status="PENDING"
    ).exists():
        messages.warning(
            request,
            "An edit or deletion request for this session is already "
            "awaiting Adviser review. Please wait for the existing "
            "request to be reviewed before submitting another."
        )
        return redirect("session_management")

    # Create an unsaved request instance linked to the existing session.
    # This allows the form to exclude the original session when checking
    # for duplicate School Activity and attendance dates.
    request_instance = AttendanceSessionRequest(
        session=session,
        request_type="EDIT",
        school_activity=session.school_activity,
        title=session.title,
        school_year=session.school_year,
        date=session.date,
        scheduled_start_time=session.scheduled_start_time,
        time_in_deadline=session.time_in_deadline,
        expected_time_out=session.expected_time_out,
        fee_settings=session.fee_settings,
        remarks=session.remarks,
    )

    if request.method == "POST":

        form = AttendanceSessionRequestForm(
            request.POST,
            instance=request_instance
        )

        if form.is_valid():

            try:
                with transaction.atomic():

                    session_request = form.save(commit=False)

                    session_request.request_type = "EDIT"
                    session_request.session = session
                    session_request.requested_by = request.user
                    session_request.approval_status = "PENDING"
                    session_request.reviewed_by = None
                    session_request.date_reviewed = None

                    session_request.save()

                messages.success(
                    request,
                    f"Your edit request for '{session.title}' has been "
                    "submitted successfully. The existing session details "
                    "will remain unchanged until the Adviser approves "
                    "the request."
                )

                return redirect("session_management")

            except IntegrityError:
                messages.error(
                    request,
                    "The edit request could not be saved because of a "
                    "database conflict. Please check whether another "
                    "request is already pending."
                )

    else:

        form = AttendanceSessionRequestForm(
            instance=request_instance
        )

    return render(
        request,
        "edit_attendance_session_request.html",
        {
            "form": form,
            "session": session,
        }
    )

    if not can_submit_session_request(request.user):
        messages.error(
            request,
            "Access denied. Only the President can submit "
            "attendance session requests."
        )
        return redirect("attendance_dashboard")

    session = get_object_or_404(
        AttendanceSession.objects.select_related(
            "fee_settings",
            "school_activity"
        ),
        id=session_id
    )

    if not session.school_activity_id:
        messages.error(
            request,
            "This is a legacy attendance session that is not linked "
            "to a School Activity. It cannot be edited through the "
            "new activity-based request workflow."
        )
        return redirect("session_management")

    if session.status != "SCHEDULED":
        messages.error(
            request,
            "This attendance session cannot be edited because "
            "only scheduled sessions are eligible for editing."
        )
        return redirect("session_management")

    if has_recorded_attendance(session):
        messages.error(
            request,
            "This attendance session cannot be edited because "
            "at least one student already has a recorded Time In "
            "or Time Out."
        )
        return redirect(
            "attendance_session_detail",
            session_id=session.id
        )

    if AttendanceSessionRequest.objects.filter(
        session=session,
        approval_status="PENDING"
    ).exists():
        messages.warning(
            request,
            "An edit or deletion request for this session is already "
            "awaiting Adviser review. Please wait for the existing "
            "request to be reviewed before submitting another."
        )
        return redirect("session_management")

    if request.method == "POST":
        form = AttendanceSessionRequestForm(request.POST)

        if form.is_valid():
            try:
                with transaction.atomic():
                    session_request = form.save(commit=False)
                    session_request.request_type = "EDIT"
                    session_request.session = session
                    session_request.requested_by = request.user
                    session_request.approval_status = "PENDING"
                    session_request.reviewed_by = None
                    session_request.date_reviewed = None
                    session_request.save()

                messages.success(
                    request,
                    f"Your edit request for '{session.title}' has been "
                    "submitted successfully. The existing session details "
                    "will remain unchanged until the Adviser approves "
                    "the request."
                )

                return redirect("session_management")

            except IntegrityError:
                messages.error(
                    request,
                    "The edit request could not be saved because of a "
                    "database conflict. Please check whether another "
                    "request is already pending."
                )
    else:
        form = AttendanceSessionRequestForm(
            initial={
                "school_activity": session.school_activity_id,
                "school_year": session.school_year,
                "date": session.date,
                "scheduled_start_time": session.scheduled_start_time,
                "time_in_deadline": session.time_in_deadline,
                "expected_time_out": session.expected_time_out,
                "fee_settings": session.fee_settings_id,
                "remarks": session.remarks,
            }
        )

    return render(
        request,
        "edit_attendance_session_request.html",
        {
            "form": form,
            "session": session,
        }
    )


# =====================================================
# SUBMIT DELETE SESSION REQUEST
# PRESIDENT ONLY
# =====================================================

@login_required
def request_delete_attendance_session(request, session_id):
    if not can_submit_session_request(request.user):
        messages.error(
            request,
            "Access denied. Only the President can submit "
            "attendance session requests."
        )
        return redirect("attendance_dashboard")

    session = get_object_or_404(
        AttendanceSession.objects.select_related(
            "fee_settings",
            "school_activity"
        ),
        id=session_id
    )

    if session.status != "SCHEDULED":
        messages.error(
            request,
            "This attendance session cannot be deleted because "
            "only scheduled sessions are eligible for deletion."
        )
        return redirect("session_management")

    if has_recorded_attendance(session):
        messages.error(
            request,
            "This attendance session cannot be deleted because "
            "at least one student already has a recorded Time In "
            "or Time Out."
        )
        return redirect(
            "attendance_session_detail",
            session_id=session.id
        )

    if AttendanceSessionRequest.objects.filter(
        session=session,
        approval_status="PENDING"
    ).exists():
        messages.warning(
            request,
            "An edit or deletion request for this session is already "
            "awaiting Adviser review. Please wait for the existing "
            "request to be reviewed before submitting another."
        )
        return redirect("session_management")

    if request.method == "POST":
        try:
            with transaction.atomic():
                AttendanceSessionRequest.objects.create(
                    request_type="DELETE",
                    session=session,
                    school_activity=session.school_activity,
                    title=session.title,
                    school_year=session.school_year,
                    date=session.date,
                    scheduled_start_time=session.scheduled_start_time,
                    time_in_deadline=session.time_in_deadline,
                    expected_time_out=session.expected_time_out,
                    fee_settings=session.fee_settings,
                    remarks=session.remarks,
                    requested_by=request.user,
                    approval_status="PENDING",
                )

            messages.success(
                request,
                f"Your deletion request for '{session.title}' has been "
                "submitted successfully. The session will remain available "
                "until the Adviser reviews and approves the request."
            )

            return redirect("session_management")

        except IntegrityError:
            messages.error(
                request,
                "The deletion request could not be saved because "
                "another request may already be pending."
            )

    return render(
        request,
        "request_delete_attendance_session.html",
        {"session": session}
    )


# =====================================================
# ADVISER - SESSION APPROVALS
# =====================================================

@login_required
@group_required("Adviser")
def session_approvals(request):
    requests_list = AttendanceSessionRequest.objects.select_related(
        "session",
        "requested_by",
        "reviewed_by",
        "fee_settings",
        "school_activity"
    ).all()

    context = {
        "requests": requests_list,
        "pending_count": requests_list.filter(
            approval_status="PENDING"
        ).count(),
        "approved_count": requests_list.filter(
            approval_status="APPROVED"
        ).count(),
        "rejected_count": requests_list.filter(
            approval_status="REJECTED"
        ).count(),
    }

    return render(
        request,
        "session_approvals.html",
        context
    )


# =====================================================
# ADVISER - REVIEW ATTENDANCE SESSION REQUEST
# =====================================================


@login_required
@group_required("Adviser")
def review_attendance_session_request(request, request_id):

    session_request = get_object_or_404(
        AttendanceSessionRequest.objects.select_related(
            "session",
            "requested_by",
            "reviewed_by",
            "fee_settings",
            "school_activity"
        ),
        id=request_id
    )

    if session_request.requested_by_id == request.user.id:
        messages.error(
            request,
            "You cannot approve or reject your own attendance "
            "session request."
        )
        return redirect("session_approvals")

    if request.method == "POST":

        decision = request.POST.get("decision", "").upper()

        review_remarks = request.POST.get(
            "review_remarks",
            ""
        ).strip()

        if decision not in ["APPROVED", "REJECTED"]:
            messages.error(
                request,
                "Invalid review decision. Please select either "
                "Approve or Reject."
            )
            return redirect(
                "review_attendance_session_request",
                request_id=session_request.id
            )

        try:
            with transaction.atomic():

                locked_request = (
                    AttendanceSessionRequest.objects
                    .select_for_update()
                    .select_related(
                        "session",
                        "fee_settings",
                        "school_activity"
                    )
                    .get(id=request_id)
                )

                if locked_request.approval_status != "PENDING":
                    messages.warning(
                        request,
                        "This attendance session request has already "
                        "been reviewed. No further action is necessary."
                    )
                    return redirect("session_approvals")

                if locked_request.requested_by_id == request.user.id:
                    messages.error(
                        request,
                        "You cannot approve or reject your own "
                        "attendance session request."
                    )
                    return redirect("session_approvals")

                # ==========================================
                # APPROVAL VALIDATION
                # ==========================================

                if decision == "APPROVED":

                    if locked_request.request_type in ["ADD", "EDIT"]:

                        is_valid_activity, activity_error = (
                            validate_school_activity_for_session(
                                locked_request.school_activity,
                                locked_request.school_year,
                                locked_request.date
                            )
                        )

                        if not is_valid_activity:
                            messages.error(
                                request,
                                "Approval cannot proceed. "
                                + activity_error
                            )
                            return redirect("session_approvals")

                        # Check for another session using the same
                        # School Activity and attendance date.
                        existing_sessions = AttendanceSession.objects.filter(
                            school_activity=locked_request.school_activity,
                            date=locked_request.date
                        )

                        if locked_request.request_type == "EDIT":
                            existing_sessions = existing_sessions.exclude(
                                pk=locked_request.session_id
                            )

                        if existing_sessions.exists():
                            messages.error(
                                request,
                                "Approval cannot proceed because another "
                                "attendance session already exists for "
                                "this School Activity on the selected date."
                            )
                            return redirect("session_approvals")

                        # Validate current effective fee settings.
                        active_fee_settings = get_active_fee_settings(
                            school_year=locked_request.school_year,
                            effective_on=locked_request.date
                        )

                        if not active_fee_settings:
                            messages.error(
                                request,
                                "Approval cannot proceed because there are "
                                "no approved fee settings effective for "
                                "the selected school year and session date."
                            )
                            return redirect("session_approvals")

                        if (
                            not locked_request.fee_settings_id
                            or locked_request.fee_settings_id
                            != active_fee_settings.id
                        ):
                            messages.error(
                                request,
                                "Approval cannot proceed because this "
                                "request uses outdated fee settings. "
                                "Please ask the President to submit a "
                                "new session request using the latest "
                                "effective approved fee settings."
                            )
                            return redirect("session_approvals")

                    # ======================================
                    # APPROVE ADD REQUEST
                    # ======================================

                    if locked_request.request_type == "ADD":

                        new_session = AttendanceSession.objects.create(
                            school_activity=locked_request.school_activity,
                            title=locked_request.title,
                            school_year=locked_request.school_year,
                            date=locked_request.date,
                            scheduled_start_time=(
                                locked_request.scheduled_start_time
                            ),
                            time_in_deadline=(
                                locked_request.time_in_deadline
                            ),
                            expected_time_out=(
                                locked_request.expected_time_out
                            ),
                            fee_settings=locked_request.fee_settings,
                            remarks=locked_request.remarks,
                            status="SCHEDULED",
                            created_by=locked_request.requested_by,
                        )

                        memberships = memberships_in_school(
                            new_session.school_year,
                            new_session.date
                        )

                        attendance_records = [
                            AttendanceRecord(
                                session=new_session,
                                member=membership.member,
                                status="INCOMPLETE"
                            )
                            for membership in memberships
                        ]

                        if attendance_records:
                            AttendanceRecord.objects.bulk_create(
                                attendance_records,
                                ignore_conflicts=True
                            )

                    # ======================================
                    # APPROVE EDIT REQUEST
                    # ======================================

                    elif locked_request.request_type == "EDIT":

                        if not locked_request.session_id:
                            messages.error(
                                request,
                                "The original attendance session could "
                                "not be identified. This request cannot "
                                "be approved."
                            )
                            return redirect("session_approvals")

                        session = (
                            AttendanceSession.objects
                            .select_for_update()
                            .filter(id=locked_request.session_id)
                            .first()
                        )

                        if not session:
                            messages.error(
                                request,
                                "The original attendance session no "
                                "longer exists. This request cannot "
                                "be approved."
                            )
                            return redirect("session_approvals")

                        if session.status != "SCHEDULED":
                            messages.error(
                                request,
                                "This request cannot be approved because "
                                "only scheduled attendance sessions "
                                "can be edited."
                            )
                            return redirect("session_approvals")

                        if has_recorded_attendance(session):
                            messages.error(
                                request,
                                "This request cannot be approved because "
                                "attendance has already been recorded "
                                "for this session."
                            )
                            return redirect("session_approvals")

                        session.school_activity = (
                            locked_request.school_activity
                        )
                        session.title = locked_request.title
                        session.school_year = locked_request.school_year
                        session.date = locked_request.date

                        session.scheduled_start_time = (
                            locked_request.scheduled_start_time
                        )

                        session.time_in_deadline = (
                            locked_request.time_in_deadline
                        )

                        session.expected_time_out = (
                            locked_request.expected_time_out
                        )

                        session.fee_settings = locked_request.fee_settings
                        session.remarks = locked_request.remarks

                        session.save()

                        sync_session_attendance(session)

                    # ======================================
                    # APPROVE DELETE REQUEST
                    # ======================================

                    elif locked_request.request_type == "DELETE":

                        if not locked_request.session_id:
                            messages.error(
                                request,
                                "The original attendance session could "
                                "not be identified. This request cannot "
                                "be approved."
                            )
                            return redirect("session_approvals")

                        session = (
                            AttendanceSession.objects
                            .select_for_update()
                            .filter(id=locked_request.session_id)
                            .first()
                        )

                        if not session:
                            messages.error(
                                request,
                                "The original attendance session no "
                                "longer exists. This request cannot "
                                "be approved."
                            )
                            return redirect("session_approvals")

                        if session.status != "SCHEDULED":
                            messages.error(
                                request,
                                "This request cannot be approved because "
                                "only scheduled sessions can be deleted."
                            )
                            return redirect("session_approvals")

                        if has_recorded_attendance(session):
                            messages.error(
                                request,
                                "This request cannot be approved because "
                                "attendance has already been recorded "
                                "for this session."
                            )
                            return redirect("session_approvals")

                        session.delete()

                    else:
                        messages.error(
                            request,
                            "The attendance session request contains an "
                            "unrecognized request type. No changes "
                            "were made."
                        )
                        return redirect("session_approvals")

                # ==========================================
                # SAVE REVIEW RESULT
                # ==========================================

                locked_request.approval_status = decision
                locked_request.review_remarks = review_remarks
                locked_request.reviewed_by = request.user
                locked_request.date_reviewed = timezone.now()

                locked_request.save(
                    update_fields=[
                        "approval_status",
                        "review_remarks",
                        "reviewed_by",
                        "date_reviewed",
                    ]
                )

        except IntegrityError:
            messages.error(
                request,
                "The attendance session request could not be processed "
                "because it conflicts with an existing database record. "
                "No changes were saved. Please review the existing "
                "attendance sessions."
            )
            return redirect("session_approvals")

        if decision == "APPROVED":
            messages.success(
                request,
                "The attendance session request has been approved "
                "successfully. The requested changes have been applied."
            )
        else:
            messages.success(
                request,
                "The attendance session request has been rejected. "
                "The requested changes were not applied."
            )

        return redirect("session_approvals")

    return render(
        request,
        "review_attendance_session_request.html",
        {
            "session_request": session_request
        }
    )

    session_request = get_object_or_404(
        AttendanceSessionRequest.objects.select_related(
            "session",
            "requested_by",
            "reviewed_by",
            "fee_settings",
            "school_activity"
        ),
        id=request_id
    )

    if session_request.requested_by_id == request.user.id:
        messages.error(
            request,
            "You cannot approve or reject your own attendance "
            "session request."
        )
        return redirect("session_approvals")

    if request.method == "POST":
        decision = request.POST.get("decision", "").upper()
        review_remarks = request.POST.get(
            "review_remarks",
            ""
        ).strip()

        if decision not in ["APPROVED", "REJECTED"]:
            messages.error(
                request,
                "Invalid review decision. Please select either "
                "Approve or Reject."
            )
            return redirect(
                "review_attendance_session_request",
                request_id=session_request.id
            )

        with transaction.atomic():
            locked_request = (
                AttendanceSessionRequest.objects
                .select_for_update()
                .select_related(
                    "session",
                    "fee_settings",
                    "school_activity"
                )
                .get(id=request_id)
            )

            if locked_request.approval_status != "PENDING":
                messages.warning(
                    request,
                    "This attendance session request has already been "
                    "reviewed. No further action is necessary."
                )
                return redirect("session_approvals")

            if locked_request.requested_by_id == request.user.id:
                messages.error(
                    request,
                    "You cannot approve or reject your own attendance "
                    "session request."
                )
                return redirect("session_approvals")

            # VALIDATE THE SCHOOL ACTIVITY

            if (
                decision == "APPROVED"
                and locked_request.request_type in ["ADD", "EDIT"]
            ):
                is_valid_activity, activity_error = (
                    validate_school_activity_for_session(
                        locked_request.school_activity,
                        locked_request.school_year,
                        locked_request.date
                    )
                )

                if not is_valid_activity:
                    messages.error(
                        request,
                        "Approval cannot proceed. " + activity_error
                    )
                    return redirect("session_approvals")

            # VALIDATE CURRENT EFFECTIVE FEE SETTINGS

            if (
                decision == "APPROVED"
                and locked_request.request_type in ["ADD", "EDIT"]
            ):
                active_fee_settings = get_active_fee_settings(
                    school_year=locked_request.school_year,
                    effective_on=locked_request.date,
                )

                if not active_fee_settings:
                    messages.error(
                        request,
                        "Approval cannot proceed because there are no "
                        "approved fee settings effective for the selected "
                        "school year and session date. Please ask the "
                        "President to submit a new request after the "
                        "appropriate fee proposal has been approved."
                    )
                    return redirect("session_approvals")

                if (
                    not locked_request.fee_settings_id
                    or locked_request.fee_settings_id != active_fee_settings.id
                ):
                    messages.error(
                        request,
                        "Approval cannot proceed because this request "
                        "uses outdated fee settings. Please ask the "
                        "President to submit a new session request using "
                        "the latest effective approved fee settings."
                    )
                    return redirect("session_approvals")

            # APPROVE SESSION REQUEST

            if decision == "APPROVED":

                if locked_request.request_type == "ADD":
                    new_session = AttendanceSession.objects.create(
                        school_activity=locked_request.school_activity,
                        title=locked_request.title,
                        school_year=locked_request.school_year,
                        date=locked_request.date,
                        scheduled_start_time=(
                            locked_request.scheduled_start_time
                        ),
                        time_in_deadline=(
                            locked_request.time_in_deadline
                        ),
                        expected_time_out=(
                            locked_request.expected_time_out
                        ),
                        fee_settings=locked_request.fee_settings,
                        remarks=locked_request.remarks,
                        status="SCHEDULED",
                        created_by=locked_request.requested_by,
                    )

                    memberships = memberships_in_school(
                        new_session.school_year,
                        new_session.date
                    )

                    attendance_records = [
                        AttendanceRecord(
                            session=new_session,
                            member=membership.member,
                            status="INCOMPLETE"
                        )
                        for membership in memberships
                    ]

                    if attendance_records:
                        AttendanceRecord.objects.bulk_create(
                            attendance_records,
                            ignore_conflicts=True
                        )

                elif locked_request.request_type == "EDIT":
                    if not locked_request.session_id:
                        messages.error(
                            request,
                            "The original attendance session could not "
                            "be identified. This request cannot be approved."
                        )
                        return redirect("session_approvals")

                    session = AttendanceSession.objects.select_for_update().filter(
                        id=locked_request.session_id
                    ).first()

                    if not session:
                        messages.error(
                            request,
                            "The original attendance session no longer "
                            "exists. This request cannot be approved."
                        )
                        return redirect("session_approvals")

                    if session.status != "SCHEDULED":
                        messages.error(
                            request,
                            "This request cannot be approved because "
                            "only scheduled attendance sessions can be edited."
                        )
                        return redirect("session_approvals")

                    if has_recorded_attendance(session):
                        messages.error(
                            request,
                            "This request cannot be approved because "
                            "attendance has already been recorded "
                            "for this session."
                        )
                        return redirect("session_approvals")

                    session.school_activity = locked_request.school_activity
                    session.title = locked_request.title
                    session.school_year = locked_request.school_year
                    session.date = locked_request.date
                    session.scheduled_start_time = (
                        locked_request.scheduled_start_time
                    )
                    session.time_in_deadline = (
                        locked_request.time_in_deadline
                    )
                    session.expected_time_out = (
                        locked_request.expected_time_out
                    )
                    session.fee_settings = locked_request.fee_settings
                    session.remarks = locked_request.remarks
                    session.save()

                    sync_session_attendance(session)

                elif locked_request.request_type == "DELETE":
                    if not locked_request.session_id:
                        messages.error(
                            request,
                            "The original attendance session could "
                            "not be identified. This request cannot "
                            "be approved."
                        )
                        return redirect("session_approvals")

                    session = AttendanceSession.objects.select_for_update().filter(
                        id=locked_request.session_id
                    ).first()

                    if not session:
                        messages.error(
                            request,
                            "The original attendance session no longer "
                            "exists. This request cannot be approved."
                        )
                        return redirect("session_approvals")

                    if session.status != "SCHEDULED":
                        messages.error(
                            request,
                            "This request cannot be approved because "
                            "only scheduled sessions can be deleted."
                        )
                        return redirect("session_approvals")

                    if has_recorded_attendance(session):
                        messages.error(
                            request,
                            "This request cannot be approved because "
                            "attendance has already been recorded "
                            "for this session."
                        )
                        return redirect("session_approvals")

                    session.delete()

                else:
                    messages.error(
                        request,
                        "The attendance session request contains an "
                        "unrecognized request type. No changes were made."
                    )
                    return redirect("session_approvals")

            # SAVE REQUEST REVIEW RESULT

            locked_request.approval_status = decision
            locked_request.review_remarks = review_remarks
            locked_request.reviewed_by = request.user
            locked_request.date_reviewed = timezone.now()

            locked_request.save(
                update_fields=[
                    "approval_status",
                    "review_remarks",
                    "reviewed_by",
                    "date_reviewed",
                ]
            )

        if decision == "APPROVED":
            messages.success(
                request,
                "The attendance session request has been approved "
                "successfully. The requested changes have been applied."
            )
        else:
            messages.success(
                request,
                "The attendance session request has been rejected. "
                "The requested changes were not applied."
            )

        return redirect("session_approvals")

    return render(
        request,
        "review_attendance_session_request.html",
        {"session_request": session_request}
    )


# =====================================================
# ATTENDANCE SESSION DETAILS
# =====================================================

@login_required
def attendance_session_detail(request, session_id):
    session = get_object_or_404(
        AttendanceSession.objects.select_related(
            "created_by",
            "fee_settings",
            "school_activity"
        ),
        id=session_id
    )

    with transaction.atomic():
        added_count = sync_session_attendance(session)

    if added_count:
        messages.success(
            request,
            f"Attendance list updated successfully. {added_count} "
            f"eligible student(s) for {session.school_year} were "
            "automatically added to this session. Their attendance "
            "status is currently marked as Incomplete until Time In "
            "is recorded."
        )

    attendance_records = AttendanceRecord.objects.filter(
        session=session
    ).select_related(
        "member"
    ).order_by(
        "member__last_name",
        "member__first_name"
    )

    context = {
        "session": session,
        "attendance_records": attendance_records,
        "total_records": attendance_records.count(),
        "present_count": attendance_records.filter(
            status="PRESENT"
        ).count(),
        "late_count": attendance_records.filter(
            status="LATE"
        ).count(),
        "absent_count": attendance_records.filter(
            status="ABSENT"
        ).count(),
        "incomplete_count": attendance_records.filter(
            status="INCOMPLETE"
        ).count(),
        "total_fines": sum(
            attendance_records.values_list("total_fine", flat=True)
        ),
    }

    return render(
        request,
        "attendance_session_detail.html",
        context
    )


# =====================================================
# ADD STUDENT TO ATTENDANCE SESSION
# =====================================================

@login_required
def add_attendance_record(request, session_id):
    session = get_object_or_404(
        AttendanceSession,
        id=session_id
    )

    if session.status not in ["SCHEDULED", "ONGOING"]:
        messages.error(
            request,
            "This attendance session is closed or inactive. "
            "Students can no longer be added to its attendance list."
        )
        return redirect(
            "attendance_session_detail",
            session_id=session.id
        )

    if request.method == "POST":
        form = AttendanceRecordForm(
            request.POST,
            session=session
        )

        if form.is_valid():
            attendance_record = form.save(commit=False)
            attendance_record.session = session
            attendance_record.status = "INCOMPLETE"
            attendance_record.save()

            messages.success(
                request,
                f"{attendance_record.member.first_name} "
                f"{attendance_record.member.last_name} was successfully "
                "added to the attendance list. The student's status "
                "is currently Incomplete until Time In is recorded."
            )

            return redirect(
                "attendance_session_detail",
                session_id=session.id
            )
    else:
        form = AttendanceRecordForm(session=session)

    return render(
        request,
        "add_attendance_record.html",
        {"form": form, "session": session}
    )


# =====================================================
# QR CODE SCANNER PAGE
# =====================================================

@login_required
def qr_attendance_scanner(request, session_id):
    session = get_object_or_404(
        AttendanceSession.objects.select_related(
            "created_by",
            "fee_settings"
        ),
        id=session_id
    )

    if session.status not in ["SCHEDULED", "ONGOING"]:
        messages.error(
            request,
            "The QR scanner is unavailable because this attendance "
            "session is closed or inactive."
        )

        return redirect(
            "attendance_session_detail",
            session_id=session.id
        )

    context = {
        "session": session,
    }

    return render(
        request,
        "attendance_qr_scanner.html",
        context
    )


# =====================================================
# QR CODE ATTENDANCE SCANNING
# =====================================================

@login_required
@require_POST
def scan_attendance_qr(request, session_id):
    student_id = request.POST.get("student_id", "").strip()
    action = request.POST.get("action", "").strip().upper()

    if not student_id:
        return JsonResponse({
            "success": False,
            "message": (
                "No Student ID Number was received. Please scan "
                "the student's QR code again."
            )
        }, status=400)

    if action not in ["TIME_IN", "TIME_OUT"]:
        return JsonResponse({
            "success": False,
            "message": (
                "Invalid attendance action. Please select either "
                "Time In or Time Out."
            )
        }, status=400)

    session = get_object_or_404(
        AttendanceSession.objects.select_related("fee_settings"),
        id=session_id
    )

    if session.status not in ["SCHEDULED", "ONGOING"]:
        return JsonResponse({
            "success": False,
            "message": (
                "Attendance cannot be recorded because this session "
                "is closed or inactive."
            )
        }, status=400)

    if timezone.localdate() != session.date:
        return JsonResponse({
            "success": False,
            "message": (
                "Attendance scanning is only allowed on the scheduled "
                "session date: "
                f"{session.date.strftime('%B %d, %Y')}."
            )
        }, status=400)

    student = Member.objects.filter(
        student_id_number=student_id
    ).first()

    if not student:
        return JsonResponse({
            "success": False,
            "message": (
                f"No student record was found for Student ID Number "
                f"{student_id}. Please verify the QR code or student ID."
            )
        }, status=404)

    current_time = timezone.localtime()
    fine_result = None

    with transaction.atomic():
        attendance_record = AttendanceRecord.objects.select_for_update().filter(
            session=session,
            member=student
        ).first()

        if not attendance_record:
            return JsonResponse({
                "success": False,
                "message": (
                    f"{student.first_name} {student.last_name} "
                    "does not have an attendance record for this session. "
                    "Please verify the student's Annual Membership "
                    "and eligibility for this session."
                )
            }, status=404)

        if action == "TIME_IN":

            if attendance_record.time_in:
                return JsonResponse({
                    "success": False,
                    "message": (
                        f"Time In has already been recorded for "
                        f"{student.first_name} {student.last_name} "
                        f"({student.student_id_number}). No duplicate "
                        "Time In was recorded."
                    )
                }, status=409)

            attendance_record.time_in = current_time
            attendance_record.time_in_method = "QR"

            if current_time.time() > session.time_in_deadline:
                attendance_record.status = "LATE"
            else:
                attendance_record.status = "PRESENT"

            attendance_record.save(
                update_fields=[
                    "time_in",
                    "time_in_method",
                    "status",
                    "date_updated",
                ]
            )

            # Immediately assess Late Time-In fine.
            fine_result = assess_attendance_record_fines(
                attendance_record,
                include_missing=False
            )

            if session.status == "SCHEDULED":
                session.status = "ONGOING"
                session.save(update_fields=["status"])

            recorded_action = "Time In"

        else:

            if not attendance_record.time_in:
                return JsonResponse({
                    "success": False,
                    "message": (
                        f"Time In has not yet been recorded for "
                        f"{student.first_name} {student.last_name}. "
                        "Please record Time In before attempting "
                        "Time Out."
                    )
                }, status=400)

            if attendance_record.time_out:
                return JsonResponse({
                    "success": False,
                    "message": (
                        f"Time Out has already been recorded for "
                        f"{student.first_name} {student.last_name} "
                        f"({student.student_id_number}). No duplicate "
                        "Time Out was recorded."
                    )
                }, status=409)

            if current_time <= attendance_record.time_in:
                return JsonResponse({
                    "success": False,
                    "message": (
                        "Time Out cannot be recorded because the current "
                        "time is not later than the student's recorded "
                        "Time In."
                    )
                }, status=400)

            attendance_record.time_out = current_time
            attendance_record.time_out_method = "QR"

            attendance_record.save(
                update_fields=[
                    "time_out",
                    "time_out_method",
                    "date_updated",
                ]
            )

            # Immediately assess Early Time-Out fine.
            # Existing Late Time-In fine is preserved.
            fine_result = assess_attendance_record_fines(
                attendance_record,
                include_missing=False
            )

            recorded_action = "Time Out"

    return JsonResponse({
        "success": True,
        "message": (
            f"{recorded_action} successfully recorded for "
            f"{student.first_name} {student.last_name} "
            f"({student.student_id_number}) at "
            f"{timezone.localtime().strftime('%I:%M:%S %p')}."
        ),
        "student_name": (
            f"{student.first_name} {student.last_name}"
        ),
        "student_id": student.student_id_number,
        "action": action,
        "recorded_time": timezone.localtime().strftime("%I:%M:%S %p"),
        "total_fine": str(fine_result["total_fine"]) if fine_result else "0.00",
    })


# =====================================================
# MANUAL TIME IN
# =====================================================

@login_required
@require_POST
def manual_time_in(request, record_id):
    with transaction.atomic():
        attendance_record = get_object_or_404(
            AttendanceRecord.objects.select_for_update().select_related(
                "session",
                "member"
            ),
            id=record_id
        )

        session = attendance_record.session
        student = attendance_record.member

        student_name = (
            f"{student.first_name} {student.last_name}"
        )

        student_reference = (
            f"{student_name} ({student.student_id_number})"
        )

        if session.status not in ["SCHEDULED", "ONGOING"]:
            messages.error(
                request,
                f"Time In could not be recorded for {student_reference}. "
                "This attendance session is already closed or inactive."
            )
            return redirect(
                "attendance_session_detail",
                session_id=session.id
            )

        if attendance_record.time_in:
            messages.warning(
                request,
                f"No changes were made. Time In has already been recorded "
                f"for {student_reference} at "
                f"{timezone.localtime(attendance_record.time_in).strftime('%I:%M:%S %p')}."
            )
            return redirect(
                "attendance_session_detail",
                session_id=session.id
            )

        if timezone.localdate() != session.date:
            messages.error(
                request,
                f"Time In could not be recorded for {student_reference}. "
                f"Attendance can only be recorded on the scheduled "
                f"session date ({session.date.strftime('%B %d, %Y')})."
            )
            return redirect(
                "attendance_session_detail",
                session_id=session.id
            )

        current_time = timezone.localtime()

        attendance_record.time_in = current_time
        attendance_record.time_in_method = "MANUAL"

        if current_time.time() > session.time_in_deadline:
            attendance_record.status = "LATE"
            attendance_status = "Late"
        else:
            attendance_record.status = "PRESENT"
            attendance_status = "Present"

        attendance_record.save(
            update_fields=[
                "time_in",
                "time_in_method",
                "status",
                "date_updated",
            ]
        )

        # Immediately assess Late Time-In fine.
        fine_result = assess_attendance_record_fines(
            attendance_record,
            include_missing=False
        )

        if session.status == "SCHEDULED":
            session.status = "ONGOING"
            session.save(update_fields=["status"])

    messages.success(
        request,
        f"Time In successfully recorded for {student_reference} "
        f"at {current_time.strftime('%I:%M:%S %p')}. "
        f"Attendance status: {attendance_status}. "
        f"Current total fine: ₱{fine_result['total_fine']}."
    )

    return redirect(
        "attendance_session_detail",
        session_id=session.id
    )


# =====================================================
# MANUAL TIME OUT
# =====================================================

@login_required
@require_POST
def manual_time_out(request, record_id):
    with transaction.atomic():
        attendance_record = get_object_or_404(
            AttendanceRecord.objects.select_for_update().select_related(
                "session",
                "member"
            ),
            id=record_id
        )

        session = attendance_record.session
        student = attendance_record.member

        student_name = (
            f"{student.first_name} {student.last_name}"
        )

        student_reference = (
            f"{student_name} ({student.student_id_number})"
        )

        if session.status not in ["SCHEDULED", "ONGOING"]:
            messages.error(
                request,
                f"Time Out could not be recorded for {student_reference}. "
                "This attendance session is already closed or inactive."
            )
            return redirect(
                "attendance_session_detail",
                session_id=session.id
            )

        if not attendance_record.time_in:
            messages.error(
                request,
                f"Time Out could not be recorded for {student_reference} "
                "because no Time In has been recorded yet. "
                "Please record Time In first."
            )
            return redirect(
                "attendance_session_detail",
                session_id=session.id
            )

        if attendance_record.time_out:
            messages.warning(
                request,
                f"No changes were made. Time Out has already been "
                f"recorded for {student_reference} at "
                f"{timezone.localtime(attendance_record.time_out).strftime('%I:%M:%S %p')}."
            )
            return redirect(
                "attendance_session_detail",
                session_id=session.id
            )

        current_time = timezone.localtime()

        if current_time <= attendance_record.time_in:
            messages.error(
                request,
                f"Time Out could not be recorded for {student_reference}. "
                "The recorded Time Out must be later than the student's "
                "Time In."
            )
            return redirect(
                "attendance_session_detail",
                session_id=session.id
            )

        attendance_record.time_out = current_time
        attendance_record.time_out_method = "MANUAL"

        attendance_record.save(
            update_fields=[
                "time_out",
                "time_out_method",
                "date_updated",
            ]
        )

        # Immediately assess Early Time-Out fine.
        # Existing Late Time-In fine is preserved.
        fine_result = assess_attendance_record_fines(
            attendance_record,
            include_missing=False
        )

    messages.success(
        request,
        f"Time Out successfully recorded for {student_reference} "
        f"at {current_time.strftime('%I:%M:%S %p')}. "
        f"The student's attendance time record is now complete. "
        f"Current total fine: ₱{fine_result['total_fine']}."
    )

    return redirect(
        "attendance_session_detail",
        session_id=session.id
    )
