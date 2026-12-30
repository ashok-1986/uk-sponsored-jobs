from django.test import TestCase
from django.urls import reverse


class HeroLabelTests(TestCase):
    """Every public hero opens with a small label above its one heading."""

    def test_public_pages_have_a_label(self):
        names = ["register", "check_email", "login", "password_reset", "password_reset_done",
                 "password_reset_complete", "free_tools:how_it_works", "jobs:employer_check"]
        for name in names:
            with self.subTest(name=name):
                self.assertContains(self.client.get(reverse(name)), 'class="eyebrow"')
