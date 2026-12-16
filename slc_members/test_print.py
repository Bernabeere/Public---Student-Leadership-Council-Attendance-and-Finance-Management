"""The report pages print as plain text: name, report title, tables."""

import re
from pathlib import Path

from django.conf import settings
from django.urls import reverse

from .test_workflow import SCHOOL_YEAR, WorkflowTestCase


class PrintLayoutTests(WorkflowTestCase):

    def setUp(self):
        self.approve_fee_settings()
        self.member = self.add_member("2025-4001", "Gina", "Lopez")
        self.enroll(self.member)

    def student_report(self, **params):
        self.login(self.treasurer)
        return self.client.get(reverse("student_financial_report"), params)

    # ---------- Student Financial Report ----------

    def test_print_button_only_appears_with_a_selected_student(self):
        empty = self.student_report()
        self.assertNotContains(empty, "data-slc-print")
        self.assertNotContains(empty, "slc-print-area")

        selected = self.student_report(
            student_id=self.member.pk, school_year=SCHOOL_YEAR
        )
        self.assertContains(selected, "data-slc-print")
        self.assertContains(selected, "slc-print-area")

    def test_student_print_uses_the_members_print_design(self):
        response = self.student_report(
            student_id=self.member.pk, school_year=SCHOOL_YEAR
        )

        # plain text header: organisation, report name, then the records
        self.assertContains(response, "slc-print-header")
        self.assertContains(response, "<h2>Student Leadership Council</h2>")
        self.assertContains(response, "<h3>Student Financial Report</h3>")
        self.assertContains(response, "Lopez, Gina")
        self.assertContains(response, "2025-4001")
        self.assertContains(response, SCHOOL_YEAR)

        # two groups, then the signatories used by the members print
        self.assertContains(response, "Group 1: Fines, Contributions")
        self.assertContains(response, "Group 2: Payment Transactions")
        self.assertContains(response, "Prepared by:")
        self.assertContains(response, "Noted by:")
        self.assertContains(response, "SLC Treasurer")
        self.assertContains(response, "SLC President")
        self.assertContains(response, "SLC Adviser")

    def test_print_headers_are_plain_text_without_a_logo_banner(self):
        self.login(self.treasurer)
        pages = {
            "student": self.client.get(
                reverse("student_financial_report"),
                {"student_id": self.member.pk, "school_year": SCHOOL_YEAR},
            ),
            "filtered": self.client.get(
                reverse("financial_filter_report"), {"school_year": SCHOOL_YEAR}
            ),
            "reports": self.client.get(reverse("reports")),
            "members": self.client.get(reverse("members")),
        }

        for name, response in pages.items():
            html = response.content.decode()
            # no logo image is rendered in any print header
            self.assertNotIn('class="slc-print-logo"', html, name)
            self.assertNotIn('class="membership-print-logo"', html, name)

            # the print header block itself must not contain an image
            for pattern in (
                r'<div class="slc-print-header">(.*?)</div>\s*</div>',
                r'<div class="membership-print-header">(.*?)</div>\s*</div>',
            ):
                for block in re.findall(pattern, html, re.S):
                    self.assertNotIn("<img", block, name)

        for name in ("student", "filtered", "reports", "members"):
            self.assertContains(pages[name], "Student Leadership Council")

        self.assertContains(pages["filtered"], "<h3>Financial Report</h3>")
        self.assertContains(pages["members"], "<h3>Annual Membership Records</h3>")

    def test_old_student_print_layout_and_button_are_gone(self):
        response = self.student_report(
            student_id=self.member.pk, school_year=SCHOOL_YEAR
        )
        self.assertNotContains(response, "Print Financial Statement")
        self.assertNotContains(response, "print-header-logo")
        self.assertNotContains(response, "print-detail-table")
        self.assertNotContains(response, "SUMMARY OF FINES AND CONTRIBUTION")

    # ---------- Reports ----------

    def test_reports_print_uses_the_members_print_design(self):
        self.login(self.treasurer)
        response = self.client.get(reverse("reports"))

        self.assertContains(response, 'id="print-report" class="slc-print-area"')
        self.assertContains(response, "slc-print-header")
        self.assertContains(response, "<h2>Student Leadership Council</h2>")
        self.assertContains(response, "<h3>Reports</h3>")
        self.assertContains(response, "slc-print-table")
        self.assertContains(response, "SLC Treasurer")
        self.assertContains(response, "SLC President")
        self.assertContains(response, "SLC Adviser")
        self.assertContains(response, "Print Report")
        self.assertContains(response, "data-slc-print")

        # old design removed
        self.assertNotContains(response, "CARD-MRI DEVELOPMENT INSTITUTE")
        self.assertNotContains(response, 'class="print-only"')
        self.assertNotContains(response, "signature-block")

    # ---------- shared stylesheet ----------

    def test_print_stylesheet_shows_only_the_print_area(self):
        css = (Path(settings.BASE_DIR) / "Static" / "css" / "slc-print.css").read_text()

        self.assertIn(".slc-print-area", css)
        self.assertIn("body > *:not(.slc-print-area)", css)  # (prefixed with "html")
        # the Annual Membership Records page has its own print area, which
        # the shared rule must never hide (it printed a blank page once)
        self.assertIn(":not(.membership-print-area)", css)
        # pale-blue table header row, 7pt text, and no logo in the header
        self.assertIn("#e9eef5", css)
        self.assertIn(".slc-print-logo", css)
        self.assertIn("display: none", css)
        self.assertIn("7pt", css)

        js = (Path(settings.BASE_DIR) / "Static" / "js" / "slc-print.js").read_text()
        self.assertIn("data-slc-print", js)
