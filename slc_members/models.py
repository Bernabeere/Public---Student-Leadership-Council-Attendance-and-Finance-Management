
from django.db import models, transaction
from django.conf import settings
from django.core.validators import MinValueValidator
from django.utils import timezone
from decimal import Decimal
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType


# ==========================================================
# STUDENT INFORMATION
# ==========================================================

class Member(models.Model):

    GENDER_CHOICES = [
        ("Male", "Male"),
        ("Female", "Female"),
    ]

    student_id_number = models.CharField(max_length=30, unique=True)
    first_name = models.CharField(max_length=100)
    middle_name = models.CharField(max_length=100, blank=True)
    last_name = models.CharField(max_length=100)
    suffix = models.CharField(max_length=20, blank=True)

    gender = models.CharField(
        max_length=10,
        choices=GENDER_CHOICES,
        blank=True
    )

    contact_number = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)

    date_created = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.student_id_number} - {self.last_name}, {self.first_name}"

    class Meta:
        ordering = ["last_name", "first_name"]
        verbose_name = "Student"
        verbose_name_plural = "Students"


# ==========================================================
# ANNUAL MEMBERSHIP
# ==========================================================

class AnnualMembership(models.Model):

    member = models.ForeignKey(
        Member,
        on_delete=models.CASCADE,
        related_name="memberships"
    )

    school_year = models.CharField(max_length=20)
    program = models.CharField(max_length=100)
    year_level = models.CharField(max_length=30)

    block_section = models.CharField(max_length=50, blank=True)

    position = models.CharField(
        max_length=100,
        default="Member"
    )

    ENROLLMENT_CHOICES = [
        ("ENROLLED", "Enrolled"),
        ("NOT_ENROLLED", "Not Enrolled"),
        ("STOPPED", "Stopped"),
    ]

    FEE_REQUIRED_STATUSES = ("ENROLLED", "STOPPED")

    enrollment_status = models.CharField(
        max_length=20,
        choices=ENROLLMENT_CHOICES,
        default="ENROLLED"
    )

    date_joined = models.DateField(
        null=True,
        blank=True
    )

    date_stopped = models.DateField(
        null=True,
        blank=True,
        verbose_name="Date Stopped"
    )

    fee_settings = models.ForeignKey(
        "FeeSettings",
        on_delete=models.PROTECT,
        related_name="annual_memberships",
        null=True,
        blank=True
    )

    membership_fee_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.00"))]
    )

    @property
    def membership_fee_required(self):
        return self.enrollment_status in self.FEE_REQUIRED_STATUSES

    def is_outside_coverage_on(self, on_date):
        return (
            self.enrollment_status == "STOPPED"
            and self.date_stopped is not None
            and on_date >= self.date_stopped
        )

    def is_in_school_on(self, on_date):

        if self.enrollment_status == "ENROLLED":
            return True

        if self.enrollment_status == "STOPPED":
            return (
                self.date_stopped is None
                or on_date < self.date_stopped
            )

        return False

    @property
    def total_membership_fee_paid(self):
        return self.membership_payments.filter(
            status="ACTIVE"
        ).aggregate(
            total=models.Sum("amount")
        )["total"] or Decimal("0.00")

    @property
    def membership_fee_balance(self):
        if not self.membership_fee_required:
            return Decimal("0.00")

        if self.membership_fee_amount is None:
            return None

        return self.membership_fee_amount - self.total_membership_fee_paid

    @property
    def membership_fee_payment_status(self):

        if not self.membership_fee_required:
            return "NOT_REQUIRED"

        if self.membership_fee_amount is None:
            return "REVIEW_REQUIRED"

        if self.total_membership_fee_paid <= Decimal("0.00"):
            return "UNPAID"

        if self.membership_fee_balance <= Decimal("0.00"):
            return "FULLY_PAID"

        return "PARTIALLY_PAID"

    def __str__(self):
        return f"{self.member.student_id_number} - {self.school_year}"

    class Meta:
        ordering = ["-school_year", "member__last_name"]
        verbose_name = "Annual Membership"
        verbose_name_plural = "Annual Memberships"
        constraints = [
            models.UniqueConstraint(
                fields=["member", "school_year"],
                name="unique_student_membership_per_year"
            )
        ]


# ==========================================================
# ANNUAL MEMBERSHIP FEE PAYMENTS
# ==========================================================

