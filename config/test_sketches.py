"""The sketch images: the built files and the one include that shows them."""

import re

from django.conf import settings
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Profile, User
from reference.models import LaunchRole, SocOccupation, SocSicMap

SKETCHES = settings.BASE_DIR / "static" / "images" / "sketches"


class SketchFileTests(SimpleTestCase):
    def test_every_master_is_built_within_its_size_limit(self):
        self.assertEqual(sorted(m.stem for m in (SKETCHES / "src").iterdir()),
                         ["cv-sheet", "empty-street", "licence-not-job", "role-desk", "runway",
                          "street-back", "street-front", "street-middle", "town"])
        for name in ("cv-sheet", "empty-street", "role-desk",
                     "licence-not-job-wide", "role-desk-wide", "runway-wide", "town-wide"):
            for width, limit in ((480, 25_000), (960, 60_000)):
                with self.subTest(name=name, width=width):
                    self.assertLessEqual((SKETCHES / f"{name}-{width}.webp").stat().st_size, limit)
        for part in ("back", "middle", "front"):
            for width, limit in ((800, 60_000), (1600, 180_000)):
                with self.subTest(name=part, width=width):
                    self.assertLessEqual((SKETCHES / f"street-{part}-{width}.webp").stat().st_size, limit)


class SketchIncludeTests(SimpleTestCase):
    def test_it_carries_alt_size_and_both_widths_and_loads_lazily(self):
        html = render_to_string("includes/sketch.html", {"name": "role-desk", "alt": "A street", "caption": "Find a town"})
        for part in ('alt="A street"', 'width="480"', 'height="480"', 'loading="lazy"', 'decoding="async"', 'sizes="240px"',
                     "role-desk-480.webp 480w", "role-desk-960.webp 960w", "Find a town</figcaption>"):
            self.assertIn(part, html)

    def test_an_eager_one_is_not_lazy_and_needs_no_caption(self):
        html = render_to_string("includes/sketch.html", {"name": "role-desk", "alt": "", "eager": True})
        self.assertIn('alt=""', html)
        self.assertNotIn("loading=", html)
        self.assertNotIn("figcaption", html)


class SketchStateTests(TestCase):
    def assert_one_sketch(self, html, lazy):
        images = [tag for tag in re.findall(r"<img [^>]*>", html) if "/sketches/" in tag]  # not the header logo
        self.assertEqual(len(images), 1)
        for part in (' alt="', " width=", " height="):
            self.assertIn(part, images[0])
        self.assertEqual('loading="lazy"' in images[0], lazy)

    def signed_in(self):
        user = User.objects.create_user("sketch@example.test", "plum-orbit-ladder-42")
        user.email_verified_at = timezone.now()
        user.save()
        Profile.objects.create(user=user, mode=Profile.Mode.FULL_TIME)
        self.client.force_login(user)

    def test_empty_results_show_one_line_and_one_button(self):
        self.signed_in()
        SocOccupation.objects.create(code="2134", title="Programmers")
        SocSicMap.objects.create(soc_id="2134", sic_code="62090", reason="Fake reason for tests")
        LaunchRole.objects.create(
            slug="fake", title="Fake", main_soc_id="2134", sponsor_status="sponsorable", review_status="reviewed"
        )
        for url, line in (
            (reverse("jobs:shortlist") + "?role_code=2134", "No results. A missing name is not a no."),
            (reverse("jobs:search") + "?q=zzzzzzzz", "No results. A missing name is not a no."),
            (reverse("jobs:company_index") + "?q=zzzzzzzz", "No companies match. A missing name is not a no."),
            (reverse("jobs:role_discover") + "?degree=zzzzzzzz", "No role families found. Try a broader degree."),
        ):
            with self.subTest(url=url):
                html = self.client.get(url).content.decode()
                self.assertIn(line, html)
                self.assert_one_sketch(html, lazy=True)

    def test_no_matching_role_has_a_heading_and_advice_for_what_was_typed(self):
        self.signed_in()
        url = reverse("jobs:role_discover")
        html = self.client.get(url + "?skills=zzzzzzzz").content.decode()
        self.assertIn('<h2 class="eyebrow">No matches</h2>', html)
        self.assertIn("Try adding more skills.", html)
        self.assertNotIn("broader degree", html)

    def test_role_start_and_cv_pages_carry_their_sketch(self):
        self.signed_in()
        html = self.client.get(reverse("jobs:role_discover")).content.decode()
        self.assertIn("Tell us your degree and your skills.", html)
        self.assertIn("check each role against the official list", html)
        self.assert_one_sketch(html, lazy=True)
        html = self.client.get(reverse("jobs:cv_pack")).content.decode()
        self.assertIn("We do not store your CV.", html)
        self.assert_one_sketch(html, lazy=True)  # below the form, so below the first screen on a phone

    def test_the_404_page_has_one_button(self):
        response = self.client.get("/no-such-page/")
        html = response.content.decode()
        self.assertEqual(response.status_code, 404)
        self.assert_one_sketch(html[html.index("<main ") :], lazy=False)


class ServerErrorPageTests(SimpleTestCase):  # SimpleTestCase fails on any database query
    def test_the_500_page_uses_a_plain_image_path(self):
        html = render_to_string("500.html")
        self.assertIn('<img src="/static/images/sketches/empty-street-480.webp" width="480" height="480" alt="">', html)
