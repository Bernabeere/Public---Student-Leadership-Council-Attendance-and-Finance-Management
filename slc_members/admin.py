
from django.contrib import admin

from .models import (
    Member,
    AnnualMembership,
    FeeSettings,
    AttendanceSession,
    AttendanceRecord,
    AttendanceFineCharge,
    AttendanceFinePayment,
    AttendanceFinePaymentAllocation,
)


@admin.register(Member)
class MemberAdmin(admin.ModelAdmin):

    list_display = (
        "student_id_number",
        "last_name",
        "first_name",
        "email",
        "contact_number",
    )

    search_fields = (
        "student_id_number",
        "first_name",
        "middle_name",
        "last_name",
    )

    ordering = ("last_name", "first_name")


@admin.register(AnnualMembership)
class AnnualMembershipAdmin(admin.ModelAdmin):

    list_display = (
        "member",
        "school_year",
        "program",
        "year_level",
        "position",
        "enrollment_status",
        "membership_fee_required",
        "date_joined",
    )

    list_filter = (
        "school_year",
        "program",
        "year_level",
        "position",
        "enrollment_status",
    )

    search_fields = (
        "member__student_id_number",
        "member__first_name",
        "member__last_name",
    )

    ordering = ("-school_year",)


@admin.register(FeeSettings)
class FeeSettingsAdmin(admin.ModelAdmin):

    list_display = (
        "school_year",
        "membership_fee",
        "status",
        "proposed_by",
        "reviewed_by",
        "date_proposed",
        "date_reviewed",
    )

    list_filter = (
        "school_year",
        "status",
    )

    search_fields = (
        "school_year",
        "proposed_by__username",
        "reviewed_by__username",
    )

    readonly_fields = (
        "date_proposed",
        "date_reviewed",
    )

    ordering = ("-date_proposed",)


@admin.register(AttendanceSession)
class AttendanceSessionAdmin(admin.ModelAdmin):

    list_display = (
        "title",
        "school_year",
        "date",
        "scheduled_start_time",
        "time_in_deadline",
        "expected_time_out",
        "status",
        "created_by",
    )

    list_filter = (
        "school_year",
        "date",
        "status",
    )

    search_fields = (
        "title",
        "school_year",
    )

    readonly_fields = (
        "date_created",
    )

    ordering = ("-date", "-scheduled_start_time")


@admin.register(AttendanceRecord)
class AttendanceRecordAdmin(admin.ModelAdmin):

    list_display = (
        "member",
        "session",
        "time_in",
        "time_out",
        "status",
        "time_in_method",
        "time_out_method",
        "total_fine",
        "fine_assessed",
    )

    list_filter = (
        "status",
        "time_in_method",
        "time_out_method",
        "fine_assessed",
        "session__school_year",
    )

    search_fields = (
        "member__student_id_number",
        "member__first_name",
        "member__last_name",
        "session__title",
    )

    readonly_fields = (
        "date_created",
        "date_updated",
    )

    ordering = ("-session__date", "member__last_name")


@admin.register(AttendanceFineCharge)
class AttendanceFineChargeAdmin(admin.ModelAdmin):

    list_display = (
        "member",
        "attendance_record",
        "fine_type",
        "amount",
        "total_paid",
        "balance",
        "payment_status",
        "date_assessed",
    )

    list_filter = (
        "fine_type",
        "date_assessed",
        "attendance_record__session__school_year",
    )

    search_fields = (
        "attendance_record__member__student_id_number",
        "attendance_record__member__first_name",
        "attendance_record__member__last_name",
        "attendance_record__session__title",
    )

    readonly_fields = (
        "date_assessed",
    )

    ordering = ("-date_assessed",)


@admin.register(AttendanceFinePayment)
class AttendanceFinePaymentAdmin(admin.ModelAdmin):

    list_display = (
        "member",
        "school_year",
        "payment_date",
        "amount",
        "total_allocated",
        "unallocated_amount",
        "payment_method",
        "reference_number",
        "recorded_by",
    )

    list_filter = (
        "school_year",
        "payment_method",
        "payment_date",
    )

    search_fields = (
        "member__student_id_number",
        "member__first_name",
        "member__last_name",
        "reference_number",
        "recorded_by__username",
    )

    readonly_fields = (
        "date_created",
    )

    ordering = ("-payment_date", "-date_created")


@admin.register(AttendanceFinePaymentAllocation)
class AttendanceFinePaymentAllocationAdmin(admin.ModelAdmin):

    list_display = (
        "payment",
        "fine_charge",
        "amount",
        "date_created",
    )

    list_filter = (
        "date_created",
    )

    search_fields = (
        "payment__member__student_id_number",
        "payment__reference_number",
        "fine_charge__attendance_record__member__student_id_number",
    )

    readonly_fields = (
        "date_created",
    )

    ordering = ("-date_created",)