class AnnualMembershipPayment(models.Model):

    PAYMENT_METHOD_CHOICES = [
        ("CASH", "Cash"),
        ("GCASH", "GCash"),
        ("BANK_TRANSFER", "Bank Transfer"),
        ("OTHER", "Other"),
    ]

    PAYMENT_STATUS_CHOICES = [
        ("ACTIVE", "Active"),
        ("VOIDED", "Voided"),
    ]

    annual_membership = models.ForeignKey(
        AnnualMembership,
        on_delete=models.PROTECT,
        related_name="membership_payments"
    )

    receipt_number = models.CharField(
        max_length=40,
        unique=True,
        null=True,
        blank=True,
        editable=False
    )

    payment_date = models.DateField()

    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))]
    )

    payment_method = models.CharField(
        max_length=20,
        choices=PAYMENT_METHOD_CHOICES,
        default="CASH"
    )

    reference_number = models.CharField(max_length=100, blank=True)

    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="annual_membership_payments_recorded"
    )

    remarks = models.TextField(blank=True)

    date_created = models.DateTimeField(auto_now_add=True)

    status = models.CharField(
        max_length=10,
        choices=PAYMENT_STATUS_CHOICES,
        default="ACTIVE"
    )

    last_edited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="annual_membership_payments_edited",
        null=True,
        blank=True
    )

    last_edited_at = models.DateTimeField(
        null=True,
        blank=True
    )

    last_edit_reason = models.TextField(blank=True)

    voided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="annual_membership_payments_voided",
        null=True,
        blank=True
    )

    voided_at = models.DateTimeField(
        null=True,
        blank=True
    )

    void_reason = models.TextField(blank=True)

    def save(self, *args, **kwargs):
        with transaction.atomic():
            super().save(*args, **kwargs)

            if not self.receipt_number:
                receipt_number = (
                    f"SLC-MF-{self.payment_date.year}-{self.pk:06d}"
                )

                type(self).objects.filter(pk=self.pk).update(
                    receipt_number=receipt_number
                )

                self.receipt_number = receipt_number

    @property
    def member(self):
        return self.annual_membership.member

    @property
    def school_year(self):
        return self.annual_membership.school_year

    @property
    def is_voided(self):
        return self.status == "VOIDED"

    def __str__(self):
        return (
            f"{self.receipt_number or 'No Receipt Number'} - "
            f"{self.annual_membership.member.student_id_number} - "
            f"{self.annual_membership.school_year} - "
            f"{self.amount}"
        )

    class Meta:
        ordering = ["-payment_date", "-date_created"]
        verbose_name = "Annual Membership Payment"
        verbose_name_plural = "Annual Membership Payments"


# ==========================================================
# APPROVED FEE SETTINGS
# ==========================================================

class FeeSettings(models.Model):

    school_year = models.CharField(max_length=20)

    membership_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )

    missing_time_in_fine = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )

    missing_time_out_fine = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )

    late_time_in_fine = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )

    early_time_out_fine = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )

    effective_date = models.DateField()

    STATUS_CHOICES = [
        ("PENDING", "Pending Approval"),
        ("APPROVED", "Approved"),
        ("REJECTED", "Rejected"),
    ]

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="PENDING"
    )

    proposed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="fee_proposals_submitted"
    )

    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="fee_proposals_reviewed",
        null=True,
        blank=True
    )

    date_proposed = models.DateTimeField(auto_now_add=True)

    date_reviewed = models.DateTimeField(
        null=True,
        blank=True
    )

    remarks = models.TextField(blank=True)

    review_remarks = models.TextField(
        blank=True,
        verbose_name="Adviser Review Remarks"
    )

    def __str__(self):
        return f"{self.school_year} - {self.get_status_display()}"

    class Meta:
        ordering = ["-date_proposed"]
        verbose_name = "Fee Setting"
        verbose_name_plural = "Fee Settings"


# ==========================================================
# SCHOOL ACTIVITIES
# ==========================================================

