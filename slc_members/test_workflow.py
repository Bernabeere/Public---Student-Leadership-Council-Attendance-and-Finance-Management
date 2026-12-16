"""
End-to-end workflow tests.

These tests walk through the real working process of the system:
fee proposal -> approval -> members & memberships -> session request ->
approval -> attendance scanning -> completion & fines -> payments &
receipts -> contribution events -> obligations -> payments.
"""

from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (
    AnnualMembership,
    AnnualMembershipPayment,
    AttendanceFineCharge,
    AttendanceFinePayment,
    AttendanceRecord,
    AttendanceSession,
    AttendanceSessionRequest,
    ContributionEventRequest,
    EventContributionPayment,
    FeeSettings,
    Member,
    StudentContribution,
)

SCHOOL_YEAR = "2025-2026"
PROGRAM = "Bachelor of Science in Information Systems (BSIS)"


def make_user(username, group=None, **extra):
    user = User.objects.create_user(username, password="pass12345", **extra)
    if group:
        user.groups.add(Group.objects.get_or_create(name=group)[0])
    return user


class WorkflowTestCase(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.president = make_user("president", "President")
        cls.adviser = make_user("adviser", "Adviser")
        cls.treasurer = make_user("treasurer", "Treasurer")
        cls.officer = make_user("officer", "SLC Officer")
        cls.admin = make_user("administrator", "Administrator")

    def login(self, user):
        self.client.logout()
        self.client.force_login(user)

    # ---------- reusable steps ----------

    def approve_fee_settings(self):
        self.login(self.president)
        response = self.client.post(reverse("submit_fee_proposal"), {
            "school_year": SCHOOL_YEAR,
            "membership_fee": "100.00",
            "missing_time_in_fine": "20.00",
            "missing_time_out_fine": "20.00",
            "late_time_in_fine": "10.00",
            "early_time_out_fine": "10.00",
            "effective_date": "2025-06-01",
            "remarks": "Test fees",
        })
        self.assertEqual(response.status_code, 302, getattr(response, "context", None) and response.context["form"].errors)
        proposal = FeeSettings.objects.get(school_year=SCHOOL_YEAR)
        self.assertEqual(proposal.status, "PENDING")

        self.login(self.adviser)
        self.client.post(
            reverse("review_fee_proposal", args=[proposal.pk]),
            {"decision": "APPROVED", "review_remarks": "OK"},
        )
        proposal.refresh_from_db()
        self.assertEqual(proposal.status, "APPROVED")
        return proposal

    def add_member(self, student_id, first, last):
        self.login(self.officer)
        response = self.client.post(reverse("add_student"), {
            "student_id_number": student_id,
            "first_name": first,
            "middle_name": "",
            "last_name": last,
            "suffix": "",
            "gender": "Male",
            "contact_number": "09123456789",
            "email": "",
        })
        self.assertEqual(response.status_code, 302, getattr(response, "context", None) and response.context["form"].errors)
        return Member.objects.get(student_id_number=student_id)

    def enroll(self, member):
        self.login(self.officer)
        response = self.client.post(reverse("add_annual_membership"), {
            "member": member.pk,
            "school_year": SCHOOL_YEAR,
            "program": PROGRAM,
            "year_level": "First Year",
            "block_section": "Block 1",
            "block_section_other": "",
            "position": "Member",
            "position_other": "",
            "enrollment_status": "ENROLLED",
            "date_joined": "2025-08-01",
        })
        self.assertEqual(response.status_code, 302, getattr(response, "context", None) and response.context["form"].errors)
        return AnnualMembership.objects.get(member=member, school_year=SCHOOL_YEAR)

    def approved_session(self, proposal):
        today = timezone.localdate()
        self.login(self.president)
        response = self.client.post(reverse("create_attendance_session"), {
            "title": "General Assembly",
            "school_year": SCHOOL_YEAR,
            "date": today.isoformat(),
            "scheduled_start_time": "00:00",
            "time_in_deadline": "23:58",
            "expected_time_out": "00:01",
            "fee_settings": proposal.pk,
            "remarks": "",
        })
        self.assertEqual(response.status_code, 302, getattr(response, "context", None) and response.context["form"].errors)
        req = AttendanceSessionRequest.objects.get(title="General Assembly")
        self.assertEqual(req.approval_status, "PENDING")

        self.login(self.adviser)
        self.client.post(
            reverse("review_attendance_session_request", args=[req.pk]),
            {"decision": "APPROVED", "review_remarks": "Approved"},
        )
        req.refresh_from_db()
        self.assertEqual(req.approval_status, "APPROVED")
        return AttendanceSession.objects.get(title="General Assembly")


class FullAttendanceAndFinanceWorkflow(WorkflowTestCase):

    def test_full_workflow(self):
        proposal = self.approve_fee_settings()

        scanned = self.add_member("2025-0001", "Ana", "Reyes")
        absent = self.add_member("2025-0002", "Ben", "Cruz")
        m_scanned = self.enroll(scanned)
        m_absent = self.enroll(absent)

        # Membership fee is a snapshot of the approved fee settings.
        self.assertEqual(m_scanned.membership_fee_amount, Decimal("100.00"))
        self.assertEqual(m_scanned.fee_settings_id, proposal.pk)

        session = self.approved_session(proposal)

        # Attendance records are created for every enrolled member.
        self.assertEqual(
            AttendanceRecord.objects.filter(session=session).count(), 2
        )

        # Officer scans Ana in; Ben never shows up.
        self.login(self.officer)
        scan_url = reverse("scan_attendance_qr", args=[session.pk])
        r = self.client.post(scan_url, {"student_id": "2025-0001", "action": "TIME_IN"})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["success"])

        # Duplicate scan is rejected.
        r = self.client.post(scan_url, {"student_id": "2025-0001", "action": "TIME_IN"})
        self.assertEqual(r.status_code, 409)

        # Unknown student is rejected.
        r = self.client.post(scan_url, {"student_id": "9999-0000", "action": "TIME_IN"})
        self.assertEqual(r.status_code, 404)

        # Manual time-out for Ana.
        record = AttendanceRecord.objects.get(session=session, member=scanned)
        self.client.post(reverse("manual_time_out", args=[record.pk]))
        record.refresh_from_db()
        self.assertIsNotNone(record.time_in)
        self.assertIsNotNone(record.time_out)

        # The President completes the session -> fines are assessed.
        self.login(self.president)
        self.client.post(reverse("complete_attendance_session", args=[session.pk]))
        session.refresh_from_db()
        self.assertEqual(session.status, "COMPLETED")

        # Ben: missing time-in (20) + missing time-out (20).
        fines = AttendanceFineCharge.objects.filter(
            attendance_record__member=absent
        )
        self.assertEqual(
            sorted(fines.values_list("fine_type", flat=True)),
            ["MISSING_TIME_IN", "MISSING_TIME_OUT"],
        )
        self.assertEqual(sum(f.amount for f in fines), Decimal("40.00"))

        # Completing twice must not duplicate fines.
        self.client.post(reverse("complete_attendance_session", args=[session.pk]))
        self.assertEqual(AttendanceFineCharge.objects.filter(attendance_record__member=absent).count(), 2)

        # Ana: time-out recorded just now is before the 00:01 expected
        # time-out only if run right after midnight; otherwise no early fine.
        # (Her fines are checked loosely: never a missing-time fine.)
        self.assertFalse(
            AttendanceFineCharge.objects.filter(
                attendance_record__member=scanned,
                fine_type__startswith="MISSING",
            ).exists()
        )

        # Treasurer records a partial fine payment, then an overpayment is blocked.
        self.login(self.treasurer)
        charge = fines.get(fine_type="MISSING_TIME_IN")
        pay_url = reverse("record_attendance_fine_payment", args=[charge.pk])
        self.client.post(pay_url, {"amount": "5.00", "payment_method": "CASH", "remarks": "", "school_year": SCHOOL_YEAR})
        self.assertEqual(AttendanceFinePayment.objects.count(), 1)
        self.client.post(pay_url, {"amount": "500.00", "payment_method": "CASH", "remarks": "", "school_year": SCHOOL_YEAR})
        self.assertEqual(AttendanceFinePayment.objects.count(), 1)
        charge.refresh_from_db()
        self.assertEqual(charge.balance, Decimal("15.00"))

        payment = AttendanceFinePayment.objects.get()
        r = self.client.get(reverse("attendance_fine_payment_receipt", args=[payment.pk]))
        self.assertEqual(r.status_code, 200)

        # Membership payment, overpayment blocked, receipt renders.
        pay_url = reverse("record_membership_payment", args=[m_absent.pk])
        self.client.post(pay_url, {"amount": "60.00", "payment_method": "CASH", "remarks": "", "school_year": SCHOOL_YEAR})
        self.client.post(pay_url, {"amount": "60.00", "payment_method": "CASH", "remarks": "", "school_year": SCHOOL_YEAR})
        self.assertEqual(AnnualMembershipPayment.objects.count(), 1)
        payment = AnnualMembershipPayment.objects.get()
        r = self.client.get(reverse("membership_payment_receipt", args=[payment.pk]))
        self.assertEqual(r.status_code, 200)

        # Financial report renders with data.
        r = self.client.get(reverse("student_financial_report"), {"student_id": absent.pk, "school_year": SCHOOL_YEAR})
        self.assertEqual(r.status_code, 200)

        # Reports and dashboards render with data.
        self.login(self.admin)
        for name in ("dashboard", "reports", "attendance_dashboard", "members", "student_management"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.assertEqual(
            self.client.get(reverse("attendance_session_detail", args=[session.pk])).status_code, 200
        )
        self.assertEqual(
            self.client.get(reverse("export_attendance_report", args=[session.pk])).status_code, 200
        )


class ContributionEventWorkflow(WorkflowTestCase):

    def test_event_request_to_payment(self):
        proposal = self.approve_fee_settings()
        member = self.add_member("2025-0003", "Cara", "Lim")
        self.enroll(member)

        self.login(self.president)
        r = self.client.post(reverse("create_contribution_event"), {
            "title": "Foundation Day",
            "school_year": SCHOOL_YEAR,
            "contribution_amount": "50.00",
        })
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        req = ContributionEventRequest.objects.get(title="Foundation Day")

        self.login(self.adviser)
        self.client.post(
            reverse("review_contribution_event_request", args=[req.pk]),
            {"decision": "APPROVED", "review_remarks": "Go"},
        )
        # Approval creates the student obligations directly.
        contribution = StudentContribution.objects.get(
            contribution_request=req, member=member
        )
        self.assertEqual(contribution.amount, Decimal("50.00"))

        self.login(self.treasurer)
        pay_url = reverse("record_event_contribution_payment", args=[contribution.pk])
        self.client.post(pay_url, {"amount": "20.00", "payment_method": "GCASH", "remarks": "", "school_year": SCHOOL_YEAR})
        self.client.post(pay_url, {"amount": "50.00", "payment_method": "GCASH", "remarks": "", "school_year": SCHOOL_YEAR})
        self.assertEqual(EventContributionPayment.objects.count(), 1)  # overpayment blocked
        self.client.post(pay_url, {"amount": "30.00", "payment_method": "GCASH", "remarks": "", "school_year": SCHOOL_YEAR})
        self.assertEqual(EventContributionPayment.objects.count(), 2)
        payment = EventContributionPayment.objects.first()
        r = self.client.get(reverse("event_contribution_payment_receipt", args=[payment.pk]))
        self.assertEqual(r.status_code, 200)

        report = self.client.get(
            reverse("student_financial_report"),
            {"student_id": member.pk, "school_year": SCHOOL_YEAR},
        )
        self.assertEqual(report.status_code, 200)

        # The report is organised in two groups ...
        self.assertContains(report, 'id="group-obligations"')
        self.assertContains(report, 'id="group-payments"')

        # ... and now lists the contribution and its payments.
        self.assertContains(report, "Event Contribution Summary")
        self.assertContains(report, "Event Contribution Payment History")
        self.assertContains(report, "Foundation Day")
        # Fully paid, so no "Record Payment" button is offered any more.
        self.assertNotContains(report, 'data-bs-target="#contributionPaymentModal"')
        self.assertEqual(len(report.context["payment_transactions"]), 2)


class RoleAccessTests(WorkflowTestCase):

    def test_anonymous_users_are_sent_to_login(self):
        for name in ("dashboard", "members", "reports", "attendance_dashboard", "account_list"):
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 302, name)

    def test_officer_cannot_reach_finance_or_approvals(self):
        self.login(self.officer)
        for name in ("student_financial_report", "adviser_fee_proposals", "session_approvals",
                     "contribution_event_list", "account_list", "submit_fee_proposal"):
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 302, name)

    def test_officer_cannot_delete_students(self):
        member = self.add_member("2025-0009", "Dan", "Tan")
        self.login(self.officer)
        self.client.post(reverse("delete_student", args=[member.pk]))
        self.assertTrue(Member.objects.filter(pk=member.pk).exists())
