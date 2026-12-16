
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .models import (
    AnnualMembership,
    AttendanceRecord,
    AttendanceFineCharge,
)


FINE_FIELD_MAPPING = {
    "MISSING_TIME_IN": "missing_time_in_fine",
    "MISSING_TIME_OUT": "missing_time_out_fine",
    "LATE_TIME_IN": "late_time_in_fine",
    "EARLY_TIME_OUT": "early_time_out_fine",
}


def assess_attendance_record_fines(record, include_missing=False):
    """
    Assess fines for an individual attendance record.

    Fine rules:
    1. Late Time-In = assess immediately after Time-In.
    2. Early Time-Out = assess immediately after Time-Out.
    3. Missing Time-In = assess when the session is completed.
    4. Missing Time-Out = assess when the session is completed.

    Existing fine charges are preserved and never duplicated.

    include_missing:
        False = assess only fines based on recorded attendance.
        True = also assess missing Time-In and Time-Out fines.
    """

    created_count = 0

    with transaction.atomic():

        # Lock and retrieve the latest attendance record.
        record = (
            AttendanceRecord.objects
            .select_for_update()
            .select_related("session", "session__fee_settings", "member")
            .get(pk=record.pk)
        )

        session = record.session
        fee_settings = session.fee_settings

        # A student who had already stopped schooling on the
        # session date must not be charged.
        membership = AnnualMembership.objects.filter(
            member_id=record.member_id,
            school_year=session.school_year
        ).first()

        if (
            membership is not None
            and not membership.is_in_school_on(session.date)
        ):
            return {
                "created_charges": 0,
                "total_fine": record.total_fine,
                "fine_assessed": record.fine_assessed,
            }

        fine_rates = {
            "MISSING_TIME_IN": fee_settings.missing_time_in_fine,
            "MISSING_TIME_OUT": fee_settings.missing_time_out_fine,
            "LATE_TIME_IN": fee_settings.late_time_in_fine,
            "EARLY_TIME_OUT": fee_settings.early_time_out_fine,
        }

        applicable_fines = []

        # Convert timestamps to local time.
        local_time_in = (
            timezone.localtime(record.time_in).time()
            if record.time_in
            else None
        )

        local_time_out = (
            timezone.localtime(record.time_out).time()
            if record.time_out
            else None
        )

        # Missing Time-In and Time-Out are assessed only
        # when the entire attendance session is completed.
        if include_missing:

            if local_time_in is None:
                applicable_fines.append("MISSING_TIME_IN")

            if local_time_out is None:
                applicable_fines.append("MISSING_TIME_OUT")

        # Late Time-In.
        if (
            local_time_in is not None
            and local_time_in > session.time_in_deadline
        ):
            applicable_fines.append("LATE_TIME_IN")

        # Early Time-Out.
        if (
            local_time_out is not None
            and local_time_out < session.expected_time_out
        ):
            applicable_fines.append("EARLY_TIME_OUT")

        # Create individual fine charges without duplicating
        # existing charges.
        for fine_type in applicable_fines:

            amount = fine_rates[fine_type] or Decimal("0.00")

            if amount <= Decimal("0.00"):
                continue

            _, created = AttendanceFineCharge.objects.get_or_create(
                attendance_record=record,
                fine_type=fine_type,
                defaults={
                    "amount": amount,
                }
            )

            if created:
                created_count += 1

        # Retrieve all existing charges.
        # Existing charges are preserved even if attendance
        # timestamps are subsequently corrected.
        existing_charges = {
            charge.fine_type: charge.amount
            for charge in AttendanceFineCharge.objects.filter(
                attendance_record=record
            )
        }

        # Synchronize individual fine fields with actual charges.
        for fine_type, field_name in FINE_FIELD_MAPPING.items():

            setattr(
                record,
                field_name,
                existing_charges.get(
                    fine_type,
                    Decimal("0.00")
                )
            )

        # Calculate the total from individual fine charges.
        record.total_fine = sum(
            (
                getattr(record, field_name)
                for field_name in FINE_FIELD_MAPPING.values()
            ),
            Decimal("0.00")
        )

        # Only mark fully assessed when the entire session
        # is completed and missing fines have been considered.
        if include_missing:
            record.fine_assessed = True

        record.save(
            update_fields=[
                "missing_time_in_fine",
                "missing_time_out_fine",
                "late_time_in_fine",
                "early_time_out_fine",
                "total_fine",
                "fine_assessed",
                "date_updated",
            ]
        )

    return {
        "created_charges": created_count,
        "total_fine": record.total_fine,
        "fine_assessed": record.fine_assessed,
    }


def assess_attendance_fines(session):
    """
    Assess fines for all attendance records belonging to a
    completed attendance session.

    This includes:
    - Missing Time-In
    - Missing Time-Out
    - Late Time-In
    - Early Time-Out
    """

    if session.status != "COMPLETED":
        raise ValueError(
            "Missing attendance fines can only be assessed "
            "when the attendance session is completed."
        )

    created_count = 0
    assessed_records = 0

    attendance_records = AttendanceRecord.objects.filter(
        session=session
    ).only("id")

    for attendance_record in attendance_records:

        result = assess_attendance_record_fines(
            attendance_record,
            include_missing=True
        )

        created_count += result["created_charges"]
        assessed_records += 1

    return {
        "assessed_records": assessed_records,
        "created_charges": created_count,
    }