class SchoolActivity(models.Model):

    title = models.CharField(
        max_length=200,
        verbose_name="School Activity Name"
    )

    school_year = models.CharField(max_length=20)

    description = models.TextField(blank=True)

    start_date = models.DateField(
        verbose_name="Activity Start Date"
    )

    end_date = models.DateField(
        verbose_name="Activity End Date"
    )

    venue = models.CharField(
        max_length=200,
        blank=True
    )

    APPROVAL_STATUS_CHOICES = [
        ("PENDING", "Pending Approval"),
        ("APPROVED", "Approved"),
        ("REJECTED", "Rejected"),
    ]

    approval_status = models.CharField(
        max_length=20,
        choices=APPROVAL_STATUS_CHOICES,
        default="PENDING"
    )

    proposed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="school_activities_proposed"
    )

    date_proposed = models.DateTimeField(auto_now_add=True)

    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="school_activities_reviewed",
        null=True,
        blank=True
    )

    date_reviewed = models.DateTimeField(
        null=True,
        blank=True
    )

    review_remarks = models.TextField(
        blank=True,
        verbose_name="Adviser Review Remarks"
    )

    date_created = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title

    class Meta:
        ordering = ["-date_proposed"]
        verbose_name = "School Activity"
        verbose_name_plural = "School Activities"


# ==========================================================
# ATTENDANCE SESSION
# ==========================================================

class AttendanceSession(models.Model):

    school_activity = models.ForeignKey(
        SchoolActivity,
        on_delete=models.PROTECT,
        related_name="attendance_sessions",
        null=True,
        blank=True
    )

    title = models.CharField(
        max_length=200,
        verbose_name="Activity or Meeting Name"
    )

    school_year = models.CharField(max_length=20)
    date = models.DateField()

    scheduled_start_time = models.TimeField()
    time_in_deadline = models.TimeField()
    expected_time_out = models.TimeField()

    fee_settings = models.ForeignKey(
        FeeSettings,
        on_delete=models.PROTECT,
        related_name="attendance_sessions",
        limit_choices_to={"status": "APPROVED"}
    )

    STATUS_CHOICES = [
        ("SCHEDULED", "Scheduled"),
        ("ONGOING", "Ongoing"),
        ("COMPLETED", "Completed"),
        ("CANCELLED", "Cancelled"),
    ]

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="SCHEDULED"
    )

    remarks = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="attendance_sessions_created"
    )

    date_created = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.title} - {self.date}"

    class Meta:
        ordering = ["-date", "-scheduled_start_time"]
        verbose_name = "Attendance Session"
        verbose_name_plural = "Attendance Sessions"
        constraints = [
            models.UniqueConstraint(
                fields=["school_activity", "date"],
                condition=models.Q(school_activity__isnull=False),
                name="unique_activity_session_per_date"
            )
        ]


# ==========================================================
# ATTENDANCE SESSION REQUEST
# ==========================================================

class AttendanceSessionRequest(models.Model):

    REQUEST_TYPE_CHOICES = [
        ("ADD", "Add Session"),
        ("EDIT", "Edit Session"),
        ("DELETE", "Delete Session"),
    ]

    request_type = models.CharField(
        max_length=10,
        choices=REQUEST_TYPE_CHOICES
    )

    session = models.ForeignKey(
        AttendanceSession,
        on_delete=models.SET_NULL,
        related_name="management_requests",
        null=True,
        blank=True
    )

    school_activity = models.ForeignKey(
        SchoolActivity,
        on_delete=models.PROTECT,
        related_name="attendance_session_requests",
        null=True,
        blank=True
    )

    title = models.CharField(max_length=200)
    school_year = models.CharField(max_length=20)
    date = models.DateField()
    scheduled_start_time = models.TimeField()
    time_in_deadline = models.TimeField()
    expected_time_out = models.TimeField()

    fee_settings = models.ForeignKey(
        FeeSettings,
        on_delete=models.PROTECT,
        related_name="attendance_session_requests",
        limit_choices_to={"status": "APPROVED"}
    )

    remarks = models.TextField(blank=True)

    APPROVAL_STATUS_CHOICES = [
        ("PENDING", "Pending Approval"),
        ("APPROVED", "Approved"),
        ("REJECTED", "Rejected"),
    ]

    approval_status = models.CharField(
        max_length=20,
        choices=APPROVAL_STATUS_CHOICES,
        default="PENDING"
    )

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="attendance_session_requests_submitted"
    )

    date_requested = models.DateTimeField(auto_now_add=True)

    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="attendance_session_requests_reviewed",
        null=True,
        blank=True
    )

    date_reviewed = models.DateTimeField(
        null=True,
        blank=True
    )

    review_remarks = models.TextField(
        blank=True,
        verbose_name="Adviser Review Remarks"
    )

    def __str__(self):
        return (
            f"{self.get_request_type_display()} - "
            f"{self.title} - "
            f"{self.get_approval_status_display()}"
        )

    class Meta:
        ordering = ["-date_requested"]
        verbose_name = "Attendance Session Request"
        verbose_name_plural = "Attendance Session Requests"
        constraints = [
            models.UniqueConstraint(
                fields=["school_activity", "date"],
                condition=models.Q(
                    school_activity__isnull=False,
                    request_type="ADD",
                    approval_status="PENDING"
                ),
                name="unique_pending_activity_session_request"
            )
        ]


