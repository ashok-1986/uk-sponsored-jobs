"""Small touches: the homepage tiles and the wait bar."""

import re

from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from config.member_client import MemberClient


class HomeTileTests(TestCase):
    client_class = MemberClient

    def below_the_hero(self):
        html = self.client.get(reverse("home")).content.decode()
        return html[html.index('id="how"') : html.index("</main>")]

    def test_each_step_has_a_number_a_heading_and_one_line(self):
        below = self.below_the_hero()
        steps = re.findall(r'<li class="tile".*?</li>', below, flags=re.S)
        self.assertEqual(len(steps), 3)
        for step, number, heading in zip(steps, (1, 2, 3), (
            "Tell us your degree, skills and city",
            "See 3 to 5 roles that fit, with reasons",
            "See licensed employers near you",
        ), strict=True):
            with self.subTest(heading=heading):
                self.assertEqual((step.count("<h3 "), step.count("<img ")), (1, 1))
                self.assertIn(f"Step {number}", step)
                self.assertIn(heading, step)

    def test_the_licence_band_is_a_statement_not_a_link(self):
        below = self.below_the_hero()
        opening = below.rindex("<", 0, below.index('class="licence-tile"'))  # so a linked band is caught too
        band = below[opening : below.index("</section>", opening)]
        self.assertIn(">A licence is not a job offer</h2>", band)
        self.assertIn("A licence means an employer can sponsor. It does not mean they are hiring.", band)
        self.assertNotIn("<a ", band)

    def test_every_picture_has_alt_text_and_its_size(self):
        images = re.findall(r"<img [^>]*>", self.below_the_hero())
        self.assertEqual(len(images), 4)
        for image in images:
            self.assertRegex(image, r'\salt="\s*[^\s"][^"]*"')
            self.assertIn('width="480" height="360"', image)

    def test_hover_only_answers_a_fine_pointer_and_nothing_transitions_all(self):
        css = (settings.BASE_DIR / "static/css/sketch.css").read_text(encoding="utf-8")
        self.assertNotRegex(css, r"transition:\s*all")
        start = css.index("@media (hover: hover) and (pointer: fine) {")
        end = css.index("\n}", start)
        outside = css[:start] + css[end:]
        # A :hover outside may only cancel movement, as the reduced-motion block does.
        for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", outside):
            if ":hover" in selectors:
                self.assertEqual(body.strip(), "transform: none;", selectors.strip())


class FindingRolesTests(TestCase):
    client_class = MemberClient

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


class ProposedPageTests(TestCase):
    client_class = MemberClient

    def test_no_page_loads_the_giant_wordmark(self):
        for template in (settings.BASE_DIR / "templates").rglob("*.html"):
            with self.subTest(template=template.name):
                self.assertNotRegex(template.read_text(encoding="utf-8"), "TechText|data-tech-text")

    def test_form_labels_have_no_trailing_colon(self):
        for name in ("register", "login", "password_reset"):
            with self.subTest(page=name):
                self.assertNotRegex(self.client.get(reverse(name)).content.decode(), r":</(label|legend)>")

    def test_example_degrees_and_a_quiet_browse_link(self):
        html = self.client.get(reverse("jobs:role_discover")).content.decode()
        for word in ("Business", "Data", "Marketing"):
            self.assertIn(f">{word}</button>", html)
        self.assertIn('class="text-link t-list-copy">Browse degrees and skills</a>', html)

    def test_absence_from_the_list_is_not_called_proof(self):
        html = self.client.get(reverse("free_tools:how_it_works")).content.decode()
        self.assertIn("we cannot confirm a licence", html)
        self.assertNotIn("sponsor a Skilled Worker visa.", html)



class PartTimeFeedbackTests(TestCase):
    client_class = MemberClient

    def test_skip_link_radius_and_order(self):
        html = self.client.get(reverse("jobs:part_time"), {"town": "Leeds"}).content.decode()
        self.assertIn('href="#main"', html)
        self.assertIn('<main id="main"', html)
        self.assertIn("within 20 miles of Leeds", html)
        self.assertLess(html.index('class="results-list role-cards"'), html.index('class="street container"'))
