import json
import re
from datetime import date, timedelta

from pathlib import Path
from smtplib import SMTPRecipientsRefused
from unittest import mock

from anymail.exceptions import AnymailAPIError, AnymailRecipientsRefused
from django.conf import settings
from django.core import mail, signing
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.emails import VERIFY_SALT
from accounts.models import Feedback, AuditLog, Profile, User
from sponsors.models import Sponsor, SponsorIngest
from accounts.security import private_hash

PASSWORD = "plum-orbit-ladder-42"  # fake; every address below is @example.test
FIXED_TIME = 1_800_000_000.0  # pins the rate-limit window so a test never straddles two windows


def make_user(email="student1@example.test", mode=Profile.Mode.FULL_TIME, verified=True):
    user = User.objects.create_user(email, PASSWORD)
    if verified:
        user.email_verified_at = timezone.now()
        user.save(update_fields=["email_verified_at"])
    Profile.objects.create(user=user, mode=mode)
    return user


def link_in(message):
    return re.search(r"https?://\S+", message.body).group(0)


class RegisterTests(TestCase):
    def register(self, email="student1@example.test", password=PASSWORD, mode="full_time"):
        return self.client.post(reverse("register"), {"mode": mode, "email": email, "password": password})

    def test_register_creates_unverified_user_and_sends_link(self):
        response = self.register(email="Student1@Example.test")
        self.assertRedirects(response, reverse("check_email"))
        user = User.objects.get()
        self.assertEqual(user.email, "student1@example.test")
        self.assertIsNone(user.email_verified_at)
        self.assertEqual(user.profile.mode, Profile.Mode.FULL_TIME)
        self.assertEqual(len(mail.outbox), 1)
        token = link_in(mail.outbox[0]).rstrip("/").rsplit("/", 1)[-1]
        self.assertNotIn("student1", str(signing.loads(token, salt=VERIFY_SALT)))  # no address in the URL

    def test_password_is_hashed_with_argon2id(self):
        self.register()
        self.assertTrue(User.objects.get().password.startswith("argon2$argon2id$"))

    def test_part_time_registration_confirms_email_like_any_other(self):
        response = self.register(mode="part_time")
        self.assertRedirects(response, reverse("check_email"))
        self.assertEqual(User.objects.get().profile.mode, Profile.Mode.PART_TIME)
        self.assertEqual(len(mail.outbox), 1)

    def test_existing_email_gets_the_same_response(self):
        make_user()
        new = self.register(email="student2@example.test")
        taken = self.register(email="student1@example.test")
        self.assertEqual((new.status_code, new["Location"]), (taken.status_code, taken["Location"]))
        self.assertEqual(User.objects.count(), 2)
        self.assertEqual(mail.outbox[-1].subject, "You already have an account")

    def test_unconfirmed_email_gets_a_fresh_link_not_the_already_registered_mail(self):
        make_user(verified=False)
        response = self.register()
        self.assertRedirects(response, reverse("check_email"))
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(mail.outbox[-1].subject, "Confirm your email address")
        self.assertIn("/verify/", mail.outbox[-1].body)

    def test_register_sets_the_same_cookies_for_new_unconfirmed_and_confirmed_addresses(self):
        make_user("confirmed@example.test")
        make_user("pending@example.test", verified=False)
        cookies = []
        for email in ("brandnew@example.test", "pending@example.test", "confirmed@example.test"):
            client = Client()
            response = client.post(reverse("register"), {"mode": "full_time", "email": email, "password": PASSWORD})
            cookies.append(sorted(response.cookies))
        self.assertIn(settings.SESSION_COOKIE_NAME, cookies[0])  # a session cookie is set in every case, not none in all
        self.assertEqual(cookies[0], cookies[1])
        self.assertEqual(cookies[1], cookies[2])

    def test_a_different_password_on_an_unconfirmed_account_gets_a_link_but_no_automatic_sign_in(self):
        user = make_user(verified=False)
        self.register(password="another-long-passphrase-77")
        path = link_in(mail.outbox[-1]).replace("http://testserver", "")
        response = self.client.get(path)
        self.assertContains(response, "Email confirmed")
        self.assertNotIn("_auth_user_id", self.client.session)
        user.refresh_from_db()
        self.assertIsNotNone(user.email_verified_at)

    def test_the_same_password_on_an_unconfirmed_account_signs_in_from_the_new_link(self):
        make_user(verified=False)
        self.register()
        response = self.client.get(link_in(mail.outbox[-1]).replace("http://testserver", ""))
        self.assertRedirects(response, reverse("account"), fetch_redirect_response=False)

    def test_the_email_says_welcome_and_offers_activation(self):
        self.register()
        self.assertIn("Welcome", mail.outbox[0].body)
        self.assertIn("Activate my account", mail.outbox[0].body)

    def test_weak_password_is_rejected(self):
        response = self.register(password="password1234")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["password"])
        self.assertFalse(User.objects.exists())


