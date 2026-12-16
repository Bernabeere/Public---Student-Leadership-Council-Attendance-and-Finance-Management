
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from .models import AttendanceSession
from .fine_utils import assess_attendance_fines

logger = logging.getLogger(__name__)


# =====================================================
# ATTENDANCE SESSION COMPLETION AND FINE ASSESSMENT
# PRESIDENT AND ADVISER ONLY
# =====================================================

@login_required
@require_POST
def complete_attendance_session(request, session_id):
    """
    Completes an attendance session and automatically assesses
    all applicable attendance fines.

    Authorized groups:
    - President
    - Adviser
    """

    # -------------------------------------------------
    # CHECK USER PERMISSIONS
    # -------------------------------------------------

    authorized = (
        request.user.is_superuser
        or request.user.groups.filter(
            name__in=["President", "Adviser"]
        ).exists()
    )

    if not authorized:
        messages.error(
            request,
            "You do not have permission to complete attendance sessions."
        )

        return redirect("attendance_dashboard")

    # -------------------------------------------------
    # COMPLETE SESSION AND ASSESS FINES
    # -------------------------------------------------

    try:
        with transaction.atomic():

            session = get_object_or_404(
                AttendanceSession.objects.select_for_update().select_related(
                    "fee_settings"
                ),
                id=session_id
            )

            # Prevent repeated completion.
            if session.status == "COMPLETED":
                messages.warning(
                    request,
                    "This attendance session has already been completed "
                    "and its fines have already been assessed."
                )

                return redirect(
                    "attendance_session_detail",
                    session_id=session.id
                )

            # Cancelled sessions cannot be completed.
            if session.status == "CANCELLED":
                messages.error(
                    request,
                    "A cancelled attendance session cannot be completed."
                )

                return redirect(
                    "attendance_session_detail",
                    session_id=session.id
                )

            # Only scheduled or ongoing sessions can be completed.
            if session.status not in ["SCHEDULED", "ONGOING"]:
                messages.error(
                    request,
                    "This attendance session cannot be completed."
                )

                return redirect(
                    "attendance_session_detail",
                    session_id=session.id
                )

            # Change status first because the assessment utility
            # only processes COMPLETED sessions.
            session.status = "COMPLETED"
            session.save(update_fields=["status"])

            # Automatically calculate and save individual fine charges.
            assessment_result = assess_attendance_fines(session)

            assessed_records = assessment_result.get(
                "assessed_records",
                0
            )

            created_charges = assessment_result.get(
                "created_charges",
                0
            )

        # -------------------------------------------------
        # SUCCESS MESSAGE
        # -------------------------------------------------

        messages.success(
            request,
            (
                f"Attendance session '{session.title}' successfully "
                f"completed. Fine assessment finished for "
                f"{assessed_records} attendance record(s), "
                f"with {created_charges} individual fine charge(s) created."
            )
        )

    except Exception:
        logger.exception(
            "Failed to complete attendance session %s", session_id
        )

        messages.error(
            request,
            "The attendance session could not be completed because "
            "an error occurred during fine assessment. "
            "No partial changes were saved. Please try again or "
            "contact the system administrator."
        )

    return redirect(
        "attendance_session_detail",
        session_id=session_id
    )
