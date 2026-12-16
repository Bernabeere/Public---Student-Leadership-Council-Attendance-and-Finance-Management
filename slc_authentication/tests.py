import re

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse


def make_user(username, group=None, password="pass12345", **extra):
    user = User.objects.create_user(username, password=password, **extra)
    if group:
        user.groups.add(Group.objects.get_or_create(name=group)[0])
    return user


class LoginTests(TestCase):

    def setUp(self):
        cache.clear()
        self.user = make_user("officer", "SLC Officer")

    def login(self, password="pass12345", **extra):
        data = {"username": "officer", "password": password}
        data.update(extra)
        return self.client.post(reverse("login"), data)

    def test_login_page_loads(self):
        self.assertEqual(self.client.get(reverse("login")).status_code, 200)

    def test_successful_login_goes_to_dashboard(self):
        response = self.login()
        self.assertRedirects(response, reverse("dashboard"))

    def test_wrong_password_shows_an_error_and_keeps_username(self):
        response = self.login("wrong")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Invalid username or password")
        self.assertContains(response, 'value="officer"')
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_signed_in_user_skips_the_login_page(self):
        self.client.force_login(self.user)
        self.assertRedirects(
            self.client.get(reverse("login")), reverse("dashboard")
        )

    def test_next_page_is_followed_when_safe(self):
        response = self.login(next=reverse("members"))
        self.assertRedirects(response, reverse("members"))

    def test_unsafe_next_is_ignored(self):
        response = self.login(next="https://evil.example.com/")
        self.assertRedirects(response, reverse("dashboard"))

    def test_login_required_redirect_carries_next(self):
        response = self.client.get(reverse("members"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("next=", response["Location"])

    def test_repeated_failures_lock_sign_in_temporarily(self):
        for _ in range(5):
            self.login("wrong")

        # Even the correct password is refused while locked.
        response = self.login()
        self.assertEqual(response.status_code, 429)
        self.assertContains(response, "Too many failed", status_code=429)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_success_resets_the_failure_counter(self):
        for _ in range(3):
            self.login("wrong")
        self.login()
        self.client.logout()
        for _ in range(3):
            self.login("wrong")
        self.assertEqual(self.login().status_code, 302)

    def test_inactive_account_gets_a_clear_message(self):
        self.user.is_active = False
        self.user.save()

        response = self.login()  # correct password

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response, "Inactive Account, please contact the administrator."
        )
        self.assertNotContains(response, "Invalid username or password")
        self.assertNotContains(response, "attempt(s) left")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_inactive_message_does_not_reveal_accounts_to_guessers(self):
        # Wrong password for an inactive account looks exactly like any
        # other failed sign-in, so usernames cannot be probed.
        self.user.is_active = False
        self.user.save()

        response = self.login("wrong-password")
        self.assertContains(response, "Invalid username or password")
        self.assertNotContains(response, "Inactive Account")

        # ... and a username that does not exist behaves the same way.
        response = self.client.post(
            reverse("login"), {"username": "nobody", "password": "x"}
        )
        self.assertContains(response, "Invalid username or password")

    def test_wrong_passwords_on_an_inactive_account_still_count_to_the_lock(self):
        self.user.is_active = False
        self.user.save()

        for _ in range(5):
            self.login("wrong-password")

        response = self.login("wrong-password")
        self.assertEqual(response.status_code, 429)

    def test_reactivated_account_can_sign_in_again(self):
        self.user.is_active = False
        self.user.save()
        self.login()

        self.user.is_active = True
        self.user.save()

        self.assertRedirects(self.login(), reverse("dashboard"))

    def test_logout_requires_post_and_signs_out(self):
        self.client.force_login(self.user)
        self.client.post(reverse("logout"))
        self.assertNotIn("_auth_user_id", self.client.session)


class LoginPageDesignTests(TestCase):

    def test_fields_start_empty_and_are_not_autofilled(self):
        html = self.client.get(reverse("login")).content.decode()

        self.assertIn('autocomplete="new-password"', html)   # password
        self.assertIn('name="username"', html)
        self.assertNotIn('autocomplete="username"', html)
        self.assertNotIn('autocomplete="current-password"', html)
        self.assertNotIn("autofocus", html)
        # both fields are read-only until the person clicks or types
        for field in ("username", "password"):
            tag = re.search(r'<input[^>]*id="%s"[^>]*>' % field, html, re.S).group(0)
            self.assertIn("readonly", tag, field)
            self.assertNotIn("value=", tag.replace('value=""', ""), field)
        self.assertNotIn('value="admin"', html)

    def test_only_the_logo_and_system_name_are_shown(self):
        response = self.client.get(reverse("login"))

        self.assertContains(response, "slc-logo.png")
        self.assertContains(response, "Student Leadership Council")
        self.assertContains(response, "Management System")

        for removed in (
            "One place to run your council",
            "Track attendance with QR check-in",
            "QR attendance",
            "Members &amp; memberships",
            "Fees, fines &amp; receipts",
            "Adviser approvals",
        ):
            self.assertNotContains(response, removed)


class PasswordTests(TestCase):

    def setUp(self):
        cache.clear()
        self.admin = make_user("admin1", "Administrator")
        self.officer = make_user("officer", "SLC Officer")
        self.superuser = User.objects.create_superuser(
            "boss", password="pass12345"
        )

    def test_user_can_change_own_password_and_stays_signed_in(self):
        self.client.force_login(self.officer)
        response = self.client.post(reverse("change_password"), {
            "old_password": "pass12345",
            "new_password1": "Brand-new-Pass-77",
            "new_password2": "Brand-new-Pass-77",
        })
        self.assertRedirects(response, reverse("dashboard"))
        self.officer.refresh_from_db()
        self.assertTrue(self.officer.check_password("Brand-new-Pass-77"))
        self.assertEqual(
            self.client.get(reverse("dashboard")).status_code, 200
        )

    def test_wrong_old_password_is_rejected(self):
        self.client.force_login(self.officer)
        response = self.client.post(reverse("change_password"), {
            "old_password": "nope",
            "new_password1": "Brand-new-Pass-77",
            "new_password2": "Brand-new-Pass-77",
        })
        self.assertEqual(response.status_code, 200)
        self.officer.refresh_from_db()
        self.assertTrue(self.officer.check_password("pass12345"))

    def test_change_password_page_needs_login(self):
        self.assertEqual(
            self.client.get(reverse("change_password")).status_code, 302
        )

    def test_header_shows_change_password_link(self):
        self.client.force_login(self.officer)
        self.assertContains(
            self.client.get(reverse("dashboard")),
            reverse("change_password"),
        )

    def test_header_has_the_three_bar_menu_with_both_actions(self):
        self.client.force_login(self.officer)
        response = self.client.get(reverse("dashboard"))

        self.assertContains(response, 'id="slcMenuToggle"')
        self.assertContains(response, 'id="slcAccountMenu"')
        self.assertContains(response, "Change Password")
        self.assertContains(response, "Log Out")
        # the old loose buttons are gone
        self.assertNotContains(response, 'class="global-welcome-logout"')

    def test_back_to_main_is_in_the_page_title_row_except_on_the_main_page(self):
        self.client.force_login(self.officer)

        main = self.client.get(reverse("dashboard"))
        self.assertNotContains(main, "Back to Main")

        other = self.client.get(reverse("reports"))
        self.assertContains(other, "Back to Main")
        self.assertContains(other, "slc-title-row")

    def test_back_to_main_is_visible_on_the_members_page(self):
        # /members/ hides the shared title row, so the button has to be
        # inside the page's own header, not only in the hidden row.
        self.client.force_login(self.officer)
        html = self.client.get(reverse("members")).content.decode()

        header = re.search(
            r'<div class="membership-page-header">(.*?)<div class="card membership-card">',
            html, re.S,
        ).group(1)
        self.assertIn("Back to Main", header)
        self.assertIn(reverse("dashboard"), header)

    def test_administrator_can_reset_another_users_password(self):
        self.client.force_login(self.admin)
        url = reverse("reset_account_password", args=[self.officer.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, {
            "new_password1": "Reset-Pass-4242",
            "new_password2": "Reset-Pass-4242",
        })
        self.officer.refresh_from_db()
        self.assertTrue(self.officer.check_password("Reset-Pass-4242"))

    def test_non_administrators_cannot_reset_passwords(self):
        self.client.force_login(self.officer)
        url = reverse("reset_account_password", args=[self.admin.pk])
        self.client.post(url, {
            "new_password1": "Reset-Pass-4242",
            "new_password2": "Reset-Pass-4242",
        })
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password("pass12345"))

    def test_superuser_accounts_cannot_be_reset_here(self):
        self.client.force_login(self.admin)
        url = reverse("reset_account_password", args=[self.superuser.pk])
        self.assertEqual(self.client.get(url).status_code, 404)


class AccountSelfProtectionTests(TestCase):

    def setUp(self):
        self.admin = make_user("admin1", "Administrator")
        Group.objects.get_or_create(name="Adviser")
        self.client.force_login(self.admin)

    def post_edit(self, user, **overrides):
        data = {
            "username": user.username,
            "first_name": "Ada",
            "last_name": "Admin",
            "email": "",
            "group": Group.objects.get(name="Adviser").pk,
        }
        data.update(overrides)
        return self.client.post(
            reverse("edit_account", args=[user.pk]), data
        )

    def test_administrator_cannot_demote_or_deactivate_self(self):
        response = self.post_edit(self.admin)  # is_active omitted = unchecked
        self.assertEqual(response.status_code, 302)  # saved, but locked fields kept
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.assertTrue(
            self.admin.groups.filter(name="Administrator").exists()
        )

    def test_administrator_can_still_edit_other_accounts(self):
        other = make_user("officer", "SLC Officer")
        response = self.post_edit(other)
        self.assertEqual(response.status_code, 302)
        other.refresh_from_db()
        self.assertFalse(other.is_active)
        self.assertTrue(other.groups.filter(name="Adviser").exists())
