"""The login gate: what a visitor can open, and that login sends a student back to the page they asked for."""
from urllib.parse import quote

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User

PUBLIC_PAGES = ["/", "/api/health/", "/how-it-works/", "/legal/privacy/", "/legal/terms/", "/register/",
                "/register/check-email/", "/login/", "/password-reset/", "/password-reset/sent/", "/password-reset/done/"]
GATED_PAGES = [
    "/jobs/", "/jobs/discover/", "/jobs/shortlist/", "/jobs/check/", "/jobs/part-time/", "/jobs/companies/",
    "/jobs/companies/00000000/", "/jobs/vacancies/", "/jobs/vacancy/1/", "/jobs/cv-pack/", "/account/",
    "/disciplines/", "/disciplines/degree/law/", "/disciplines/skill/python/", "/disciplines/occupation/2134/",
    "/tools/visa-runway/", "/tools/occupations/", "/tools/occupations/2134/", "/tools/register/", "/stories/",
    "/stories/how-the-names-were-matched/",
]
TOOL_LINKS = ["jobs:role_discover", "jobs:part_time", "jobs:search", "jobs:employer_check", "free_tools:visa_runway"]


class VisitorTests(TestCase):
    def test_public_pages_open(self):
        for url in PUBLIC_PAGES:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_every_tool_page_sends_a_visitor_to_login_and_back(self):
        for url in GATED_PAGES:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response["Location"], f"/login/?next={url}")

    def test_the_webhook_refuses_a_bad_body_without_asking_for_a_login(self):
        response = self.client.post("/billing/webhook/sumup/", "not json", content_type="application/json")
        self.assertEqual(response.status_code, 400)

    def test_public_pages_show_a_visitor_no_tool_links(self):
        for url in ("/", "/how-it-works/", "/legal/privacy/", "/login/"):
            html = self.client.get(url).content.decode()
            for name in TOOL_LINKS:
                with self.subTest(url=url, link=name):
                    self.assertNotIn(f'href="{reverse(name)}"', html)


class LoginReturnTests(TestCase):
    def setUp(self):
        user = User.objects.create_user(email="back@example.test", password="a-long-test-passphrase")
        User.objects.filter(pk=user.pk).update(is_active=True, email_verified_at=timezone.now())

    def log_in(self, next_url):
        return self.client.post(f"/login/?next={quote(next_url)}",
                                {"username": "back@example.test", "password": "a-long-test-passphrase"})

    def test_login_returns_to_the_page_asked_for(self):
        self.assertEqual(self.log_in("/jobs/discover/?degree=Law")["Location"], "/jobs/discover/?degree=Law")

    def test_login_never_leaves_the_site(self):
        for bad in ("https://evil.example/", "//evil.example/"):
            with self.subTest(next=bad):
                self.client.logout()
                self.assertNotIn("evil.example", self.log_in(bad)["Location"])

    def test_a_signed_in_student_opens_the_tools(self):
        self.client.force_login(User.objects.get(email="back@example.test"))
        for url in GATED_PAGES[:5] + ["/jobs/companies/", "/jobs/vacancies/", "/disciplines/", "/tools/visa-runway/"]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)