# ==========================================================
# ATTENDANCE RECORD
# ==========================================================

class AttendanceRecord(models.Model):

    session = models.ForeignKey(
        AttendanceSession,
        on_delete=models.CASCADE,
        related_name="attendance_records"
    )

    member = models.ForeignKey(
        Member,
        on_delete=models.PROTECT,
        related_name="attendance_records"
    )

    time_in = models.DateTimeField(null=True, blank=True)

    TIME_IN_METHOD_CHOICES = [
        ("MANUAL", "Manual Encoding"),
        ("QR", "QR Code Scanning"),
    ]

    time_in_method = models.CharField(
        max_length=10,
        choices=TIME_IN_METHOD_CHOICES,
        blank=True
    )

    time_out = models.DateTimeField(null=True, blank=True)

    TIME_OUT_METHOD_CHOICES = [
        ("MANUAL", "Manual Encoding"),
        ("QR", "QR Code Scanning"),
    ]

    time_out_method = models.CharField(
        max_length=10,
        choices=TIME_OUT_METHOD_CHOICES,
        blank=True
    )

    STATUS_CHOICES = [
        ("PRESENT", "Present"),
        ("LATE", "Late"),
        ("ABSENT", "Absent"),
        ("INCOMPLETE", "Incomplete"),
    ]

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="INCOMPLETE"
    )

    missing_time_in_fine = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )

    missing_time_out_fine = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )

    late_time_in_fine = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )

    early_time_out_fine = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )

    total_fine = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )

    fine_assessed = models.BooleanField(default=False)

    remarks = models.TextField(blank=True)

    date_created = models.DateTimeField(auto_now_add=True)
    date_updated = models.DateTimeField(auto_now=True)

    def __str__(self):
        return (
            f"{self.member.student_id_number} - "
            f"{self.session.title} - {self.session.date}"
        )

    class Meta:
        ordering = ["member__last_name", "member__first_name"]
        verbose_name = "Attendance Record"
        verbose_name_plural = "Attendance Records"
        constraints = [
            models.UniqueConstraint(
                fields=["session", "member"],
                name="unique_attendance_per_session"
            )
        ]


# ==========================================================
# ATTENDANCE FINE CHARGES
# ==========================================================

class AttendanceFineCharge(models.Model):

    FINE_TYPE_CHOICES = [
        ("MISSING_TIME_IN", "Missing Time-In"),
        ("MISSING_TIME_OUT", "Missing Time-Out"),
        ("LATE_TIME_IN", "Late Time-In"),
        ("EARLY_TIME_OUT", "Early Time-Out"),
    ]

    attendance_record = models.ForeignKey(
        AttendanceRecord,
        on_delete=models.PROTECT,
        related_name="fine_charges"
    )

    fine_type = models.CharField(
        max_length=30,
        choices=FINE_TYPE_CHOICES
    )

    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))]
    )

    date_assessed = models.DateTimeField(auto_now_add=True)

    remarks = models.TextField(blank=True)

    @property
    def member(self):
        return self.attendance_record.member

    @property
    def school_year(self):
        return self.attendance_record.session.school_year

    @property
    def total_paid(self):
        return self.payment_allocations.filter(
            payment__status="ACTIVE"
        ).aggregate(
            total=models.Sum("amount")
        )["total"] or Decimal("0.00")

    @property
    def obligation_date(self):
        return self.attendance_record.session.date

    @property
    def is_out_of_coverage(self):

        if not hasattr(self, "_out_of_coverage"):
            membership = AnnualMembership.objects.filter(
                member_id=self.attendance_record.member_id,
                school_year=self.attendance_record.session.school_year,
            ).first()

            self._out_of_coverage = bool(
                membership
                and membership.is_outside_coverage_on(self.obligation_date)
            )

        return self._out_of_coverage

    @property
    def payable_amount(self):
        return Decimal("0.00") if self.is_out_of_coverage else self.amount

    @property
    def credited_paid(self):
        return Decimal("0.00") if self.is_out_of_coverage else self.total_paid

    @property
    def refund_amount(self):
        return self.total_paid if self.is_out_of_coverage else Decimal("0.00")

    @property
    def balance(self):
        if self.is_out_of_coverage:
            return Decimal("0.00")

        return self.amount - self.total_paid

    @property
    def payment_status(self):
        if self.is_out_of_coverage:
            return (
                "FOR_REFUND"
                if self.total_paid > Decimal("0.00")
                else "NOT_PAYABLE"
            )

        if self.total_paid <= Decimal("0.00"):
            return "UNPAID"

        if self.balance <= Decimal("0.00"):
            return "PAID"

        return "PARTIALLY_PAID"

    def __str__(self):
        return (
            f"{self.attendance_record.member.student_id_number} - "
            f"{self.get_fine_type_display()} - "
            f"{self.amount}"
        )

    class Meta:
        ordering = [
            "attendance_record__session__date",
            "attendance_record__member__last_name"
        ]
        verbose_name = "Attendance Fine Charge"
        verbose_name_plural = "Attendance Fine Charges"
        constraints = [
            models.UniqueConstraint(
                fields=["attendance_record", "fine_type"],
                name="unique_fine_type_per_attendance"
            )
        ]


