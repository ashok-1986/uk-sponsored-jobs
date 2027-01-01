"""Phase 2: the component library.

Two things are checked here. The markup each partial emits, and the rules the
stylesheets have to keep: weight at 500, no shadows, no scaling, and motion
limited to a change of fill or ink.
"""

import re
from pathlib import Path

from django.conf import settings
from django.template.loader import render_to_string
from django.test import SimpleTestCase

CSS_DIR = Path(settings.BASE_DIR, "static", "css")

NUMBERED_ITEMS = [
    {"title": "Check before you apply", "copy": "See whether the employer is on the register."},
    {"title": "Check the route", "copy": "A licence covers a route, not every job."},
]

CAPABILITY_ITEMS = [
    {"title": "Search the register", "copy": "Filter by name, town and route."},
    {"title": "See the match quality", "copy": "Every result says how close the match was."},
]

EDITORIAL_ITEMS = [
    {
        "url": "/notes/one/",
        "link_label": "Read the note",
        "meta": "2026-12-04",
        "title": "What the register actually says",
        "copy": "A short explanation of the columns and what they do not mean.",
    },
    {
        "url": "/notes/two/",
        "link_label": "Read the note",
        "meta": "2026-12-05",
        "title": "How the names were matched",
        "copy": "The bands, the thresholds and what a questionable match means.",
    },
]

PROOF_ITEMS = [
    {
        "date": "2026-12-04",
        "title": "Register published",
        "copy": "142,600 rows loaded from the gov.uk publication.",
        "url": "https://www.gov.uk/government/publications/register-of-licensed-sponsors-workers",
        "link_label": "gov.uk",
    },
    {
        "date": "2026-12-05",
        "title": "Companies House snapshot",
        "copy": "5,696,300 live companies staged for matching.",
    },
]

INDEX_CARD = {
    "url": "/notes/",
    "eyebrow": "All notes",
    "title": "Every note we have written",
    "action": "Open the collection",
}

BANDS = [
    {"key": "clean", "label": "Clean", "count": 108310, "count_label": "108,310", "share": 85.3, "share_label": "85.3%"},
    {"key": "questionable", "label": "Questionable", "count": 6311, "count_label": "6,311", "share": 5.0, "share_label": "5.0%"},
    {"key": "unmatched", "label": "Unmatched", "count": 12338, "count_label": "12,338", "share": 9.7, "share_label": "9.7%"},
]

# name, context. Every partial in the library, with a context that exercises it.
PARTIALS = [
    ("partials/eyebrow.html", {"label": "From the register"}),
    ("partials/section_head.html", {"eyebrow": "Proof", "title": "What we can show", "support": "Only what the data supports.", "align": "center"}),
    ("partials/numbered_cards.html", {"items": NUMBERED_ITEMS}),
    ("partials/capability_list.html", {"items": CAPABILITY_ITEMS}),
    ("partials/editorial_card.html", {"item": EDITORIAL_ITEMS[0]}),
    ("partials/editorial_cards.html", {"items": EDITORIAL_ITEMS}),
    ("partials/index_card.html", {"card": INDEX_CARD}),
    ("partials/proof_ledger.html", {"items": PROOF_ITEMS}),
    ("partials/match_figure.html", {"bands": BANDS, "total_label": "126,959", "total_copy": "organisations in the register"}),
    ("partials/mechanism_plate.html", {}),
]


def css_text(skip=()) -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in sorted(CSS_DIR.glob("*.css")) if path.name not in skip)


def strip_comments(text: str) -> str:
    return re.sub(r"/\*.*?\*/", "", text, flags=re.S)


