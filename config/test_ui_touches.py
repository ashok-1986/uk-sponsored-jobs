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

    def test_the_word_stops_if_reduced_motion_is_turned_on_later(self):
        script = (settings.BASE_DIR / "static/js/rotate.js").read_text(encoding="utf-8")
        callback = script.split("setInterval(")[1]
        # All three must hold together: any one of them keeps the word still.
        self.assertIn("if (!hovered && !paused && !reduced.matches)", callback)


class PillarTests(TestCase):
    def test_three_pillars_follow_the_hero_in_order(self):
        html = self.client.get(reverse("home")).content.decode()
        places = [html.index(t) for t in ("hero-note", "Pick your role", "Find sponsors in your town", "See your visa time left")]
        self.assertEqual(places, sorted(places))
        self.assertEqual(html[:html.index('id="stakes"')].count("<figure"), 3)


class FindingRolesTests(TestCase):
    def test_role_discovery_announces_the_wait_without_faking_progress(self):
        html = self.client.get(reverse("jobs:role_discover")).content.decode()
        self.assertIn("data-finding", html)
        self.assertIn('role="status"', html)
        self.assertIn("js/finding.js", html)
        self.assertNotIn("<progress", html)  # nothing here knows how far along it is
        script = (settings.BASE_DIR / "static/js/finding.js").read_text(encoding="utf-8")
        self.assertNotIn("aria-busy", script)  # a busy ancestor can silence the status message
        self.assertIn('"data-busy"', script)
        self.assertIn('addEventListener("pageshow"', script)  # the back button restores the page from cache
        handler = script.split('addEventListener("pageshow"')[1].split("});")[0]  # the handler's own body
        self.assertIn('removeAttribute("data-busy")', handler)
        self.assertIn("Finding roles...", script)