# ==========================================================
# ATTENDANCE FINE PAYMENTS
# ==========================================================

class AttendanceFinePayment(models.Model):

    PAYMENT_METHOD_CHOICES = [
        ("CASH", "Cash"),
        ("GCASH", "GCash"),
        ("BANK_TRANSFER", "Bank Transfer"),
        ("OTHER", "Other"),
    ]

    PAYMENT_STATUS_CHOICES = [
        ("ACTIVE", "Active"),
        ("VOIDED", "Voided"),
    ]

    member = models.ForeignKey(
        Member,
        on_delete=models.PROTECT,
        related_name="attendance_fine_payments"
    )

    school_year = models.CharField(max_length=20)

    receipt_number = models.CharField(
        max_length=40,
        unique=True,
        null=True,
        blank=True,
        editable=False
    )

    payment_date = models.DateField()

    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))]
    )

    payment_method = models.CharField(
        max_length=20,
        choices=PAYMENT_METHOD_CHOICES,
        default="CASH"
    )

    reference_number = models.CharField(max_length=100, blank=True)

    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="attendance_fine_payments_recorded"
    )

    remarks = models.TextField(blank=True)

    date_created = models.DateTimeField(auto_now_add=True)

    status = models.CharField(
        max_length=10,
        choices=PAYMENT_STATUS_CHOICES,
        default="ACTIVE"
    )

    last_edited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="attendance_fine_payments_edited",
        null=True,
        blank=True
    )

    last_edited_at = models.DateTimeField(
        null=True,
        blank=True
    )

    last_edit_reason = models.TextField(blank=True)

    voided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="attendance_fine_payments_voided",
        null=True,
        blank=True
    )

    voided_at = models.DateTimeField(
        null=True,
        blank=True
    )

    void_reason = models.TextField(blank=True)

    def save(self, *args, **kwargs):
        with transaction.atomic():
            super().save(*args, **kwargs)

            if not self.receipt_number:
                receipt_number = (
                    f"SLC-AF-{self.payment_date.year}-{self.pk:06d}"
                )

                type(self).objects.filter(pk=self.pk).update(
                    receipt_number=receipt_number
                )

                self.receipt_number = receipt_number

    @property
    def total_allocated(self):
        return self.allocations.aggregate(
            total=models.Sum("amount")
        )["total"] or Decimal("0.00")

    @property
    def refund_amount(self):

        if self.status == "VOIDED":
            return Decimal("0.00")

        return sum(
            (
                allocation.amount
                for allocation in self.allocations.select_related(
                    "fine_charge__attendance_record__session"
                )
                if allocation.fine_charge.is_out_of_coverage
            ),
            Decimal("0.00")
        )

    @property
    def is_for_refund(self):
        return self.refund_amount > Decimal("0.00")

    @property
    def unallocated_amount(self):
        if self.status == "VOIDED":
            return Decimal("0.00")

        return self.amount - self.total_allocated

    @property
    def is_voided(self):
        return self.status == "VOIDED"

    def __str__(self):
        return (
            f"{self.receipt_number or 'No Receipt Number'} - "
            f"{self.member.student_id_number} - "
            f"{self.payment_date} - "
            f"{self.amount}"
        )

    class Meta:
        ordering = ["-payment_date", "-date_created"]
        verbose_name = "Attendance Fine Payment"
        verbose_name_plural = "Attendance Fine Payments"