class AccountWithoutProfileTests(TestCase):
    """createsuperuser and the admin make accounts that never went through registration."""

    def test_the_account_page_opens_and_gives_the_account_a_profile(self):
        user = User.objects.create_user("admin@example.test", PASSWORD)
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("account")).status_code, 200)
        self.assertEqual(Profile.objects.get(user=user).mode, Profile.Mode.FULL_TIME)


class VerifyEmailTests(TestCase):
    def setUp(self):
        self.user = make_user(verified=False)
        self.token = signing.dumps({"user": self.user.pk, "email": private_hash(self.user.email)}, salt=VERIFY_SALT)

    def test_link_confirms_email(self):
        response = self.client.get(reverse("verify_email", args=[self.token]))
        self.assertContains(response, "Email confirmed")
        self.user.refresh_from_db()
        self.assertIsNotNone(self.user.email_verified_at)

    def test_link_opened_in_the_browser_that_registered_signs_the_student_in(self):
        self.client.post(reverse("register"), {"mode": "full_time", "email": "student9@example.test", "password": PASSWORD})
        user = User.objects.get(email="student9@example.test")
        response = self.client.get(link_in(mail.outbox[-1]).replace("http://testserver", ""))
        self.assertRedirects(response, reverse("account"), fetch_redirect_response=False)
        self.assertEqual(self.client.session["_auth_user_id"], str(user.pk))

    def test_link_opened_elsewhere_confirms_but_does_not_sign_in(self):
        response = self.client.get(reverse("verify_email", args=[self.token]))
        self.assertContains(response, "Email confirmed")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_a_used_link_does_not_sign_anyone_in_again(self):
        self.client.post(reverse("register"), {"mode": "full_time", "email": "student9@example.test", "password": PASSWORD})
        path = link_in(mail.outbox[-1]).replace("http://testserver", "")
        self.client.get(path)
        other = Client()
        response = other.get(path)
        self.assertContains(response, "Email confirmed")
        self.assertNotIn("_auth_user_id", other.session)

    def test_expired_link_is_refused(self):
        with mock.patch("accounts.views.VERIFY_MAX_AGE", -1):
            response = self.client.get(reverse("verify_email", args=[self.token]))
        self.assertEqual(response.status_code, 400)
        self.user.refresh_from_db()
        self.assertIsNone(self.user.email_verified_at)

    def test_tampered_link_is_refused(self):
        response = self.client.get(reverse("verify_email", args=[self.token + "x"]))
        self.assertEqual(response.status_code, 400)


