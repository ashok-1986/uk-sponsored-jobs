"""Three small touches: the changing headline word, the task cards and the wait bar."""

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


class TaskCardTests(TestCase):
    def test_three_task_cards_follow_the_hero_and_need_no_picture(self):
        html = self.client.get(reverse("home")).content.decode()
        places = [html.index(t) for t in ("hero-note", "Find your roles</h3>", "Search licensed sponsors", "Check your visa time</h3>")]
        self.assertEqual(places, sorted(places))
        below = html[html.index('class="task-section"') : html.index("</main>")]
        self.assertNotIn("<img", below)
        for name in ("jobs:role_discover", "free_tools:visa_runway", "free_tools:how_it_works"):
            self.assertIn(f'href="{reverse(name)}"', below)
        self.assertIn(f'action="{reverse("jobs:search")}"', below)
        self.assertIn('name="q"', below)
        self.assertNotIn("pill--primary", below)  # the hero holds the one primary button
        self.assertEqual(below.count("A licence is not a job offer."), 1)
        self.assertIn('<h2 class="t-heading">A licence is not a job offer.</h2>', below)  # reachable by heading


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