# ==========================================================
# ATTENDANCE FINE PAYMENT ALLOCATIONS
# ==========================================================

class AttendanceFinePaymentAllocation(models.Model):

    payment = models.ForeignKey(
        AttendanceFinePayment,
        on_delete=models.PROTECT,
        related_name="allocations"
    )

    fine_charge = models.ForeignKey(
        AttendanceFineCharge,
        on_delete=models.PROTECT,
        related_name="payment_allocations"
    )

    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))]
    )

    date_created = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return (
            f"Payment #{self.payment_id} - "
            f"Fine #{self.fine_charge_id} - "
            f"{self.amount}"
        )

    class Meta:
        ordering = ["date_created"]
        verbose_name = "Fine Payment Allocation"
        verbose_name_plural = "Fine Payment Allocations"
        constraints = [
            models.UniqueConstraint(
                fields=["payment", "fine_charge"],
                name="unique_fine_allocation_per_payment"
            )
        ]


# ==========================================================
# LEGACY CONTRIBUTION EVENTS
# ==========================================================

class ContributionEvent(models.Model):

    STATUS_CHOICES = [
        ("OPEN", "Open for Collection"),
        ("CLOSED", "Collection Closed"),
    ]

    title = models.CharField(
        max_length=200,
        verbose_name="Contribution / Event Name"
    )

    school_year = models.CharField(max_length=20)

    description = models.TextField(blank=True)

    contribution_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
        verbose_name="Contribution Amount per Student"
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="OPEN"
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="contribution_events_created"
    )

    date_created = models.DateTimeField(auto_now_add=True)

    date_updated = models.DateTimeField(auto_now=True)

    def generate_student_obligations(self):

        if not self.pk:
            raise ValueError(
                "Save the contribution event before generating obligations."
            )

        if self.status != "OPEN":
            raise ValueError(
                "Student obligations can only be generated "
                "for an event that is open for collection."
            )

        with transaction.atomic():

            today = timezone.localdate()

            enrolled_memberships = [
                membership
                for membership in AnnualMembership.objects.filter(
                    school_year=self.school_year,
                    enrollment_status__in=["ENROLLED", "STOPPED"]
                ).select_related("member")
                if membership.is_in_school_on(today)
            ]

            created_count = 0

            for membership in enrolled_memberships:

                contribution, created = StudentContribution.objects.get_or_create(
                    contribution_event=self,
                    member=membership.member,
                    defaults={
                        "amount": self.contribution_amount
                    }
                )

                if created:
                    created_count += 1

        return created_count

    @property
    def total_students_assigned(self):
        return self.student_contributions.count()

    @property
    def total_expected(self):
        return self.student_contributions.aggregate(
            total=models.Sum("amount")
        )["total"] or Decimal("0.00")

    def __str__(self):
        return f"{self.title} - {self.school_year}"

    class Meta:
        ordering = ["-date_created"]
        verbose_name = "Contribution Event"
        verbose_name_plural = "Contribution Events"


# ==========================================================
# CONTRIBUTION EVENT REQUEST
# ==========================================================

class ContributionEventRequest(models.Model):

    title = models.CharField(
        max_length=200,
        verbose_name="Name of the Activity"
    )

    school_year = models.CharField(
        max_length=20,
        verbose_name="Academic Year"
    )

    contribution_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
        verbose_name="Amount to be Collected"
    )

    APPROVAL_STATUS_CHOICES = [
        ("PENDING", "Pending Approval"),
        ("APPROVED", "Approved"),
        ("REJECTED", "Rejected"),
    ]

    approval_status = models.CharField(
        max_length=20,
        choices=APPROVAL_STATUS_CHOICES,
        default="PENDING"
    )

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="contribution_event_requests_submitted"
    )

    date_requested = models.DateTimeField(auto_now_add=True)

    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="contribution_event_requests_reviewed",
        null=True,
        blank=True
    )

    date_reviewed = models.DateTimeField(
        null=True,
        blank=True
    )

    review_remarks = models.TextField(
        blank=True,
        verbose_name="Adviser Review Remarks"
    )

    def __str__(self):
        return (
            f"{self.title} - "
            f"{self.school_year} - "
            f"{self.contribution_amount} - "
            f"{self.get_approval_status_display()}"
        )

    class Meta:
        ordering = ["-date_requested"]
        verbose_name = "Contribution Event Request"
        verbose_name_plural = "Contribution Event Requests"