class PartialMarkupTests(SimpleTestCase):
    def test_eyebrow_carries_the_label(self):
        html = render_to_string("partials/eyebrow.html", {"label": "From the register"})
        self.assertIn('class="eyebrow"', html)
        self.assertIn("From the register", html)

    def test_section_head_centres_when_asked(self):
        html = render_to_string(
            "partials/section_head.html",
            {"eyebrow": "Proof", "title": "What we can show", "support": "Only what the data supports.", "align": "center"},
        )
        self.assertIn("section-head--center", html)
        self.assertIn("section-head__title", html)
        self.assertIn("section-head__support", html)
        self.assertLess(html.index("section-head__title"), html.index("section-head__support"))

    def test_numbered_cards_zero_pad_the_index(self):
        html = render_to_string("partials/numbered_cards.html", {"items": NUMBERED_ITEMS})
        self.assertIn(">01<", html)
        self.assertIn(">02<", html)
        self.assertEqual(html.count("numbered-card__title"), len(NUMBERED_ITEMS))

    def test_numbered_cards_accept_an_explicit_index(self):
        html = render_to_string(
            "partials/numbered_cards.html",
            {"items": [{"index": 7, "title": "A title", "copy": "A line."}]},
        )
        self.assertIn(">07<", html)

    def test_capability_rows_put_the_copy_under_the_title(self):
        html = render_to_string("partials/capability_list.html", {"items": CAPABILITY_ITEMS})
        self.assertIn("capability-row__mark", html)
        self.assertLess(html.index("capability-row__title"), html.index("capability-row__copy"))
        self.assertIn('aria-hidden="true"', html)  # the yellow square is decoration

    def test_editorial_card_ends_with_a_decorative_arrow(self):
        html = render_to_string("partials/editorial_card.html", {"item": EDITORIAL_ITEMS[0]})
        self.assertIn("editorial-card__title", html)
        self.assertIn("arrow-notch", html)
        notch = html[html.index("arrow-notch") :]
        self.assertIn('aria-hidden="true"', notch)
        self.assertNotIn("tabindex", notch)  # the notch is never a tab stop
        self.assertNotIn("<a", notch)

    def test_editorial_row_takes_the_collection_card_last(self):
        html = render_to_string("partials/editorial_cards.html", {"items": EDITORIAL_ITEMS, "index_card": INDEX_CARD})
        self.assertEqual(html.count("editorial-card__title"), len(EDITORIAL_ITEMS))
        self.assertIn("index-card", html)
        self.assertLess(html.index("editorial-card__title"), html.index("index-card"))

    def test_index_card_is_one_link_with_an_arrow(self):
        html = render_to_string("partials/index_card.html", {"card": INDEX_CARD})
        self.assertEqual(html.count("<a "), 1)
        self.assertIn("index-card__eyebrow", html)
        self.assertIn("index-card__title", html)
        self.assertIn("Open the collection", html)

    def test_proof_ledger_orders_date_title_copy(self):
        html = render_to_string("partials/proof_ledger.html", {"items": PROOF_ITEMS})
        self.assertLess(html.index("proof-cell__date"), html.index("proof-cell__title"))
        self.assertLess(html.index("proof-cell__title"), html.index("proof-cell__copy"))
        self.assertEqual(html.count("proof-cell__date"), len(PROOF_ITEMS))

    def test_proof_ledger_marks_the_source_arrow_as_decoration(self):
        html = render_to_string("partials/proof_ledger.html", {"items": PROOF_ITEMS})
        link = html[html.index("proof-cell__link") :]
        self.assertIn('aria-hidden="true"', link)

    def test_match_figure_states_the_share_and_measures_it(self):
        html = render_to_string(
            "partials/match_figure.html",
            {"bands": BANDS, "total_label": "126,959", "total_copy": "organisations in the register"},
        )
        self.assertIn("108,310", html)
        self.assertIn("85.3%", html)
        self.assertIn('value="85.3"', html)
        self.assertIn("126,959", html)
        self.assertEqual(html.count("band-row__meter"), len(BANDS))
        # The meter is a measurement, not a control, so it needs a spoken label.
        self.assertIn("aria-label=", html)

    def test_mechanism_plate_draws_four_numbered_stages(self):
        html = render_to_string("partials/mechanism_plate.html")
        for number in ("01", "02", "03", "04"):
            self.assertIn(f">{number}</text>", html)
        self.assertIn('class="plate-slab plate-slab--face"', html)  # the top face
        self.assertIn("Companies House", html)
        self.assertIn('role="img"', html)
        self.assertIn("aria-label=", html)

    def test_every_class_a_partial_emits_has_a_rule(self):
        styles = css_text()
        for name, context in PARTIALS:
            html = render_to_string(name, context)
            for class_attribute in re.findall(r'class="([^"]+)"', html):
                for token in class_attribute.split():
                    with self.subTest(partial=name, class_name=token):
                        self.assertIn(f".{token}", styles)

    def test_the_library_needs_nothing_the_csp_blocks(self):
        for name, context in PARTIALS:
            html = render_to_string(name, context)
            with self.subTest(partial=name):
                self.assertNotRegex(html, r"\sstyle=")
                self.assertNotRegex(html, r"\son[a-z]+=")
                self.assertNotIn("<script", html)


