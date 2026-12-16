"""Tests for the STOPPED enrollment status and its Date Stopped."""

import datetime
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from .membership_import_views import validate_membership_row
from .models import (
    AnnualMembership,
    AnnualMembershipPayment,
    AttendanceFineCharge,
    AttendanceRecord,
    AttendanceSession,
    ContributionEventRequest,
    EventContributionPayment,
    StudentContribution,
)
from .test_workflow import PROGRAM, SCHOOL_YEAR, WorkflowTestCase

TODAY = timezone.localdate()


class StoppedStatusTests(WorkflowTestCase):

    def setUp(self):
        self.proposal = self.approve_fee_settings()
        self.ana = self.add_member("2025-1001", "Ana", "Reyes")
        self.ben = self.add_member("2025-1002", "Ben", "Cruz")
        self.ana_membership = self.enroll(self.ana)
        self.ben_membership = self.enroll(self.ben)

    # ---------- helpers ----------

    def make_session(self, title, day):
        session = AttendanceSession.objects.create(
            title=title,
            school_year=SCHOOL_YEAR,
            date=day,
            scheduled_start_time=datetime.time(8, 0),
            time_in_deadline=datetime.time(8, 30),
            expected_time_out=datetime.time(17, 0),
            fee_settings=self.proposal,
            status="SCHEDULED",
            created_by=self.president,
        )
        for member in (self.ana, self.ben):
            AttendanceRecord.objects.create(
                session=session, member=member, status="INCOMPLETE"
            )
        return session

    def edit_status(self, membership, status, date_stopped=""):
        member = membership.member
        self.login(self.officer)
        return self.client.post(
            reverse("edit_annual_membership", args=[membership.pk]),
            {
                "student_id_number": member.student_id_number,
                "first_name": member.first_name,
                "middle_name": "",
                "last_name": member.last_name,
                "suffix": "",
                "gender": "Male",
                "contact_number": "09123456789",
                "email": "",
                "member": member.pk,
                "school_year": SCHOOL_YEAR,
                "program": PROGRAM,
                "year_level": "First Year",
                "block_section": "Block 1",
                "block_section_other": "",
                "position": "Member",
                "position_other": "",
                "enrollment_status": status,
                "date_joined": "2025-08-01",
                "date_stopped": date_stopped,
            },
        )

    def approve_contribution(self, title="Foundation Day", amount="50.00"):
        self.login(self.president)
        self.client.post(reverse("create_contribution_event"), {
            "title": title,
            "school_year": SCHOOL_YEAR,
            "contribution_amount": amount,
        })
        request = ContributionEventRequest.objects.get(title=title)
        self.login(self.adviser)
        self.client.post(
            reverse("review_contribution_event_request", args=[request.pk]),
            {"decision": "APPROVED", "review_remarks": "OK"},
        )
        return request

    # ---------- form rules ----------

    def test_stopped_requires_a_date_stopped(self):
        response = self.edit_status(self.ana_membership, "STOPPED", "")
        self.assertEqual(response.status_code, 200)
        self.assertIn("date_stopped", response.context["form"].errors)
        self.ana_membership.refresh_from_db()
        self.assertEqual(self.ana_membership.enrollment_status, "ENROLLED")

    def test_date_stopped_cannot_precede_date_joined(self):
        response = self.edit_status(self.ana_membership, "STOPPED", "2025-07-01")
        self.assertEqual(response.status_code, 200)
        self.assertIn("date_stopped", response.context["form"].errors)

    def test_enrolled_student_has_no_date_stopped(self):
        response = self.edit_status(
            self.ana_membership, "ENROLLED", TODAY.isoformat()
        )
        self.assertEqual(response.status_code, 302)
        self.ana_membership.refresh_from_db()
        self.assertIsNone(self.ana_membership.date_stopped)

    def test_membership_can_be_added_as_stopped(self):
        cara = self.add_member("2025-1003", "Cara", "Lim")
        self.login(self.officer)
        response = self.client.post(reverse("add_annual_membership"), {
            "member": cara.pk, "school_year": SCHOOL_YEAR,
            "program": PROGRAM, "year_level": "First Year",
            "block_section": "Block 1", "block_section_other": "",
            "position": "Member", "position_other": "",
            "enrollment_status": "STOPPED", "date_joined": "2025-08-01",
            "date_stopped": "2025-10-01",
        })
        self.assertEqual(response.status_code, 302)
        membership = AnnualMembership.objects.get(member=cara)
        self.assertEqual(membership.enrollment_status, "STOPPED")
        self.assertEqual(membership.date_stopped, datetime.date(2025, 10, 1))
        # A stopped student keeps the membership fee.
        self.assertTrue(membership.membership_fee_required)
        self.assertEqual(membership.membership_fee_amount, Decimal("100.00"))

    # ---------- is_in_school_on ----------

    def test_is_in_school_on(self):
        m = self.ana_membership
        m.enrollment_status, m.date_stopped = "STOPPED", datetime.date(2025, 10, 1)
        self.assertTrue(m.is_in_school_on(datetime.date(2025, 9, 30)))
        self.assertFalse(m.is_in_school_on(datetime.date(2025, 10, 1)))
        self.assertFalse(m.is_in_school_on(datetime.date(2025, 12, 1)))
        m.enrollment_status = "NOT_ENROLLED"
        self.assertFalse(m.is_in_school_on(datetime.date(2025, 9, 30)))

    # ---------- attendance ----------

    def test_stopping_removes_later_sessions_but_keeps_earlier_ones(self):
        before = self.make_session("Before", TODAY - datetime.timedelta(days=10))
        after = self.make_session("After", TODAY + datetime.timedelta(days=10))

        stop = TODAY.isoformat()
        response = self.edit_status(self.ana_membership, "STOPPED", stop)
        self.assertEqual(response.status_code, 302)

        self.assertTrue(
            AttendanceRecord.objects.filter(session=before, member=self.ana).exists()
        )
        self.assertFalse(
            AttendanceRecord.objects.filter(session=after, member=self.ana).exists()
        )
        # Other students are untouched.
        self.assertTrue(
            AttendanceRecord.objects.filter(session=after, member=self.ben).exists()
        )

    def test_scanned_records_are_kept_when_stopping(self):
        session = self.make_session("Scanned", TODAY + datetime.timedelta(days=3))
        record = AttendanceRecord.objects.get(session=session, member=self.ana)
        record.time_in = timezone.now()
        record.save()

        self.edit_status(self.ana_membership, "STOPPED", TODAY.isoformat())
        self.assertTrue(AttendanceRecord.objects.filter(pk=record.pk).exists())

    def test_new_sessions_do_not_include_stopped_students(self):
        self.edit_status(self.ana_membership, "STOPPED", TODAY.isoformat())

        self.login(self.president)
        self.client.post(reverse("create_attendance_session"), {
            "title": "Later Assembly",
            "school_year": SCHOOL_YEAR,
            "date": (TODAY + datetime.timedelta(days=2)).isoformat(),
            "scheduled_start_time": "08:00",
            "time_in_deadline": "08:30",
            "expected_time_out": "17:00",
            "fee_settings": self.proposal.pk,
            "remarks": "",
        })
        self.login(self.adviser)
        from .models import AttendanceSessionRequest
        req = AttendanceSessionRequest.objects.get(title="Later Assembly")
        self.client.post(
            reverse("review_attendance_session_request", args=[req.pk]),
            {"decision": "APPROVED", "review_remarks": "OK"},
        )
        session = AttendanceSession.objects.get(title="Later Assembly")
        self.assertFalse(
            AttendanceRecord.objects.filter(session=session, member=self.ana).exists()
        )
        self.assertTrue(
            AttendanceRecord.objects.filter(session=session, member=self.ben).exists()
        )

    def test_no_fines_for_a_session_after_the_student_stopped(self):
        session = self.make_session("Past Session", TODAY)
        # Stopped before the session; record kept only because it was scanned.
        record = AttendanceRecord.objects.get(session=session, member=self.ana)
        record.time_in = timezone.now()
        record.save()
        self.edit_status(
            self.ana_membership, "STOPPED", (TODAY - datetime.timedelta(days=1)).isoformat()
        )
        self.login(self.president)
        self.client.post(reverse("complete_attendance_session", args=[session.pk]))
        self.assertFalse(
            AttendanceFineCharge.objects.filter(attendance_record__member=self.ana).exists()
        )
        # Ben (still enrolled, never scanned) is fined as usual.
        self.assertTrue(
            AttendanceFineCharge.objects.filter(attendance_record__member=self.ben).exists()
        )

    # ---------- contributions ----------

    def test_contribution_skips_students_stopped_before_approval(self):
        self.edit_status(self.ana_membership, "STOPPED", TODAY.isoformat())
        request = self.approve_contribution()
        self.assertFalse(
            StudentContribution.objects.filter(contribution_request=request, member=self.ana).exists()
        )
        self.assertTrue(
            StudentContribution.objects.filter(contribution_request=request, member=self.ben).exists()
        )

    def test_contribution_before_the_stop_date_remains_a_payable(self):
        request = self.approve_contribution()
        # Stopped tomorrow: the contribution approved today stays.
        self.edit_status(
            self.ana_membership, "STOPPED", (TODAY + datetime.timedelta(days=1)).isoformat()
        )
        self.assertTrue(
            StudentContribution.objects.filter(contribution_request=request, member=self.ana).exists()
        )

    def test_unpaid_contribution_is_removed_when_stopped_retroactively(self):
        request = self.approve_contribution()
        self.edit_status(self.ana_membership, "STOPPED", TODAY.isoformat())
        self.assertFalse(
            StudentContribution.objects.filter(contribution_request=request, member=self.ana).exists()
        )
        self.assertTrue(
            StudentContribution.objects.filter(contribution_request=request, member=self.ben).exists()
        )

    def test_paid_contribution_is_never_deleted(self):
        request = self.approve_contribution()
        contribution = StudentContribution.objects.get(
            contribution_request=request, member=self.ana
        )
        self.login(self.treasurer)
        self.client.post(
            reverse("record_event_contribution_payment", args=[contribution.pk]),
            {"amount": "20.00", "payment_method": "CASH", "remarks": "", "school_year": SCHOOL_YEAR},
        )
        self.assertEqual(EventContributionPayment.objects.count(), 1)

        self.edit_status(self.ana_membership, "STOPPED", TODAY.isoformat())
        self.assertTrue(StudentContribution.objects.filter(pk=contribution.pk).exists())

    # ---------- membership fee and payments ----------

    def test_stopping_is_allowed_after_membership_payments(self):
        self.login(self.treasurer)
        self.client.post(
            reverse("record_membership_payment", args=[self.ana_membership.pk]),
            {"amount": "40.00", "payment_method": "CASH", "remarks": "", "school_year": SCHOOL_YEAR},
        )
        self.assertEqual(AnnualMembershipPayment.objects.count(), 1)

        response = self.edit_status(self.ana_membership, "STOPPED", TODAY.isoformat())
        self.assertEqual(response.status_code, 302)

        self.ana_membership.refresh_from_db()
        self.assertEqual(self.ana_membership.enrollment_status, "STOPPED")
        self.assertEqual(self.ana_membership.membership_fee_amount, Decimal("100.00"))
        self.assertEqual(self.ana_membership.membership_fee_balance, Decimal("60.00"))

    def test_payments_still_block_moving_to_not_enrolled(self):
        self.login(self.treasurer)
        self.client.post(
            reverse("record_membership_payment", args=[self.ana_membership.pk]),
            {"amount": "40.00", "payment_method": "CASH", "remarks": "", "school_year": SCHOOL_YEAR},
        )
        self.edit_status(self.ana_membership, "NOT_ENROLLED")
        self.ana_membership.refresh_from_db()
        self.assertEqual(self.ana_membership.enrollment_status, "ENROLLED")

    # ---------- Excel import validation ----------

    def import_row(self, **overrides):
        row = {
            "Student ID Number": "2025-2001", "First Name": "Dan", "Last Name": "Tan",
            "Gender": "Male", "School Year": SCHOOL_YEAR, "Program": PROGRAM,
            "Year Level": "First Year", "Bloc / Section": "Block 1", "Position": "Member",
            "Enrollment Status": "STOPPED", "Date Joined": "2025-08-01",
            "Date Stopped": "2025-10-01",
        }
        row.update(overrides)
        return validate_membership_row(row)

    def test_import_accepts_a_stopped_row(self):
        cleaned = self.import_row()
        self.assertEqual(cleaned["errors"], [])
        self.assertEqual(cleaned["date_stopped"], datetime.date(2025, 10, 1))

    def test_import_requires_date_stopped_for_stopped(self):
        cleaned = self.import_row(**{"Date Stopped": None})
        self.assertTrue(any("Date Stopped is required" in e for e in cleaned["errors"]))

    def test_import_ignores_date_stopped_for_enrolled(self):
        cleaned = self.import_row(**{"Enrollment Status": "ENROLLED"})
        self.assertEqual(cleaned["errors"], [])
        self.assertIsNone(cleaned["date_stopped"])