class LoginTests(TestCase):
    def setUp(self):
        self.user = make_user()
        patcher = mock.patch("accounts.security.time.time", return_value=FIXED_TIME)
        patcher.start()
        self.addCleanup(patcher.stop)

    def login(self, email="student1@example.test", password=PASSWORD, client=None):
        return (client or self.client).post(reverse("login"), {"username": email, "password": password})

    def test_unknown_email_and_wrong_password_get_the_same_error(self):
        unknown = self.login(email="nobody@example.test")
        wrong = self.login(password="not-the-password-99")
        self.assertContains(unknown, "That email and password do not match an account.")
        self.assertEqual(unknown.status_code, wrong.status_code)
        self.assertEqual(unknown.context["form"].errors, wrong.context["form"].errors)

    def test_login_rotates_the_session(self):
        before = self.client.session.session_key
        response = self.login()
        self.assertRedirects(response, reverse("account"))
        self.assertNotEqual(self.client.cookies[settings.SESSION_COOKIE_NAME].value, before)

    def test_email_is_case_insensitive(self):
        self.assertRedirects(self.login(email="STUDENT1@example.TEST"), reverse("account"))

    def test_unverified_user_is_stopped_and_sent_a_new_link(self):
        make_user(email="student2@example.test", verified=False)
        response = self.login(email="student2@example.test")
        self.assertContains(response, "Confirm your email address first")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertIn("/verify/", mail.outbox[-1].body)

    def test_sixth_attempt_for_one_email_is_blocked(self):
        for _ in range(5):
            self.assertEqual(self.login(password="not-the-password-99").status_code, 200)
        self.assertEqual(self.login().status_code, 429)  # blocked even with the right password

    def test_logout_needs_post(self):
        self.login()
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        self.assertRedirects(self.client.post(reverse("logout")), reverse("home"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_post_without_csrf_token_is_refused(self):
        self.assertEqual(self.login(client=Client(enforce_csrf_checks=True)).status_code, 403)


class PasswordResetTests(TestCase):
    def test_reset_link_sets_a_new_password_once(self):
        user = make_user()
        response = self.client.post(reverse("password_reset"), {"email": "student1@example.test"})
        self.assertRedirects(response, reverse("password_reset_done"))
        link = link_in(mail.outbox[0])
        form_page = self.client.get(link, follow=True)  # Django swaps the token for a session marker
        new_password = "quiet-river-candle-77"
        response = self.client.post(
            form_page.redirect_chain[-1][0], {"new_password1": new_password, "new_password2": new_password}
        )
        self.assertRedirects(response, reverse("password_reset_complete"))
        user.refresh_from_db()
        self.assertTrue(user.check_password(new_password))
        self.assertContains(self.client.get(link), "expired or has already been used")

    def test_unknown_email_gets_the_same_response(self):
        response = self.client.post(reverse("password_reset"), {"email": "nobody@example.test"})
        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)


class AccessTests(TestCase):
    def test_private_page_redirects_to_login(self):
        response = self.client.get(reverse("account"))
        self.assertRedirects(response, f"{reverse('login')}?next={reverse('account')}")

    def test_account_page_shows_only_the_signed_in_user(self):
        make_user("student1@example.test")
        make_user("student2@example.test")
        self.client.post(reverse("login"), {"username": "student1@example.test", "password": PASSWORD})
        response = self.client.get(reverse("account"))
        self.assertContains(response, "student1@example.test")
        self.assertNotContains(response, "student2@example.test")

    def test_account_page_leads_to_role_discovery(self):
        make_user()
        self.client.post(reverse("login"), {"username": "student1@example.test", "password": PASSWORD})
        response = self.client.get(reverse("account"))
        self.assertContains(response, f'<a class="pill pill--primary" href="{reverse("jobs:role_discover")}">Find your roles</a>')
        self.assertNotContains(response, "being built")

    def test_part_time_account_shows_the_same_home_with_part_time_first(self):
        make_user(mode=Profile.Mode.PART_TIME)
        self.client.post(reverse("login"), {"username": "student1@example.test", "password": PASSWORD})
        response = self.client.get(reverse("account"))
        self.assertContains(response, f'<a class="pill pill--primary" href="{reverse("jobs:part_time")}">See part-time roles</a>')
        self.assertContains(response, "Your profile")

    def test_both_doors_link_to_cv_help(self):
        for mode, page in ((Profile.Mode.FULL_TIME, "account"), (Profile.Mode.PART_TIME, "jobs:part_time")):
            with self.subTest(mode=mode):
                self.client.force_login(make_user(f"{mode}@example.test", mode=mode))
                self.assertNotContains(self.client.get(reverse(page)), f'href="{reverse("jobs:cv_pack")}"')
                self.assertEqual(self.client.get(reverse("jobs:cv_pack")).status_code, 200)

    def test_part_time_user_on_the_cv_page_is_not_sent_to_the_shortlist(self):
        self.client.force_login(make_user(mode=Profile.Mode.PART_TIME))
        response = self.client.get(reverse("jobs:cv_pack"))
        self.assertContains(response, f'href="{reverse("jobs:part_time")}">Back to part-time roles</a>')
        self.assertNotContains(response, "Your shortlist")

    def test_door_switch_changes_the_profile_from_either_door(self):
        user = make_user()
        self.client.force_login(user)
        for page, mode in (("account", Profile.Mode.PART_TIME), ("jobs:part_time", Profile.Mode.FULL_TIME)):
            with self.subTest(to=mode):
                self.assertContains(self.client.get(reverse(page)), f'name="mode" value="{mode}"')
                response = self.client.post(reverse("switch_door"), {"mode": mode})
                self.assertRedirects(response, reverse("account"), fetch_redirect_response=False)
                user.profile.refresh_from_db()
                self.assertEqual(user.profile.mode, mode)

    def test_door_switch_refuses_unknown_modes_gets_and_visitors(self):
        response = self.client.post(reverse("switch_door"), {"mode": "part_time"})
        self.assertRedirects(response, f"{reverse('login')}?next={reverse('switch_door')}")
        user = make_user()
        self.client.force_login(user)
        self.assertEqual(self.client.post(reverse("switch_door"), {"mode": "admin"}).status_code, 400)
        self.assertEqual(self.client.get(reverse("switch_door")).status_code, 405)
        user.profile.refresh_from_db()
        self.assertEqual(user.profile.mode, Profile.Mode.FULL_TIME)


class DoorCardTests(TestCase):
    def test_the_two_cards_post_the_same_field_and_values(self):
        html = self.client.get(reverse("register")).content.decode()
        for value in ("full_time", "part_time"):
            self.assertRegex(html, rf'<input type="radio" name="mode" value="{value}"')
        for name in ("email", "password"):
            self.assertIn(f'name="{name}"', html)
        for line in ("Full-time job with sponsorship", "Part-time work now"):
            self.assertIn(line, html)
        doors = re.search(r'<fieldset class="doors">.*?</fieldset>', html, re.S).group(0)
        self.assertNotIn("<img", doors)


class AuditTests(TestCase):
    def test_audit_rows_hold_no_email_or_password(self):
        self.client.post(reverse("register"), {"mode": "full_time", "email": "student1@example.test", "password": PASSWORD})
        User.objects.update(email_verified_at=timezone.now())
        self.client.post(reverse("login"), {"username": "student1@example.test", "password": "not-the-password-99"})
        self.client.post(reverse("login"), {"username": "student1@example.test", "password": PASSWORD})
        rows = list(AuditLog.objects.values_list("event", "detail"))
        self.assertLessEqual({"register", "login_failed", "login"}, {event for event, _ in rows})
        for _, detail in rows:
            text = json.dumps(detail)
            self.assertNotIn("@", text)
            self.assertNotIn(PASSWORD, text)


class SendFailureTests(TestCase):
    def setUp(self):
        patcher = mock.patch("accounts.security.time.time", return_value=FIXED_TIME)
        patcher.start()
        self.addCleanup(patcher.stop)

    def broken_mail(self):
        # The real SMTP error carries the recipient address, so logging its text would leak it.
        error = SMTPRecipientsRefused({"student1@example.test": (550, b"/verify/secret-token/")})
        return mock.patch("accounts.emails.send_mail", side_effect=error)

    def register(self):
        return self.client.post(
            reverse("register"), {"mode": "full_time", "email": "student1@example.test", "password": PASSWORD}
        )

    def login(self):
        return self.client.post(reverse("login"), {"username": "student1@example.test", "password": PASSWORD})

    def test_register_keeps_the_account_and_logging_in_sends_the_link_again(self):
        with self.broken_mail(), self.assertLogs("accounts.emails", "ERROR") as logs:
            response = self.register()
        self.assertContains(response, "We could not send the email")
        self.assertContains(response, f'href="{reverse("login")}"')
        output = "\n".join(logs.output)
        self.assertIn("SMTPRecipientsRefused", output)
        for secret in ("@", "/verify/", "Traceback"):
            self.assertNotIn(secret, output)
        self.assertIsNone(User.objects.get().email_verified_at)
        self.login()
        self.assertIn("/verify/", mail.outbox[-1].body)

    def test_a_resend_error_that_is_not_an_os_error_also_gets_the_plain_message(self):
        # Anymail raises these for refused recipients and replies it cannot read; they are not OSError.
        for error in (AnymailRecipientsRefused("student1@example.test refused"), AnymailAPIError("bad reply for student1@example.test")):
            with self.subTest(error=type(error).__name__):
                User.objects.all().delete()
                with mock.patch("accounts.emails.send_mail", side_effect=error), self.assertLogs("accounts.emails", "ERROR") as logs:
                    response = self.register()
                self.assertContains(response, "We could not send the email")
                self.assertIn(type(error).__name__, "\n".join(logs.output))
                self.assertNotIn("@", "\n".join(logs.output))

    def test_after_a_resend_error_logging_in_sends_the_link(self):
        error = AnymailAPIError("rejected")
        with mock.patch("accounts.emails.send_mail", side_effect=error), self.assertLogs("accounts.emails", "ERROR"):
            self.register()
        self.login()
        self.assertIn("/verify/", mail.outbox[-1].body)

    def test_new_and_taken_addresses_look_the_same_when_sending_fails(self):
        with self.broken_mail(), self.assertLogs("accounts.emails", "ERROR"):
            new = self.register()
            taken = self.register()
        self.assertEqual(new.status_code, taken.status_code)
        self.assertEqual(new.content, taken.content)

    def test_unverified_login_does_not_claim_a_link_was_sent(self):
        make_user(verified=False)
        with self.broken_mail(), self.assertLogs("accounts.emails", "ERROR"):
            response = self.login()
        self.assertContains(response, "could not send")
        self.assertNotContains(response, "just sent you")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_check_email_page_says_how_to_ask_again(self):
        self.assertContains(self.client.get(reverse("check_email")), "Log in and we will send the link again")


class CopyTests(SimpleTestCase):
    BANNED = (
        "will sponsor", "guarantee", "psychometric", "complete list",
        "get hired", "land your", "secure a job", "dream job",  # job promises
    )
    REQUIRED_DISCLAIMER = "no job or visa is guaranteed."  # the one sentence every verdict screen must carry

    def test_user_facing_copy_never_promises_sponsorship(self):
        base = Path(settings.BASE_DIR)
        files = [
            *base.glob("templates/**/*.*"),
            *base.glob("content/**/*.*"),
            base / "README.md",
            *(path for name in ("views", "forms", "emails", "models") for path in base.glob(f"*/{name}.py")),
        ]
        self.assertTrue(files)
        for path in files:
            text = path.read_text(encoding="utf-8").lower().replace(self.REQUIRED_DISCLAIMER, "")
            for phrase in self.BANNED:
                self.assertNotIn(phrase, text, f"{phrase!r} in {path.relative_to(base)}")


@override_settings(INVITE_CODE="test-invite")
class InviteCodeTests(TestCase):
    def register(self, **extra):
        data = {"mode": "full_time", "email": "student1@example.test", "password": PASSWORD, **extra}
        return self.client.post(reverse("register"), data)

    def test_the_form_asks_for_the_code(self):
        self.assertContains(self.client.get(reverse("register")), 'name="invite_code"')

    def test_no_code_or_a_wrong_code_creates_nothing_and_sends_nothing(self):
        for extra in ({}, {"invite_code": "wrong"}, {"invite_code": "t\u00e9st"}):
            with self.subTest(extra=extra):
                response = self.register(**extra)
                self.assertTrue(response.context["form"].errors["invite_code"])
        self.assertFalse(User.objects.exists())
        self.assertEqual(len(mail.outbox), 0)

    def test_the_right_code_registers_and_spaces_around_it_are_ignored(self):
        self.assertRedirects(self.register(invite_code="  test-invite "), reverse("check_email"))
        self.assertEqual(User.objects.count(), 1)

    @override_settings(INVITE_CODE="")
    def test_with_no_code_configured_the_form_does_not_ask(self):
        self.assertNotContains(self.client.get(reverse("register")), 'name="invite_code"')

    @override_settings(INVITE_CODE="")
    def test_with_no_code_configured_sign_up_works(self):
        self.assertRedirects(self.register(), reverse("check_email"))
        self.assertEqual(User.objects.count(), 1)


class ProfileTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client.force_login(self.user)

    def save(self, **data):
        return self.client.post(reverse("profile"), data)

    def test_log_out_button_is_on_the_account_page_and_works(self):
        response = self.client.get(reverse("account"))
        self.assertContains(response, f'action="{reverse("logout")}"')
        self.assertContains(response, ">Log out</button>")
        self.assertContains(response, "Complete your profile")
        self.client.post(reverse("logout"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_the_nudge_goes_once_city_and_degree_are_set(self):
        Profile.objects.filter(user=self.user).update(city="Leeds", degree="Business")
        self.assertNotContains(self.client.get(reverse("account")), "Complete your profile")

    def test_details_save_and_past_visa_dates_are_allowed(self):
        ingest = SponsorIngest.objects.create(source_url="x", sha256="a", status="active")
        for i in range(5):
            Sponsor.objects.create(ingest=ingest, organisation_name=f"F{i}", normalised_name=f"F{i}", city="Leeds")
        response = self.save(degree="Business", skills="Excel, SQL", city="Leeds", experience="student",
                             visa_end_date="2020-01-31")
        self.assertRedirects(response, reverse("account"))
        profile = Profile.objects.get(user=self.user)
        self.assertEqual((profile.degree, profile.city, str(profile.visa_end_date)), ("Business", "Leeds", "2020-01-31"))
        self.assertContains(self.client.get(reverse("account")), "has passed")

    def test_long_city_and_bad_date_are_refused(self):
        response = self.save(city="x" * 61, visa_end_date="31/31/2027")
        self.assertEqual(set(response.context["form"].errors), {"city", "visa_end_date"})
        self.assertEqual(Profile.objects.get(user=self.user).city, "")

    def test_days_left_and_the_six_month_warning_are_in_words(self):
        Profile.objects.filter(user=self.user).update(visa_end_date=date.today() + timedelta(days=10))
        self.assertContains(self.client.get(reverse("account")), "10 days left on your visa. That is less than 6 months.")

    def test_another_students_details_never_show(self):
        other = make_user("student2@example.test")
        Profile.objects.filter(user=other).update(degree="Archaeology", city="Truro")
        response = self.client.get(reverse("account"))
        self.assertNotContains(response, "Archaeology")
        self.assertNotContains(response, "Truro")

    def test_privacy_page_names_each_field(self):
        response = self.client.get(reverse("legal:privacy"))
        for words in ("degree subject", "key skills", "city", "experience level", "visa end date", "role families"):
            self.assertContains(response, words)


@override_settings(INVITE_CODE="open-sesame-42")
class InviteLinkTests(TestCase):
    url = reverse("register")

    def field(self, response):
        return response.context["form"]["invite_code"].value()

    def post(self, code):
        return self.client.post(self.url + "?invite=" + code, {
            "invite_code": code, "mode": "full_time", "email": "new@example.test", "password": "plum-orbit-ladder-42",
        })

    def test_the_link_fills_the_visible_field(self):
        response = self.client.get(self.url, {"invite": "open-sesame-42"})
        self.assertEqual(self.field(response), "open-sesame-42")
        self.assertContains(response, 'type="text" name="invite_code"')
        self.assertContains(response, f'action="{self.url}"')  # the post drops the code from the address
        self.assertEqual(response.headers["Referrer-Policy"], "same-origin")

    def test_no_code_leaves_the_field_empty(self):
        self.assertFalse(self.field(self.client.get(self.url)))

    def test_a_wrong_code_still_fails_and_a_right_one_redirects_without_it(self):
        self.assertContains(self.post("wrong"), "That invite code is not right.")
        self.assertFalse(User.objects.filter(email="new@example.test").exists())
        response = self.post("open-sesame-42")
        self.assertEqual(response.headers["Location"], reverse("check_email"))

    @override_settings(INVITE_CODE="")
    def test_open_sign_up_ignores_the_link(self):
        self.assertNotContains(self.client.get(self.url, {"invite": "anything"}), "invite_code")


class FeedbackTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client.force_login(self.user)

    def give(self, page="pricing", **data):
        return self.client.post(reverse("feedback", args=[page]), data)

    def test_an_answer_is_saved_once_and_then_the_question_goes(self):
        self.assertContains(self.client.get(reverse("pricing")), "Would you pay £9.99 for this?")
        self.assertRedirects(self.give(answer="maybe"), reverse("pricing"), fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse("pricing")), "Thanks, we have saved your answer.")
        self.assertNotContains(self.client.get(reverse("pricing")), "Would you pay")
        self.give(answer="no")
        self.assertEqual(list(Feedback.objects.values_list("user", "page", "answer")), [(self.user.pk, "pricing", "no")])

    def test_the_optional_line_is_kept_as_one_short_line(self):
        self.give("shortlist", answer="no", text="  too\nfew  " + "x" * 300)
        text = Feedback.objects.get().text
        self.assertTrue(text.startswith("too few x"))
        self.assertEqual(len(text), 200)

    def test_bad_answers_pages_and_guests_save_nothing(self):
        self.assertEqual(self.give(answer="perhaps").status_code, 400)
        self.assertEqual(self.give("shortlist", answer="maybe").status_code, 400)
        self.assertEqual(self.give("home", answer="yes").status_code, 404)
        self.client.logout()
        self.assertEqual(self.give(answer="yes").status_code, 302)
        self.assertNotContains(self.client.get(reverse("pricing")), "Would you pay")
        self.assertFalse(Feedback.objects.exists())

    def test_staff_see_the_answers_in_admin_and_cannot_edit_them(self):
        self.give("shortlist", answer="yes", text="found two employers")
        url = reverse("admin:accounts_feedback_changelist")
        self.assertEqual(self.client.get(url).status_code, 302)  # not staff
        self.client.force_login(User.objects.create(email="staff@example.test", is_staff=True))
        self.assertContains(self.client.get(url), "found two employers")
        self.assertEqual(self.client.get(reverse("admin:accounts_feedback_add")).status_code, 403)
