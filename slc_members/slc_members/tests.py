import datetime

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from .models import AnnualMembership, Member


class EditAnnualMembershipTests(TestCase):
    """Editing a membership must save BOTH the student and membership data."""

    def setUp(self):
        self.user = User.objects.create_user("officer", password="pass12345")
        self.user.groups.add(Group.objects.create(name="President"))
        self.client.force_login(self.user)

        self.member = Member.objects.create(
            student_id_number="2024-0001",
            first_name="Juan",
            last_name="Dela Cruz",
            gender="Male",
        )
        self.membership = AnnualMembership.objects.create(
            member=self.member,
            school_year="2025-2026",
            program="Bachelor of Science in Information Systems (BSIS)",
            year_level="First Year",
            block_section="Block 1",
            position="Member",
            enrollment_status="ENROLLED",
            date_joined=datetime.date(2025, 8, 1),
        )

    def _data(self, **overrides):
        data = {
            "student_id_number": "2024-0001",
            "first_name": "Juan",
            "middle_name": "",
            "last_name": "Dela Cruz",
            "suffix": "",
            "gender": "Male",
            "contact_number": "",
            "email": "",
            "member": self.member.pk,
            "school_year": "2025-2026",
            "program": "Bachelor of Science in Information Systems (BSIS)",
            "year_level": "First Year",
            "block_section": "Block 1",
            "block_section_other": "",
            "position": "Member",
            "position_other": "",
            "enrollment_status": "ENROLLED",
            "date_joined": "2025-08-01",
        }
        data.update(overrides)
        return data

    def _post(self, **overrides):
        return self.client.post(
            reverse("edit_annual_membership", args=[self.membership.pk]),
            self._data(**overrides),
        )

    def test_student_information_is_saved(self):
        response = self._post(first_name="Juanito", gender="Female")
        self.assertEqual(response.status_code, 302)
        self.member.refresh_from_db()
        self.assertEqual(self.member.first_name, "Juanito")
        self.assertEqual(self.member.gender, "Female")

    def test_membership_information_is_saved(self):
        response = self._post(
            year_level="Second Year",
            block_section="Block 2",
            position="Secretary",
        )
        self.assertEqual(response.status_code, 302)
        self.membership.refresh_from_db()
        self.assertEqual(self.membership.year_level, "Second Year")
        self.assertEqual(self.membership.block_section, "Block 2")
        self.assertEqual(self.membership.position, "Secretary")

    def test_custom_bloc_and_position_are_saved(self):
        response = self._post(
            block_section="Others",
            block_section_other="Bloc A-Irregular",
            position="Others",
            position_other="Business Manager",
        )
        self.assertEqual(response.status_code, 302)
        self.membership.refresh_from_db()
        self.assertEqual(self.membership.block_section, "Bloc A-Irregular")
        self.assertEqual(self.membership.position, "Business Manager")
