"""The sketch images: the built files and the one include that shows them."""

from django.conf import settings
from django.template.loader import render_to_string
from django.test import SimpleTestCase

SKETCHES = settings.BASE_DIR / "static" / "images" / "sketches"


class SketchFileTests(SimpleTestCase):
    def test_every_master_is_built_within_its_size_limit(self):
        masters = list((SKETCHES / "src").iterdir())
        self.assertEqual(len(masters), 12)
        for master in masters:
            for width, limit in ((480, 25_000), (960, 60_000)):
                with self.subTest(master=master.stem, width=width):
                    self.assertLessEqual((SKETCHES / f"{master.stem}-{width}.webp").stat().st_size, limit)


class SketchIncludeTests(SimpleTestCase):
    def test_it_carries_alt_size_and_both_widths_and_loads_lazily(self):
        html = render_to_string("includes/sketch.html", {"name": "town", "alt": "A street", "caption": "Find a town"})
        for part in ('alt="A street"', 'width="480"', 'height="480"', 'loading="lazy"', 'decoding="async"', 'sizes="(min-width: 768px) 240px, 90vw"',
                     "town-480.webp 480w", "town-960.webp 960w", "Find a town</figcaption>"):
            self.assertIn(part, html)

    def test_an_eager_one_is_not_lazy_and_needs_no_caption(self):
        html = render_to_string("includes/sketch.html", {"name": "town", "alt": "", "eager": True})
        self.assertIn('alt=""', html)
        self.assertNotIn("loading=", html)
        self.assertNotIn("figcaption", html)
