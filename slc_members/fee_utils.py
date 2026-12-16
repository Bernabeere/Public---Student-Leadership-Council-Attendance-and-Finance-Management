
from .models import FeeSettings


def get_active_fee_settings(school_year, effective_on=None):
    """
    Returns the latest approved fee settings effective on a given date
    for the specified school year.

    Rules:
    - Only APPROVED proposals are eligible.
    - The effective date must be on or before the requested date.
    - The proposal with the latest effective date takes priority.
    - If effective dates are identical, the most recently reviewed
      proposal takes priority.
    - Returns None if no approved fee settings are effective yet.
    """

    if not school_year:
        return None

    if effective_on is None:
        from django.utils import timezone
        effective_on = timezone.localdate()

    return (
        FeeSettings.objects.filter(
            school_year=school_year,
            status="APPROVED",
            effective_date__lte=effective_on,
        )
        .order_by(
            "-effective_date",
            "-date_reviewed",
            "-date_proposed",
            "-id",
        )
        .first()
    )