# ==========================================================
# STUDENT CONTRIBUTION OBLIGATIONS
# ==========================================================

class StudentContribution(models.Model):

    contribution_event = models.ForeignKey(
        ContributionEvent,
        on_delete=models.PROTECT,
        related_name="student_contributions",
        null=True,
        blank=True
    )

    contribution_request = models.ForeignKey(
        ContributionEventRequest,
        on_delete=models.PROTECT,
        related_name="student_contributions",
        null=True,
        blank=True
    )

    member = models.ForeignKey(
        Member,
        on_delete=models.PROTECT,
        related_name="event_contributions"
    )

    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))]
    )

    date_created = models.DateTimeField(auto_now_add=True)

    @property
    def school_year(self):

        if self.contribution_request_id:
            return self.contribution_request.school_year

        if self.contribution_event_id:
            return self.contribution_event.school_year

        return ""

    @property
    def title(self):

        if self.contribution_request_id:
            return self.contribution_request.title

        if self.contribution_event_id:
            return self.contribution_event.title

        return "Contribution"

    @property
    def total_paid(self):
        return self.contribution_payments.filter(
            status="ACTIVE"
        ).aggregate(
            total=models.Sum("amount")
        )["total"] or Decimal("0.00")

    @property
    def obligation_date(self):

        if self.contribution_request_id:
            request = self.contribution_request
            moment = request.date_reviewed or request.date_requested
        else:
            moment = self.date_created

        return timezone.localtime(moment).date() if moment else None

    @property
    def is_out_of_coverage(self):

        if not hasattr(self, "_out_of_coverage"):
            membership = AnnualMembership.objects.filter(
                member_id=self.member_id,
                school_year=self.school_year,
            ).first()

            day = self.obligation_date

            self._out_of_coverage = bool(
                membership
                and day is not None
                and membership.is_outside_coverage_on(day)
            )

        return self._out_of_coverage

    @property
    def payable_amount(self):
        return Decimal("0.00") if self.is_out_of_coverage else self.amount

    @property
    def credited_paid(self):
        return Decimal("0.00") if self.is_out_of_coverage else self.total_paid

    @property
    def refund_amount(self):
        return self.total_paid if self.is_out_of_coverage else Decimal("0.00")

    @property
    def balance(self):
        if self.is_out_of_coverage:
            return Decimal("0.00")

        return self.amount - self.total_paid

    @property
    def payment_status(self):

        if self.is_out_of_coverage:
            return (
                "FOR_REFUND"
                if self.total_paid > Decimal("0.00")
                else "NOT_PAYABLE"
            )

        if self.total_paid <= Decimal("0.00"):
            return "UNPAID"

        if self.balance <= Decimal("0.00"):
            return "PAID"

        return "PARTIALLY_PAID"

    def __str__(self):
        return (
            f"{self.member.student_id_number} - "
            f"{self.title} - "
            f"{self.amount}"
        )

    class Meta:
        ordering = [
            "member__last_name",
            "member__first_name"
        ]
        verbose_name = "Student Contribution"
        verbose_name_plural = "Student Contributions"
        constraints = [
            models.UniqueConstraint(
                fields=["contribution_event", "member"],
                condition=models.Q(contribution_event__isnull=False),
                name="unique_student_contribution_per_event"
            ),
            models.UniqueConstraint(
                fields=["contribution_request", "member"],
                condition=models.Q(contribution_request__isnull=False),
                name="unique_student_contribution_per_request"
            ),
        ]


# ==========================================================
# EVENT CONTRIBUTION PAYMENTS
# ==========================================================

