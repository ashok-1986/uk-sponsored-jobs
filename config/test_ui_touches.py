"""Three small touches: the changing headline word, the pillars and the wait bar."""

from django.conf import settings
from django.test import TestCase
from django.urls import reverse


class RotatingWordTests(TestCase):
    def test_the_headline_starts_on_the_first_role_and_says_administrator_is_part_time(self):
        html = self.client.get(reverse("home")).content.decode()
        self.assertIn('data-rotate="a Business analyst.|a Data analyst.|an Administrator.">a Business analyst.</span>', html)
        self.assertIn("a Business analyst, a Data analyst or an Administrator.", html)  # read once by screen readers
        self.assertIn("Administrator is part-time work only. It does not lead to sponsorship.", html)
        self.assertIn("data-rotate-toggle", html)  # keyboard users can pause it
        self.assertIn("js/rotate.js", html)