class StylesheetRuleTests(SimpleTestCase):
    def setUp(self):
        # The one exception, asked for by the owner ("make the hero exactly like the one I shared"): the How it
        # works hero is a port of a third-party design that uses shadows, weight 600, scaling and timed motion.
        self.styles = css_text(skip=("orbit-hero.css",))
        self.code = strip_comments(self.styles)

    def test_no_shadows_or_frosted_panels(self):
        self.assertNotIn("box-shadow", self.code)
        self.assertNotIn("backdrop-filter", self.code)

    def test_no_viewport_width_hacks(self):
        # 100vw ignores the scrollbar width and is what caused the horizontal overflow.
        self.assertNotIn("100vw", self.code)

    def test_weight_stays_at_500(self):
        # The one exception, asked for by the owner: error messages are bold red so a failure is obvious.
        errors = re.compile(r"\.errorlist, p\.error-text, h2\.error-text\s*\{[^}]*\}")
        rule = errors.search(self.code)
        self.assertIn("var(--color-error)", rule.group())
        self.assertIn("font-weight: 600", rule.group())
        code = errors.sub("", self.code)
        self.assertNotRegex(code, r"font-weight:\s*(600|700|800|900|bold)")
        self.assertNotRegex(code, r"font:\s*[^;}]*\b(600|700|800|900|bold)\b")

    def without_home_tiles(self):
        # The one exception, asked for by the owner: the homepage tiles lift, press and fade in.
        # A rule is exempt only if every selector in it is a tile's, so nothing else can hide beside one.
        tile = re.compile(r"\.(?:licence-tile|tile(?:__\w+)?)(?![\w-])")
        return re.sub(r"([^{}]+)\{[^{}]*\}",
                      lambda rule: "" if all(map(tile.search, rule[1].split(","))) else rule[0], self.code)

    def test_nothing_scales_or_lifts(self):
        self.assertNotRegex(self.without_home_tiles(), r"transform:\s*scale")
        self.assertNotRegex(self.without_home_tiles(), r"translateY\(\s*-\d")

    def test_hover_rules_apply_only_to_a_mouse_or_trackpad(self):
        unguarded = re.sub(r"@media \(hover: hover\) and \(pointer: fine\) \{(?:[^{}]*\{[^{}]*\})+\s*\}", "", self.code)
        for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", unguarded):
            # The reduced-motion block may name :hover only to cancel movement.
            if ":hover" in selectors and body.strip() != "transform: none;":
                self.fail(f"unguarded hover rule: {selectors.strip()}")

    def test_motion_is_only_a_change_of_fill_or_ink(self):
        declarations = re.findall(r"transition:\s*([^;}]+)", self.without_home_tiles())
        self.assertTrue(declarations, "the stylesheets should declare their transitions")
        for declaration in declarations:
            for part in declaration.split(","):
                part = part.strip()
                if part == "none":  # the reduced-motion block turns them all off
                    continue
                with self.subTest(transition=part):
                    self.assertIn(part.split()[0], {"background-color", "color"})
                    self.assertIn("0.2s", part)

    def test_components_use_tokens_rather_than_raw_colours(self):
        components = (CSS_DIR / "components.css").read_text(encoding="utf-8")
        for hex_colour in re.findall(r"#[0-9a-fA-F]{3,8}\b", strip_comments(components)):
            self.fail(f"components.css hardcodes {hex_colour}; use a token instead")

    def test_the_marker_is_never_a_full_width_background(self):
        # Yellow belongs to the highlighter, the small squares and one hover fill.
        # It must never become the background of a section or a card. As ink it is
        # allowed: the collection card carries a yellow eyebrow.
        used = 0
        for selector, declarations in re.findall(r"([^{}]+)\{([^{}]*)\}", self.code):
            if "var(--color-marker)" not in declarations:
                continue
            used += 1
            gradients = [d for d in re.findall(r"background-image:\s*([^;]+)", declarations) if "var(--color-marker)" in d]
            solids = [d for d in re.findall(r"background(?:-color)?:\s*([^;]+)", declarations) if "var(--color-marker)" in d]
            if gradients or not solids:
                continue
            with self.subTest(selector=selector.strip()):
                self.assertTrue(
                    re.search(r"width:\s*9px", declarations) or ".pill--secondary" in selector,
                    "the yellow marker must stay a small mark, a gradient or a hover fill",
                )
        self.assertGreater(used, 0, "the marker colour should be in use")
