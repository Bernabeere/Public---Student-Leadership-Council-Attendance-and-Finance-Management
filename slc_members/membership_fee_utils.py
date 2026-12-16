
from django.core.exceptions import ValidationError

from .fee_utils import get_active_fee_settings


def apply_membership_fee_snapshot(membership, original=None):
    """
    Assigns the approved membership fee effective on the membership's
    Date Joined.

    Rules:
    - ENROLLED and STOPPED memberships require approved fee settings
      (a stopped student was enrolled earlier in the year).
    - NOT_ENROLLED memberships do not receive a fee obligation.
    - Existing payments protect the membership's financial identity.
    - Existing fee snapshots are preserved when payments exist.
    - Later fee-setting changes do not alter existing obligations.
    """

    has_payments = (
        membership.pk is not None
        and membership.membership_payments.exists()
    )

    # Protect memberships that already have payment history.
    if has_payments:
        if original is None:
            raise ValidationError(
                "The original membership record is required because "
                "this membership already has payment history."
            )

        protected_fields = [
            ("member_id", "student assignment"),
            ("school_year", "school year"),
            ("date_joined", "Date Joined"),
        ]

        for field_name, label in protected_fields:
            if getattr(membership, field_name) != getattr(original, field_name):
                raise ValidationError(
                    f"The {label} cannot be changed because this membership "
                    "already has recorded payments."
                )

        # Changing between ENROLLED and STOPPED keeps the fee, so it is
        # allowed. Moving to or from NOT ENROLLED would add or remove the
        # fee obligation, which payment history protects.
        if (
            membership.membership_fee_required
            != original.membership_fee_required
        ):
            raise ValidationError(
                "The enrollment status cannot be changed to or from "
                "NOT ENROLLED because this membership already has "
                "recorded payments."
            )

        # Preserve the original financial snapshot.
        membership.fee_settings = original.fee_settings
        membership.membership_fee_amount = original.membership_fee_amount

        return membership

    # No membership fee obligation for non-enrolled records.
    if not membership.membership_fee_required:
        membership.fee_settings = None
        membership.membership_fee_amount = None

        return membership

    # Required information for determining the applicable fee.
    if not membership.school_year or not membership.date_joined:
        raise ValidationError(
            "An enrolled membership must have a school year and Date Joined "
            "to determine its membership fee."
        )

    # Find the approved fee settings effective on Date Joined.
    fee_settings = get_active_fee_settings(
        school_year=membership.school_year,
        effective_on=membership.date_joined,
    )

    if not fee_settings:
        raise ValidationError(
            "No approved membership fee settings were effective on the "
            "selected Date Joined for this school year. The membership "
            "cannot be registered until the correct fee settings are approved."
        )

    # Save the fee settings reference and amount as a snapshot.
    membership.fee_settings = fee_settings
    membership.membership_fee_amount = fee_settings.membership_fee

    return membership
