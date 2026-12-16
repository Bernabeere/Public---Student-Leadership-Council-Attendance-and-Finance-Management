"""
Payments made for items outside the period a student was enrolled are
tagged FOR REFUND (and no longer count as payables).
"""

import datetime
import io
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from .models import (
    AttendanceFineCharge,
    AttendanceRecord,
    AttendanceSession,
    ContributionEventRequest,
    EventContributionPayment,
    StudentContribution,
)
from .test_workflow import PROGRAM, SCHOOL_YEAR, WorkflowTestCase

TODAY = timezone.localdate()


class ForRefundTests(WorkflowTestCase):

    def setUp(self):
        self.proposal = self.approve_fee_settings()
        self.ana = self.add_member("2025-5001", "Ana", "Reyes")
        self.ben = self.add_member("2025-5002", "Ben", "Cruz")
        self.ana_membership = self.enroll(self.ana)
        self.ben_membership = self.enroll(self.ben)

        # A contribution of 50 approved today; Ana pays 20 of it.
        self.contribution_request = self.approve_contribution("Foundation Day", "50.00")
        self.ana_contribution = StudentContribution.objects.get(
            contribution_request=self.contribution_request, member=self.ana
        )
        self.login(self.treasurer)
        self.client.post(
            reverse("record_event_contribution_payment", args=[self.ana_contribution.pk]),
            {"amount": "20.00", "payment_method": "CASH", "remarks": "", "school_year": SCHOOL_YEAR},
        )

        # A fine of 20 for a session three days from now; Ana pays 10 of it.
        self.session = AttendanceSession.objects.create(
            title="Later Assembly", school_year=SCHOOL_YEAR,
            date=TODAY + datetime.timedelta(days=3),
            scheduled_start_time=datetime.time(8, 0),
            time_in_deadline=datetime.time(8, 30),
            expected_time_out=datetime.time(17, 0),
            fee_settings=self.proposal, status="COMPLETED",
            created_by=self.president,
        )
        record = AttendanceRecord.objects.create(
            session=self.session, member=self.ana, status="ABSENT"
        )
        self.fine = AttendanceFineCharge.objects.create(
            attendance_record=record, fine_type="MISSING_TIME_IN", amount=Decimal("20.00")
        )
        self.client.post(
            reverse("record_attendance_fine_payment", args=[self.fine.pk]),
            {"amount": "10.00", "payment_method": "CASH", "remarks": "", "school_year": SCHOOL_YEAR},
        )

    # ---------- helpers ----------

    def approve_contribution(self, title, amount):
        self.login(self.president)
        self.client.post(reverse("create_contribution_event"), {
            "title": title, "school_year": SCHOOL_YEAR, "contribution_amount": amount,
        })
        request = ContributionEventRequest.objects.get(title=title)
        self.login(self.adviser)
        self.client.post(
            reverse("review_contribution_event_request", args=[request.pk]),
            {"decision": "APPROVED", "review_remarks": "OK"},
        )
        return request

    def edit_status(self, status, date_stopped=""):
        member = self.ana
        self.login(self.officer)
        return self.client.post(
            reverse("edit_annual_membership", args=[self.ana_membership.pk]),
            {
                "student_id_number": member.student_id_number,
                "first_name": member.first_name, "middle_name": "",
                "last_name": member.last_name, "suffix": "", "gender": "Male",
                "contact_number": "09123456789", "email": "",
                "member": member.pk, "school_year": SCHOOL_YEAR, "program": PROGRAM,
                "year_level": "First Year", "block_section": "Block 1",
                "block_section_other": "", "position": "Member", "position_other": "",
                "enrollment_status": status, "date_joined": "2025-08-01",
                "date_stopped": date_stopped,
            },
        )

    def fresh_contribution(self):
        return StudentContribution.objects.get(pk=self.ana_contribution.pk)

    def fresh_fine(self):
        return AttendanceFineCharge.objects.get(pk=self.fine.pk)

    def student_report(self):
        self.login(self.treasurer)
        return self.client.get(
            reverse("student_financial_report"),
            {"student_id": self.ana.pk, "school_year": SCHOOL_YEAR},
        )

    # ---------- the rule ----------

    def test_enrolled_to_stopped_is_allowed_even_with_payments(self):
        response = self.edit_status("STOPPED", TODAY.isoformat())
        self.assertEqual(response.status_code, 302)
        self.ana_membership.refresh_from_db()
        self.assertEqual(self.ana_membership.enrollment_status, "STOPPED")
        # nothing that was paid is deleted
        self.assertTrue(StudentContribution.objects.filter(pk=self.ana_contribution.pk).exists())
        self.assertTrue(AttendanceFineCharge.objects.filter(pk=self.fine.pk).exists())
        self.assertEqual(EventContributionPayment.objects.count(), 1)

    def test_nothing_is_a_refund_while_the_student_is_enrolled(self):
        contribution, fine = self.fresh_contribution(), self.fresh_fine()
        self.assertFalse(contribution.is_out_of_coverage)
        self.assertEqual(contribution.refund_amount, Decimal("0.00"))
        self.assertEqual(contribution.balance, Decimal("30.00"))
        self.assertEqual(fine.balance, Decimal("10.00"))
        self.assertEqual(self.student_report().context["total_for_refund"], Decimal("0.00"))

    def test_payments_for_items_after_the_date_stopped_are_for_refund(self):
        self.edit_status("STOPPED", TODAY.isoformat())

        contribution = self.fresh_contribution()
        self.assertTrue(contribution.is_out_of_coverage)
        self.assertEqual(contribution.payment_status, "FOR_REFUND")
        self.assertEqual(contribution.refund_amount, Decimal("20.00"))
        self.assertEqual(contribution.payable_amount, Decimal("0.00"))
        self.assertEqual(contribution.balance, Decimal("0.00"))   # the unpaid rest is not owed

        fine = self.fresh_fine()
        self.assertEqual(fine.payment_status, "FOR_REFUND")
        self.assertEqual(fine.refund_amount, Decimal("10.00"))
        self.assertEqual(fine.balance, Decimal("0.00"))

        payment = EventContributionPayment.objects.get()
        self.assertTrue(payment.is_for_refund)
        self.assertEqual(payment.refund_amount, Decimal("20.00"))

    def test_items_before_the_date_stopped_stay_normal(self):
        # Stopped TOMORROW: the contribution approved today is still in school time.
        self.edit_status("STOPPED", (TODAY + datetime.timedelta(days=1)).isoformat())
        contribution = self.fresh_contribution()
        self.assertFalse(contribution.is_out_of_coverage)
        self.assertEqual(contribution.balance, Decimal("30.00"))
        # ... but the session three days from now is after that date
        self.assertTrue(self.fresh_fine().is_out_of_coverage)

    def test_membership_fee_payments_are_never_a_refund(self):
        self.login(self.treasurer)
        self.client.post(
            reverse("record_membership_payment", args=[self.ana_membership.pk]),
            {"amount": "40.00", "payment_method": "CASH", "remarks": "", "school_year": SCHOOL_YEAR},
        )
        self.edit_status("STOPPED", TODAY.isoformat())
        report = self.student_report()
        membership = [t for t in report.context["payment_transactions"] if t["type"] == "Membership Fee"]
        self.assertEqual(len(membership), 1)
        self.assertEqual(membership[0]["refund"], Decimal("0.00"))
        self.ana_membership.refresh_from_db()
        self.assertEqual(self.ana_membership.membership_fee_balance, Decimal("60.00"))

    def test_reactivating_the_student_removes_the_refund_tags(self):
        self.edit_status("STOPPED", TODAY.isoformat())
        self.assertTrue(self.fresh_contribution().is_out_of_coverage)

        response = self.edit_status("ENROLLED")
        self.assertEqual(response.status_code, 302)

        contribution = self.fresh_contribution()
        self.assertFalse(contribution.is_out_of_coverage)
        self.assertEqual(contribution.refund_amount, Decimal("0.00"))
        self.assertEqual(contribution.balance, Decimal("30.00"))

    def test_changing_the_date_stopped_re_evaluates_the_tags(self):
        self.edit_status("STOPPED", TODAY.isoformat())
        self.assertTrue(self.fresh_contribution().is_out_of_coverage)
        self.edit_status("STOPPED", (TODAY + datetime.timedelta(days=10)).isoformat())
        self.assertFalse(self.fresh_contribution().is_out_of_coverage)

    # ---------- recording payments ----------

    def test_no_new_payments_for_items_outside_the_enrolled_period(self):
        self.edit_status("STOPPED", TODAY.isoformat())
        self.login(self.treasurer)

        response = self.client.post(
            reverse("record_event_contribution_payment", args=[self.ana_contribution.pk]),
            {"amount": "5.00", "payment_method": "CASH", "remarks": "", "school_year": SCHOOL_YEAR},
            follow=True,
        )
        self.assertContains(response, "no longer payable")
        self.assertEqual(EventContributionPayment.objects.count(), 1)

        response = self.client.post(
            reverse("record_attendance_fine_payment", args=[self.fine.pk]),
            {"amount": "5.00", "payment_method": "CASH", "remarks": "", "school_year": SCHOOL_YEAR},
            follow=True,
        )
        self.assertContains(response, "no longer payable")
        self.assertEqual(self.fresh_fine().total_paid, Decimal("10.00"))

    # ---------- Student Financial Report ----------

    def test_student_report_tags_and_totals(self):
        self.edit_status("STOPPED", TODAY.isoformat())
        report = self.student_report()
        context = report.context

        self.assertEqual(context["total_for_refund"], Decimal("30.00"))
        # only the membership fee is still an obligation; refunds are not "paid"
        self.assertEqual(context["total_obligations"], Decimal("100.00"))
        self.assertEqual(context["total_paid"], Decimal("0.00"))
        self.assertEqual(context["overall_balance"], Decimal("100.00"))

        self.assertContains(report, "FOR REFUND")
        self.assertContains(report, "Payments For Refund")
        refunds = [t for t in context["payment_transactions"] if t["refund"]]
        self.assertEqual(sorted(t["refund"] for t in refunds), [Decimal("10.00"), Decimal("20.00")])

    def test_student_report_has_no_refund_text_for_an_enrolled_student(self):
        report = self.student_report()
        self.assertEqual(report.context["total_for_refund"], Decimal("0.00"))
        # no refund badge, no refund row (the group banner's explanation
        # of the rule is static text and always present)
        self.assertNotContains(report, 'badge text-bg-danger">FOR REFUND')
        self.assertNotContains(report, "Payments For Refund")
        self.assertNotContains(report, "FOR REFUND \u20b1")

    # ---------- Filtered Financial Report ----------

    def filtered(self, **params):
        params.setdefault("school_year", SCHOOL_YEAR)
        self.login(self.treasurer)
        return self.client.get(reverse("financial_filter_report"), params)

    def test_filtered_report_separates_refunds_from_collections(self):
        self.edit_status("STOPPED", TODAY.isoformat())
        response = self.filtered(gender="Male")
        rows = {row["student_id"]: row for row in response.context["summary"]["rows"]}

        ana = rows["2025-5001"]
        self.assertEqual(ana["refund"], Decimal("30.00"))
        self.assertEqual(ana["contribution"], Decimal("0.00"))
        self.assertEqual(ana["fine"], Decimal("0.00"))
        self.assertEqual(ana["total_amount"], Decimal("100.00"))     # membership fee only
        self.assertEqual(ana["total_paid"], Decimal("0.00"))

        # Ben, still enrolled, owes his contribution of 50 as usual
        self.assertEqual(rows["2025-5002"]["contribution"], Decimal("50.00"))
        self.assertEqual(rows["2025-5002"]["refund"], Decimal("0.00"))

        totals = response.context["summary"]["totals"]
        self.assertEqual(totals["refund"], Decimal("30.00"))

        payments = response.context["payments"]
        self.assertEqual(payments["totals"]["refund"], Decimal("30.00"))
        self.assertEqual(
            sorted(r["refund"] for r in payments["rows"]),
            [Decimal("10.00"), Decimal("20.00")],
        )
        self.assertContains(response, "FOR REFUND")

    def test_filtered_report_excel_marks_refunds(self):
        self.edit_status("STOPPED", TODAY.isoformat())
        response = self.filtered(download="xlsx")
        workbook = load_workbook(io.BytesIO(response.content))

        sheet = list(workbook["Obligations"].iter_rows(values_only=True))
        header = next(row for row in sheet if row[0] == "Student ID")
        self.assertEqual(header[-1], "For Refund")
        total = sheet[-1]
        self.assertEqual(total[-1], 30.0)

        sheet = list(workbook["Payments"].iter_rows(values_only=True))
        header = next(row for row in sheet if row[0] == "Date")
        self.assertEqual(header[-1], "Remarks")
        remarks = [row[-1] for row in sheet if row[-1] and "FOR REFUND" in str(row[-1])]
        self.assertEqual(sorted(remarks), ["FOR REFUND (10.00)", "FOR REFUND (20.00)"])

    # ---------- Reports page ----------

    def test_reports_page_excludes_and_labels_refunds(self):
        self.edit_status("STOPPED", TODAY.isoformat())
        self.login(self.treasurer)
        response = self.client.get(reverse("reports"), {"school_year": SCHOOL_YEAR})
        self.assertEqual(response.context["total_for_refund"], Decimal("30.00"))
        self.assertContains(response, "FOR REFUND")
        self.assertEqual(response.context["total_fines_assessed"], Decimal("0.00"))
        self.assertEqual(response.context["fine_balance"], Decimal("0.00"))
