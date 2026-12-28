from django.conf import settings
from pathlib import Path
"""Phase 3: the landing narrative.

Three things are checked here. The page tells the truth: every figure it states
comes from a recorded match run, and when no run has been recorded the fact
sections are omitted rather than guessed at. It surfaces the legal wording.
And it stays inside the rules DESIGN.md sets: no inline styles, no event
handlers, and no copy that promises a job or a sponsorship.
"""
import re

from django.test import TestCase
from django.urls import reverse

from reference.legal import legal_copy
from sponsors.models import IndexRun, SponsorIngest

import datetime

# Copy that would turn a licence into a promise. None of it may appear.
BANNED_PHRASES = (
    "will sponsor",
    "we sponsor",
    "guarantee",
    "guaranteed",
    "psychometric",
    "complete list",
    "full list",
    "all vacancies",
    "apply now and get",
)


class LandingPageTestCase(TestCase):
    """The landing page, with and without a recorded run behind it."""

    def make_run(self):
        """Record a match run with the same shape as the real one."""
        ingest = SponsorIngest.objects.create(
            source_url="https://assets.publishing.service.gov.uk/media/6b127d53/example.csv",
            sha256="a" * 64,
            published_on=datetime.date(2026, 12, 4),
            row_count=142600,
            status=SponsorIngest.Status.ACTIVE,
        )
        return IndexRun.objects.create(
            ingest=ingest,
            snapshot_date="2026-12-04",
            live_companies=5696300,
            register_rows=142600,
            unique_entries=126959,
            clean_rows=121256,
            questionable_rows=7306,
            unmatched_rows=14038,
            clean_entries=108310,
            questionable_entries=6311,
            unmatched_entries=12338,
            exact_rows=121147,
            fuzzy_rows=7415,
        )

    def get_landing(self):
        return self.client.get(reverse("home"))

    def test_the_page_renders_without_a_recorded_run(self):
        """With nothing recorded, the page still renders and claims no figures."""
        response = self.get_landing()
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        # No run, so no figures and no fact sections.
        self.assertNotIn("142,600", html)
        self.assertNotIn("126,959", html)
        self.assertNotIn("band-figure", html)
        self.assertNotIn("proof-ledger", html)
        self.assertNotIn("numbered-card", html)

    def test_the_page_shows_the_recorded_figures(self):
        run = self.make_run()
        html = self.get_landing().content.decode()
        # The headline numbers, read from the run.
        self.assertIn("142,600", html)
        self.assertIn("126,959", html)
        self.assertIn("5,696,300", html)
        self.assertIn("108,310", html)
        self.assertIn("6,311", html)
        self.assertIn("12,338", html)
        # The organisation bands, with their shares.
        self.assertIn("85.3%", html)
        self.assertIn("5.0%", html)
        self.assertIn("9.7%", html)
        # The dates, so every figure is dated.
        self.assertIn("2026-12-04", html)
        self.assertEqual(run.ingest.published_on.isoformat(), "2026-12-04")

    def test_the_page_links_to_the_source_it_reads_from(self):
        self.make_run()
        html = self.get_landing().content.decode()
        self.assertIn("assets.publishing.service.gov.uk", html)
        self.assertIn("gov.uk", html)

    def test_every_legal_key_is_surfaced(self):
        """The disclaimer wording is shown, not just filed away in the footer."""
        self.make_run()
        html = self.get_landing().content.decode()
        copy = legal_copy()
        for key in ("licence_only", "not_advice", "not_complete"):
            with self.subTest(key=key):
                self.assertIn(copy[key], html)

    def test_the_page_never_promises_a_job_or_a_sponsorship(self):
        self.make_run()
        html = self.get_landing().content.decode()
        lowered = html.lower()
        for phrase in BANNED_PHRASES:
            with self.subTest(phrase=phrase):
                self.assertNotIn(phrase, lowered)

    def test_the_page_states_the_difference_between_a_licence_and_a_job(self):
        """The core promise of the site, in the reader's own words."""
        self.make_run()
        html = self.get_landing().content.decode()
        self.assertIn("It is not a job offer", html)
        self.assertIn("not a list of jobs", html)

    def test_the_page_needs_nothing_the_csp_blocks(self):
        """The stylesheet has no unsafe-inline, so no inline style may survive."""
        self.make_run()
        html = self.get_landing().content.decode()
        self.assertNotRegex(html, r"\sstyle=")
        self.assertNotRegex(html, r"\son[a-z]+=")

    def test_the_animated_title_comes_before_the_promise(self):
        self.make_run()
        html = self.get_landing().content.decode()
        self.assertLess(html.index("tech-text-hero"), html.index("data-pathway-hero"))
        self.assertLess(html.index("data-pathway-hero"), html.index("hero-actions"))

    def test_the_opening_stages_three_phrases_over_the_pathway_scene(self):
        html = self.get_landing().content.decode()
        self.assertEqual(html.count('class="pathway__layer"'), 4)  # far, mid, near and tag canvases, all decorative
        self.assertIn("js/pathway-hero.js", html)
        self.assertEqual(html.count('class="orbit-line'), 3)

    def test_the_match_diagram_shares_the_page_columns_and_builds_in_stage_order(self):
        base = Path(settings.BASE_DIR)
        css = (base / "static/css/components.css").read_text(encoding="utf-8")
        self.assertIn(".split-chapter, .mechanism { grid-template-columns: repeat(2, 1fr); gap: var(--space-56); }", css)
        html = self.get_landing().content.decode()
        for stage in (1, 2, 3, 4):
            with self.subTest(stage=stage):
                self.assertIn(f"stage-{stage}", html)
                self.assertIn(f".stage-{stage} {{ animation-range:", css)

    def test_every_spacing_token_in_use_is_defined(self):
        base = Path(settings.BASE_DIR) / "static/css"
        tokens = (base / "tokens.css").read_text(encoding="utf-8")
        used = re.findall(r"var\((--space-\d+)\)", (base / "components.css").read_text(encoding="utf-8"))
        self.assertEqual(sorted({name for name in used if f"{name}:" not in tokens}), [])

    def test_without_a_run_the_check_chapter_has_no_empty_column(self):
        html = self.get_landing().content.decode()
        media = html[html.index('class="split-chapter__media"') : html.index('class="statement-band"')]
        self.assertIn("capability-list", media)

    def test_the_headline_names_a_role_path(self):
        html = self.get_landing().content.decode()
        headline = re.search(r"<h1[^>]*>(.*?)</h1>", html, flags=re.S).group(1)
        self.assertTrue(re.sub(r"<[^>]+>", "", headline).startswith("Find your path as "))

    def test_the_two_actions_are_an_ink_pill_and_a_pale_pill(self):
        self.make_run()
        html = self.get_landing().content.decode()
        actions = html[html.index("hero-actions") : html.index("hero-note")]
        self.assertIn("pill--primary", actions)
        self.assertIn("pill--secondary", actions)
        self.assertEqual(actions.count("<a "), 2)
        self.assertLess(actions.index("pill--primary"), actions.index("pill--secondary"))

    def test_the_mechanism_plate_is_labelled_for_a_screen_reader(self):
        self.make_run()
        html = self.get_landing().content.decode()
        self.assertIn('role="img"', html)
        self.assertIn("plate-label", html)
        self.assertIn("Companies House", html)

    def test_the_meter_bars_carry_a_spoken_label(self):
        self.make_run()
        html = self.get_landing().content.decode()
        figure = html[html.index('<figure class="band-figure">') :]
        figure = figure[: figure.index("</figure>")]
        self.assertEqual(figure.count("<meter"), 3)
        for band in ("Clean", "Questionable", "Unmatched"):
            with self.subTest(band=band):
                self.assertIn(f'aria-label="{band}:', figure)

    def test_no_fact_section_appears_without_its_numbers(self):
        """A section that cannot be dated is left out, not padded out."""
        self.make_run()
        html = self.get_landing().content.decode()
        # Every proof cell carries a date.
        ledger = html[html.index("proof-ledger") :]
        for cell in re.findall(r'<li class="proof-cell".*?</li>', ledger, flags=re.S):
            with self.subTest(cell=cell[:60]):
                self.assertRegex(cell, r"\d{4}-\d{2}-\d{2}")