class EventContributionPayment(models.Model):

    PAYMENT_METHOD_CHOICES = [
        ("CASH", "Cash"),
        ("GCASH", "GCash"),
        ("BANK_TRANSFER", "Bank Transfer"),
        ("OTHER", "Other"),
    ]

    PAYMENT_STATUS_CHOICES = [
        ("ACTIVE", "Active"),
        ("VOIDED", "Voided"),
    ]

    student_contribution = models.ForeignKey(
        StudentContribution,
        on_delete=models.PROTECT,
        related_name="contribution_payments"
    )

    receipt_number = models.CharField(
        max_length=40,
        unique=True,
        null=True,
        blank=True,
        editable=False
    )

    payment_date = models.DateField()

    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))]
    )

    payment_method = models.CharField(
        max_length=20,
        choices=PAYMENT_METHOD_CHOICES,
        default="CASH"
    )

    reference_number = models.CharField(max_length=100, blank=True)

    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="event_contribution_payments_recorded"
    )

    remarks = models.TextField(blank=True)

    date_created = models.DateTimeField(auto_now_add=True)

    status = models.CharField(
        max_length=10,
        choices=PAYMENT_STATUS_CHOICES,
        default="ACTIVE"
    )

    last_edited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="event_contribution_payments_edited",
        null=True,
        blank=True
    )

    last_edited_at = models.DateTimeField(
        null=True,
        blank=True
    )

    last_edit_reason = models.TextField(blank=True)

    voided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="event_contribution_payments_voided",
        null=True,
        blank=True
    )

    voided_at = models.DateTimeField(
        null=True,
        blank=True
    )

    void_reason = models.TextField(blank=True)

    def save(self, *args, **kwargs):
        with transaction.atomic():
            super().save(*args, **kwargs)

            if not self.receipt_number:
                receipt_number = (
                    f"SLC-EC-{self.payment_date.year}-{self.pk:06d}"
                )

                type(self).objects.filter(pk=self.pk).update(
                    receipt_number=receipt_number
                )

                self.receipt_number = receipt_number

    @property
    def member(self):
        return self.student_contribution.member

    @property
    def refund_amount(self):

        if self.status == "VOIDED":
            return Decimal("0.00")

        if self.student_contribution.is_out_of_coverage:
            return self.amount

        return Decimal("0.00")

    @property
    def is_for_refund(self):
        return self.refund_amount > Decimal("0.00")

    @property
    def contribution_event(self):
        return self.student_contribution.contribution_event

    @property
    def contribution_title(self):
        return self.student_contribution.title

    @property
    def school_year(self):
        return self.student_contribution.school_year

    @property
    def is_voided(self):
        return self.status == "VOIDED"

    def __str__(self):
        return (
            f"{self.receipt_number or 'No Receipt Number'} - "
            f"{self.member.student_id_number} - "
            f"{self.contribution_title} - "
            f"{self.amount}"
        )

    class Meta:
        ordering = ["-payment_date", "-date_created"]
        verbose_name = "Event Contribution Payment"
        verbose_name_plural = "Event Contribution Payments"


# ==========================================================
# PAYMENT AUDIT LOG
# ==========================================================

class PaymentAuditLog(models.Model):

    ACTION_CHOICES = [
        ("CREATED", "Payment Created"),
        ("EDITED", "Payment Edited"),
        ("VOIDED", "Payment Voided"),
        ("REPRINTED", "Receipt Reprinted"),
    ]

    content_type = models.ForeignKey(
        ContentType,
        on_delete=models.PROTECT,
        related_name="payment_audit_logs"
    )

    object_id = models.PositiveBigIntegerField()

    payment = GenericForeignKey(
        "content_type",
        "object_id"
    )

    action = models.CharField(
        max_length=20,
        choices=ACTION_CHOICES
    )

    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="payment_audit_actions"
    )

    date_performed = models.DateTimeField(
        default=timezone.now,
        editable=False
    )

    reason = models.TextField(blank=True)

    old_values = models.JSONField(
        default=dict,
        blank=True
    )

    new_values = models.JSONField(
        default=dict,
        blank=True
    )

    class Meta:
        ordering = ["-date_performed"]
        verbose_name = "Payment Audit Log"
        verbose_name_plural = "Payment Audit Logs"
        indexes = [
            models.Index(
                fields=["content_type", "object_id"],
                name="payment_audit_object_idx"
            ),
            models.Index(
                fields=["action", "date_performed"],
                name="payment_audit_action_idx"
            ),
        ]

    def __str__(self):
        return (
            f"{self.get_action_display()} - "
            f"{self.content_type} #{self.object_id} - "
            f"{self.performed_by} - "
            f"{self.date_performed}"
        )
