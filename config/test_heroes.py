from django.test import Client, TestCase
from django.urls import reverse
from config.member_client import MemberClient

BLANK = "Type an employer's legal name"


class HeroLabelTests(TestCase):
    """Every public hero opens with its own label directly above its heading."""
    client_class = MemberClient


    def test_public_pages_have_their_label_above_the_heading(self):
        labels = {
            "register": "Get started", "check_email": "One more step", "login": "Welcome back",
            "password_reset": "Password", "password_reset_done": "Password",
            "password_reset_complete": "Password",
            # How it works is left out: its opening is the owner's Orbit Hero, which has no label above the title.
            "jobs:employer_check": "Check an employer",
        }
        for name, label in labels.items():
            with self.subTest(name=name):
                self.assertRegex(
                    (Client() if name == "login" else self.client).get(reverse(name)).content.decode(),  # a signed-in account is redirected
                    rf'class="(?:hero|panel panel--centred)">\s*<p class="eyebrow">{label}</p>\s*<h1',
                )


class EmptyCheckTests(TestCase):
    """The check form jumps to the results, so an empty submission must say something there."""
    client_class = MemberClient


    def test_blank_submission_shows_a_message(self):
        url = reverse("jobs:employer_check")
        for q in ("", "  \n  "):
            with self.subTest(q=q):
                self.assertContains(self.client.get(url, {"q": q}), BLANK)
        self.assertNotContains(self.client.get(url), BLANK)
