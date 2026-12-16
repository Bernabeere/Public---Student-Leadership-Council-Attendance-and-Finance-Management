"""Tests for the filterable Financial Report (screen, print, downloads)."""

import datetime
import io
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from .models import (
    AttendanceRecord,
    AttendanceSession,
    ContributionEventRequest,
    StudentContribution,
)
from .test_workflow import SCHOOL_YEAR, WorkflowTestCase

TODAY = timezone.localdate()
BSIS = "Bachelor of Science in Information Systems (BSIS)"
BSA = "Bachelor of Science in Accountancy (BSA)"


class FinancialReportTests(WorkflowTestCase):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

    def setUp(self):
        self.proposal = self.approve_fee_settings()

        self.ana = self.student("2025-3001", "Ana", "Female", BSIS, "First Year", "Block 1")
        self.ben = self.student("2025-3002", "Ben", "Male", BSIS, "Second Year", "Block 2")
        self.cara = self.student("2025-3003", "Cara", "Female", BSA, "First Year", "Block 1")

        # --- membership fee payments: Ana in full, Ben partly, Cara none ---
        self.login(self.treasurer)
        for membership, amount in ((self.ana, "100.00"), (self.ben, "40.00")):
            self.client.post(
                reverse("record_membership_payment", args=[membership.pk]),
                {"amount": amount, "payment_method": "CASH", "remarks": "", "school_year": SCHOOL_YEAR},
            )

        # --- a contribution of 50 for everyone; Ana pays it ---
        self.contribution = self.approve_contribution("Foundation Day", "50.00")
        ana_contribution = StudentContribution.objects.get(
            contribution_request=self.contribution, member=self.ana.member
        )
        self.login(self.treasurer)
        self.client.post(
            reverse("record_event_contribution_payment", args=[ana_contribution.pk]),
            {"amount": "50.00", "payment_method": "GCASH", "remarks": "", "school_year": SCHOOL_YEAR},
        )

        # --- a completed session: Ana attends fully, Ben and Cara are fined 40 each ---
        self.session = AttendanceSession.objects.create(
            title="General Assembly", school_year=SCHOOL_YEAR, date=TODAY,
            scheduled_start_time=datetime.time(8, 0),
            time_in_deadline=datetime.time(8, 30),
            expected_time_out=datetime.time(17, 0),
            fee_settings=self.proposal, status="ONGOING",
            created_by=self.president,
        )
        for membership in (self.ana, self.ben, self.cara):
            AttendanceRecord.objects.create(
                session=self.session, member=membership.member, status="INCOMPLETE"
            )
        record = AttendanceRecord.objects.get(session=self.session, member=self.ana.member)
        record.time_in = timezone.make_aware(datetime.datetime.combine(TODAY, datetime.time(8, 0)))
        record.time_out = timezone.make_aware(datetime.datetime.combine(TODAY, datetime.time(17, 30)))
        record.save()
        self.login(self.president)
        self.client.post(reverse("complete_attendance_session", args=[self.session.pk]))

        self.login(self.treasurer)

    # ---------- setup helpers ----------

    def student(self, student_id, first, gender, program, year, block, last="Test"):
        self.login(self.officer)
        self.client.post(reverse("add_student"), {
            "student_id_number": student_id, "first_name": first, "middle_name": "",
            "last_name": last, "suffix": "", "gender": gender,
            "contact_number": "09123456789", "email": "",
        })
        from .models import Member, AnnualMembership
        member = Member.objects.get(student_id_number=student_id)
        self.client.post(reverse("add_annual_membership"), {
            "member": member.pk, "school_year": SCHOOL_YEAR, "program": program,
            "year_level": year, "block_section": block, "block_section_other": "",
            "position": "Member", "position_other": "",
            "enrollment_status": "ENROLLED", "date_joined": "2025-08-01",
        })
        return AnnualMembership.objects.get(member=member, school_year=SCHOOL_YEAR)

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

    def report(self, **params):
        params.setdefault("school_year", SCHOOL_YEAR)
        return self.client.get(reverse("financial_filter_report"), params)

    def names(self, response):
        return [row["name"] for row in response.context["summary"]["rows"]]

    # ---------- access ----------

    def test_only_the_treasurer_can_open_the_report(self):
        self.assertEqual(self.report().status_code, 200)
        for user in (self.officer, self.adviser, self.president, self.admin):
            self.login(user)
            self.assertEqual(self.report().status_code, 302, user.username)
        self.client.logout()
        self.assertEqual(self.report().status_code, 302)

    # ---------- the numbers ----------

    def test_totals_add_up(self):
        totals = self.report().context["summary"]["totals"]
        # 3 x 100 fee + 3 x 50 contribution + 2 x 40 fines
        self.assertEqual(totals["total_amount"], Decimal("530.00"))
        # 100 + 40 membership, 50 contribution
        self.assertEqual(totals["total_paid"], Decimal("190.00"))
        self.assertEqual(totals["total_balance"], Decimal("340.00"))
        self.assertEqual(totals["fine"], Decimal("80.00"))
        self.assertEqual(totals["fee_paid"], Decimal("140.00"))

    # ---------- student filters ----------

    def test_program_year_bloc_and_gender_filters(self):
        self.assertEqual(len(self.names(self.report())), 3)
        self.assertEqual(self.names(self.report(program=BSA)), ["Test, Cara"])
        self.assertEqual(self.names(self.report(year_level="Second Year")), ["Test, Ben"])
        self.assertEqual(self.names(self.report(block_section="Block 2")), ["Test, Ben"])
        self.assertEqual(
            self.names(self.report(gender="Female")), ["Test, Ana", "Test, Cara"]
        )
        self.assertEqual(
            self.names(self.report(gender="Female", program=BSA)), ["Test, Cara"]
        )

    # ---------- what to include ----------

    def test_include_checkboxes(self):
        only_fines = self.report(submitted=1, include_fines=1)
        self.assertEqual(only_fines.context["summary"]["totals"]["total_amount"], Decimal("80.00"))
        only_contrib = self.report(submitted=1, include_contributions=1)
        self.assertEqual(only_contrib.context["summary"]["totals"]["total_amount"], Decimal("150.00"))
        only_fee = self.report(submitted=1, include_membership=1)
        self.assertEqual(only_fee.context["summary"]["totals"]["total_amount"], Decimal("300.00"))

    def test_session_filter_limits_fines(self):
        other = AttendanceSession.objects.create(
            title="Empty Session", school_year=SCHOOL_YEAR, date=TODAY,
            scheduled_start_time=datetime.time(8, 0),
            time_in_deadline=datetime.time(8, 30),
            expected_time_out=datetime.time(17, 0),
            fee_settings=self.proposal, status="SCHEDULED", created_by=self.president,
        )
        response = self.report(
            submitted=1, include_fines=1, session=self.session.pk
        )
        self.assertEqual(response.context["summary"]["totals"]["fine"], Decimal("80.00"))
        empty = self.report(submitted=1, include_fines=1, session=other.pk)
        self.assertEqual(empty.context["summary"]["rows"], [])

    def test_activity_filter_limits_contributions(self):
        second = self.approve_contribution("Sports Fest", "20.00")
        self.login(self.treasurer)
        first_only = self.report(
            submitted=1, include_contributions=1,
            activity=f"request:{self.contribution.pk}",
        )
        self.assertEqual(first_only.context["summary"]["totals"]["contribution"], Decimal("150.00"))
        second_only = self.report(
            submitted=1, include_contributions=1, activity=f"request:{second.pk}"
        )
        self.assertEqual(second_only.context["summary"]["totals"]["contribution"], Decimal("60.00"))

    # ---------- collection status ----------

    def test_collection_status_filter(self):
        self.assertEqual(self.names(self.report(collection="paid")), ["Test, Ana"])
        self.assertEqual(self.names(self.report(collection="partial")), ["Test, Ben"])
        self.assertEqual(self.names(self.report(collection="unpaid")), ["Test, Cara"])
        self.assertEqual(
            self.names(self.report(collection="with_balance")), ["Test, Ben", "Test, Cara"]
        )

    # ---------- stopped students ----------

    def test_stopped_student_is_labelled_and_filterable(self):
        from .models import AnnualMembership
        AnnualMembership.objects.filter(pk=self.cara.pk).update(
            enrollment_status="STOPPED", date_stopped=TODAY
        )
        response = self.report(status="STOPPED")
        self.assertEqual(self.names(response), ["Test, Cara"])
        self.assertContains(response, "Stopped")

    # ---------- payment transactions (always shown under the obligations) ----------

    def test_payment_transactions_are_listed(self):
        response = self.report()
        payments = response.context["payments"]
        self.assertEqual(len(payments["rows"]), 3)
        self.assertEqual(payments["totals"]["all"], Decimal("190.00"))
        self.assertEqual(payments["totals"]["membership"], Decimal("140.00"))
        self.assertEqual(payments["totals"]["contributions"], Decimal("50.00"))
        self.assertEqual({row["type"] for row in payments["rows"]}, {"Membership Fee", "Contribution"})

    def test_payment_date_range(self):
        tomorrow = (TODAY + datetime.timedelta(days=1)).isoformat()
        none = self.report(date_from=tomorrow)
        self.assertEqual(none.context["payments"]["rows"], [])
        today = self.report(date_from=TODAY.isoformat(), date_to=TODAY.isoformat())
        self.assertEqual(len(today.context["payments"]["rows"]), 3)

    def test_payments_respect_student_filters(self):
        self.assertEqual(self.report(program=BSA).context["payments"]["rows"], [])
        self.assertEqual(len(self.report(gender="Female").context["payments"]["rows"]), 2)  # Ana's two

    # ---------- the revised filter form ----------

    def test_academic_year_list_runs_from_2021_2022_to_2051_2052(self):
        years = self.report().context["options"]["school_years"]
        self.assertEqual(years[0], "2021-2022")
        self.assertEqual(years[-1], "2051-2052")
        self.assertEqual(len(years), 31)
        self.assertEqual(len(set(years)), 31)
        # not only the years that happen to have records
        self.assertIn("2030-2031", years)

    def test_unknown_academic_year_falls_back_to_a_valid_one(self):
        response = self.report(school_year="1999-2000")
        self.assertIn(response.context["filters"]["school_year"], response.context["options"]["school_years"])

    def test_bloc_options_come_from_the_records_and_sort_naturally(self):
        self.student("2025-3004", "Dan", "Male", BSIS, "First Year", "Block 10", last="Alvarez")
        self.student("2025-3005", "Eli", "Male", BSIS, "First Year", "Block 3", last="Mendoza")
        # a second student of Block 1 with a different last name must not
        # make "Block 1" appear twice
        self.student("2025-3006", "Fay", "Female", BSIS, "First Year", "Block 1", last="Zamora")
        self.login(self.treasurer)
        options = self.report().context["options"]
        self.assertEqual(options["block_sections"], ["Block 1", "Block 2", "Block 3", "Block 10"])
        # the other lists have no repeated values either
        self.assertEqual(len(options["programs"]), len(set(options["programs"])))
        self.assertEqual(len(options["year_levels"]), len(set(options["year_levels"])))

    def test_program_list_is_complete_even_without_records(self):
        options = self.report(school_year="2040-2041").context["options"]
        # all six programs the system offers, in the order used by the forms
        self.assertEqual(len(options["programs"]), 6)
        self.assertEqual(options["programs"][0], BSIS)
        self.assertIn(BSA, options["programs"])
        self.assertIn("Bachelor of Science in Criminology (BSCRIM)", options["programs"])
        self.assertIn("Bachelor of Science in Tourism Management (BSTM)", options["programs"])
        # every year level too (regular and irregular)
        self.assertEqual(options["year_levels"][0], "First Year")
        self.assertEqual(len(options["year_levels"]), 8)
        self.assertIn("Fourth Year Irregular", options["year_levels"])

    def test_records_with_an_unlisted_program_still_appear(self):
        from .models import AnnualMembership
        AnnualMembership.objects.filter(pk=self.ana.pk).update(program="Legacy Program (OLD)")
        options = self.report().context["options"]
        self.assertEqual(len(options["programs"]), 7)
        self.assertEqual(options["programs"][-1], "Legacy Program (OLD)")
        # another year has no records, so it offers no blocs
        self.assertEqual(self.report(school_year="2040-2041").context["options"]["block_sections"], [])

    def test_one_combined_session_and_activity_dropdown(self):
        items = self.report().context["options"]["items"]
        groups = {item["group"] for item in items}
        self.assertEqual(groups, {"Attendance Sessions", "Activities & Contributions"})
        values = [item["value"] for item in items]
        self.assertIn(f"session:{self.session.pk}", values)
        self.assertIn(f"activity:request:{self.contribution.pk}", values)

    def test_choosing_a_session_from_the_dropdown(self):
        response = self.report(submitted=1, include_fines=1, item=f"session:{self.session.pk}")
        self.assertEqual(response.context["summary"]["totals"]["fine"], Decimal("80.00"))
        self.assertEqual(response.context["options"]["selected_item"]["label"].split(" · ")[0], "General Assembly")
        self.assertContains(response, 'value="General Assembly')

    def test_choosing_an_activity_from_the_dropdown(self):
        second = self.approve_contribution("Sports Fest", "20.00")
        self.login(self.treasurer)
        response = self.report(
            submitted=1, include_contributions=1, item=f"activity:request:{second.pk}"
        )
        self.assertEqual(response.context["summary"]["totals"]["contribution"], Decimal("60.00"))

    def test_the_form_no_longer_has_the_removed_controls(self):
        response = self.report()
        self.assertNotContains(response, "Apply Filters")
        self.assertNotContains(response, "Download CSV")
        self.assertNotContains(response, "Also show students with no charges")
        self.assertNotContains(response, 'name="view"')
        self.assertNotContains(response, 'name="show_all"')
        # what to include is one dropdown, session/activity is one search box
        self.assertContains(response, 'id="includeBtn"')
        self.assertContains(response, 'id="itemSearch"')
        self.assertNotContains(response, 'id="f_session"')
        self.assertNotContains(response, 'id="f_activity"')

    def test_csv_is_no_longer_offered(self):
        response = self.report(download="csv")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("text/csv", response["Content-Type"])

    # ---------- print (members-style template) ----------

    def test_print_area_uses_the_members_print_design(self):
        response = self.report(gender="Female", program=BSA)
        self.assertContains(response, "slc-print-area")
        self.assertContains(response, "slc-print-header")
        self.assertContains(response, "<h2>Student Leadership Council</h2>")
        self.assertContains(response, "<h3>Financial Report</h3>")
        self.assertContains(response, "Gender: Female")
        self.assertContains(response, f"Program: {BSA}")
        self.assertContains(response, "SLC Treasurer")
        self.assertContains(response, "SLC President")
        self.assertContains(response, "SLC Adviser")
        self.assertContains(response, "data-slc-print")

    # ---------- Excel download ----------

    def test_excel_download_has_obligations_and_payments_sheets(self):
        response = self.report(gender="Female", download="xlsx")
        self.assertEqual(response.status_code, 200)
        self.assertIn("spreadsheetml", response["Content-Type"])
        self.assertIn(".xlsx", response["Content-Disposition"])

        workbook = load_workbook(io.BytesIO(response.content))
        self.assertEqual(workbook.sheetnames, ["Obligations", "Payments"])

        # --- obligations ---
        values = list(workbook["Obligations"].iter_rows(values_only=True))
        flat = [str(v) for row in values for v in row if v is not None]
        self.assertIn("SLC Financial Report", flat)
        self.assertIn("Gender: Female", flat)

        header_index = next(i for i, row in enumerate(values) if row[0] == "Student ID")
        data = values[header_index + 1:]
        self.assertEqual([row[1] for row in data if row[0]], ["Test, Ana", "Test, Cara"])
        total = data[-1]
        self.assertEqual(total[1], "TOTAL")
        # Ana 150 + Cara 190 (100 fee + 50 contribution + 40 fines)
        self.assertEqual((total[16], total[17], total[18]), (340.0, 150.0, 190.0))

        # --- payments (Ana's membership fee and contribution) ---
        values = list(workbook["Payments"].iter_rows(values_only=True))
        header_index = next(i for i, row in enumerate(values) if row[0] == "Date")
        data = values[header_index + 1:]
        self.assertEqual(len(data), 3)  # 2 payments + total row
        self.assertEqual(data[-1][3], "TOTAL COLLECTED")
        self.assertEqual(data[-1][10], 150.0)

    def test_download_requires_the_treasurer(self):
        self.login(self.officer)
        response = self.report(download="xlsx")
        self.assertEqual(response.status_code, 302)

    # ---------- navigation ----------

    def test_report_tabs_and_back_button(self):
        response = self.report()
        self.assertContains(response, reverse("student_financial_report"))
        self.assertContains(response, "Back to Main")
