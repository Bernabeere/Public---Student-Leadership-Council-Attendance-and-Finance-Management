
from django.urls import path

from . import (
    views,
    attendance_views,
    activity_lookup_views,
    fine_views,
    attendance_report_views,
    financial_views,
    financial_report_views,
    membership_report_views,
    reports_views,
    membership_import_views,
    payment_audit_views,
)


urlpatterns = [

    # =====================================================
    # CONSOLIDATED REPORTS
    # =====================================================

    path(
        'reports/',
        reports_views.reports,
        name='reports'
    ),

    # =====================================================
    # ATTENDANCE MONITORING
    # =====================================================

    path(
        'attendance/',
        attendance_views.attendance_dashboard,
        name='attendance_dashboard'
    ),

    # =====================================================
    # SCHOOL ACTIVITY MANAGEMENT
    # PRESIDENT ONLY
    # =====================================================

    path(
        'school-activities/',
        attendance_views.school_activity_management,
        name='school_activity_management'
    ),

    path(
        'school-activities/create/',
        attendance_views.create_school_activity,
        name='create_school_activity'
    ),

    # =====================================================
    # ADVISER - SCHOOL ACTIVITY APPROVALS
    # =====================================================

    path(
        'school-activities/approvals/',
        attendance_views.school_activity_approvals,
        name='school_activity_approvals'
    ),

    path(
        'school-activities/approvals/<int:activity_id>/',
        attendance_views.review_school_activity,
        name='review_school_activity'
    ),

    # =====================================================
    # SESSION MANAGEMENT
    # =====================================================

    path(
        'attendance/session-management/',
        attendance_views.session_management,
        name='session_management'
    ),

    path(
        'attendance/create/',
        attendance_views.create_attendance_session,
        name='create_attendance_session'
    ),

    # =====================================================
    # APPROVED SCHOOL ACTIVITY LOOKUP
    # =====================================================

    path(
        'attendance/approved-school-activities/',
        activity_lookup_views.approved_school_activities_by_year,
        name='approved_school_activities_by_year'
    ),

    path(
        'attendance/session/<int:session_id>/edit-request/',
        attendance_views.request_edit_attendance_session,
        name='request_edit_attendance_session'
    ),

    path(
        'attendance/session/<int:session_id>/delete-request/',
        attendance_views.request_delete_attendance_session,
        name='request_delete_attendance_session'
    ),

    # =====================================================
    # ADVISER - SESSION APPROVALS
    # =====================================================

    path(
        'attendance/session-approvals/',
        attendance_views.session_approvals,
        name='session_approvals'
    ),

    path(
        'attendance/session-approvals/<int:request_id>/',
        attendance_views.review_attendance_session_request,
        name='review_attendance_session_request'
    ),

    # =====================================================
    # ATTENDANCE SESSION DETAILS
    # =====================================================

    path(
        'attendance/session/<int:session_id>/',
        attendance_views.attendance_session_detail,
        name='attendance_session_detail'
    ),

    path(
        'attendance/session/<int:session_id>/export/',
        attendance_report_views.export_attendance_report,
        name='export_attendance_report'
    ),

    path(
        'attendance/session/<int:session_id>/complete/',
        fine_views.complete_attendance_session,
        name='complete_attendance_session'
    ),

    path(
        'attendance/session/<int:session_id>/add-student/',
        attendance_views.add_attendance_record,
        name='add_attendance_record'
    ),

    path(
        'attendance/session/<int:session_id>/qr-scanner/',
        attendance_views.qr_attendance_scanner,
        name='qr_attendance_scanner'
    ),

    path(
        'attendance/session/<int:session_id>/scan/',
        attendance_views.scan_attendance_qr,
        name='scan_attendance_qr'
    ),

    path(
        'attendance/record/<int:record_id>/time-in/',
        attendance_views.manual_time_in,
        name='manual_time_in'
    ),

    path(
        'attendance/record/<int:record_id>/time-out/',
        attendance_views.manual_time_out,
        name='manual_time_out'
    ),

    # =====================================================
    # STUDENT MANAGEMENT
    # =====================================================

    path(
        'student-management/',
        views.student_management,
        name='student_management'
    ),

    path(
        'student-management/<int:student_id>/',
        views.student_profile,
        name='student_profile'
    ),

    # =====================================================
    # MEMBERS MANAGEMENT
    # =====================================================

    path(
        '',
        views.members_list,
        name='members'
    ),

    path(
        'add/',
        views.add_student,
        name='add_student'
    ),

    path(
        'edit/<int:student_id>/',
        views.edit_student,
        name='edit_student'
    ),

    path(
        'delete/<int:student_id>/',
        views.delete_student,
        name='delete_student'
    ),

    path(
        'annual-membership/add/',
        views.add_annual_membership,
        name='add_annual_membership'
    ),

    path(
        'annual-membership/edit/<int:membership_id>/',
        views.edit_annual_membership,
        name='edit_annual_membership'
    ),

    path(
        'annual-membership/delete/<int:membership_id>/',
        views.delete_annual_membership,
        name='delete_annual_membership'
    ),

    path(
        'annual-membership/export/',
        membership_report_views.export_annual_membership_report,
        name='export_annual_membership_report'
    ),

    # =====================================================
    # ANNUAL MEMBERSHIP - EXCEL IMPORT
    # =====================================================

    path(
        'annual-membership/template/',
        membership_import_views.download_annual_membership_template,
        name='download_annual_membership_template'
    ),

    path(
        'annual-membership/import/',
        membership_import_views.upload_annual_membership_excel,
        name='upload_annual_membership_excel'
    ),

    path(
        'search-students/',
        views.search_students,
        name='search_students'
    ),

    # =====================================================
    # PRESIDENT - FEE PROPOSAL
    # =====================================================

    path(
        'fee-settings/propose/',
        views.submit_fee_proposal,
        name='submit_fee_proposal'
    ),

    # =====================================================
    # ADVISER - FEE PROPOSAL APPROVAL
    # =====================================================

    path(
        'fee-settings/approvals/',
        views.adviser_fee_proposals,
        name='adviser_fee_proposals'
    ),

    path(
        'fee-settings/approvals/<int:proposal_id>/',
        views.review_fee_proposal,
        name='review_fee_proposal'
    ),

    # =====================================================
    # TREASURER - FINANCIAL MANAGEMENT
    # =====================================================

    path(
        'finance/student-report/',
        financial_views.student_financial_report,
        name='student_financial_report'
    ),

    path(
        'finance/report/',
        financial_report_views.financial_filter_report,
        name='financial_filter_report'
    ),

    # =====================================================
    # TREASURER - PAYMENT RECORDING
    # =====================================================

    path(
        'finance/membership/<int:membership_id>/payment/',
        financial_views.record_membership_payment,
        name='record_membership_payment'
    ),

    path(
        'finance/attendance-fine/<int:fine_charge_id>/payment/',
        financial_views.record_attendance_fine_payment,
        name='record_attendance_fine_payment'
    ),

    path(
        'finance/event-contribution/<int:contribution_id>/payment/',
        financial_views.record_event_contribution_payment,
        name='record_event_contribution_payment'
    ),

    # =====================================================
    # PAYMENT EDITING
    # TREASURER ONLY
    # =====================================================

    path(
        'finance/membership-payment/<int:payment_id>/edit/',
        financial_views.edit_membership_payment,
        name='edit_membership_payment'
    ),

    path(
        'finance/attendance-fine-payment/<int:payment_id>/edit/',
        financial_views.edit_attendance_fine_payment,
        name='edit_attendance_fine_payment'
    ),

    path(
        'finance/event-contribution-payment/<int:payment_id>/edit/',
        financial_views.edit_event_contribution_payment,
        name='edit_event_contribution_payment'
    ),

    # =====================================================
    # PAYMENT VOIDING
    # TREASURER / ADMINISTRATOR
    # =====================================================

    path(
        'finance/membership-payment/<int:payment_id>/void/',
        financial_views.void_membership_payment,
        name='void_membership_payment'
    ),

    path(
        'finance/attendance-fine-payment/<int:payment_id>/void/',
        financial_views.void_attendance_fine_payment,
        name='void_attendance_fine_payment'
    ),

    path(
        'finance/event-contribution-payment/<int:payment_id>/void/',
        financial_views.void_event_contribution_payment,
        name='void_event_contribution_payment'
    ),

    # =====================================================
    # CENTRALIZED PAYMENT AUDIT HISTORY
    # TREASURER / ADMINISTRATOR
    # =====================================================

    path(
        'finance/audit-history/',
        payment_audit_views.all_payment_audit_history,
        name='all_payment_audit_history'
    ),

    # =====================================================
    # INDIVIDUAL PAYMENT AUDIT HISTORY
    # KEPT FOR BACKWARD COMPATIBILITY
    # =====================================================

    path(
        'finance/membership-payment/<int:payment_id>/audit/',
        financial_views.membership_payment_audit_history,
        name='membership_payment_audit_history'
    ),

    path(
        'finance/attendance-fine-payment/<int:payment_id>/audit/',
        financial_views.attendance_fine_payment_audit_history,
        name='attendance_fine_payment_audit_history'
    ),

    path(
        'finance/event-contribution-payment/<int:payment_id>/audit/',
        financial_views.event_contribution_payment_audit_history,
        name='event_contribution_payment_audit_history'
    ),

    # =====================================================
    # PAYMENT RECEIPTS
    # =====================================================

    path(
        'finance/membership-payment/<int:payment_id>/receipt/',
        financial_views.membership_payment_receipt,
        name='membership_payment_receipt'
    ),

    path(
        'finance/attendance-fine-payment/<int:payment_id>/receipt/',
        financial_views.attendance_fine_payment_receipt,
        name='attendance_fine_payment_receipt'
    ),

    path(
        'finance/event-contribution-payment/<int:payment_id>/receipt/',
        financial_views.event_contribution_payment_receipt,
        name='event_contribution_payment_receipt'
    ),

    # =====================================================
    # RECEIPT REPRINTING
    # TREASURER / ADMINISTRATOR
    # =====================================================

    path(
        'finance/membership-payment/<int:payment_id>/receipt/reprint/',
        financial_views.reprint_membership_payment_receipt,
        name='reprint_membership_payment_receipt'
    ),

    path(
        'finance/attendance-fine-payment/<int:payment_id>/receipt/reprint/',
        financial_views.reprint_attendance_fine_payment_receipt,
        name='reprint_attendance_fine_payment_receipt'
    ),

    path(
        'finance/event-contribution-payment/<int:payment_id>/receipt/reprint/',
        financial_views.reprint_event_contribution_payment_receipt,
        name='reprint_event_contribution_payment_receipt'
    ),

    # =====================================================
    # PRESIDENT - CONTRIBUTION PROPOSALS
    # =====================================================

    path(
        'finance/contribution-events/create/',
        financial_views.create_contribution_event,
        name='create_contribution_event'
    ),

    path(
        'finance/my-contribution-requests/',
        financial_views.my_contribution_event_requests,
        name='my_contribution_event_requests'
    ),

    # =====================================================
    # ADVISER - CONTRIBUTION PROPOSAL APPROVALS
    # =====================================================

    path(
        'finance/contribution-event-approvals/',
        financial_views.contribution_event_request_approvals,
        name='contribution_event_request_approvals'
    ),

    path(
        'finance/contribution-event-approvals/<int:request_id>/',
        financial_views.review_contribution_event_request,
        name='review_contribution_event_request'
    ),

    # =====================================================
    # TREASURER - EVENT CONTRIBUTION MANAGEMENT
    # =====================================================

    path(
        'finance/contribution-events/',
        financial_views.contribution_event_list,
        name='contribution_event_list'
    ),

    path(
        'finance/contribution-events/<int:event_id>/',
        financial_views.contribution_event_detail,
        name='contribution_event_detail'
    ),

    path(
        'finance/contribution-events/<int:event_id>/generate-obligations/',
        financial_views.generate_contribution_obligations,
        name='generate_contribution_obligations'
    ),

]
