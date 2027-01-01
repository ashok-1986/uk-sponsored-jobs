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
from sponsors.companies_house import CLEAN_MIN, QUESTIONABLE_MIN
from sponsors.models import IndexRun, SponsorIngest

import datetime
from config.member_client import MemberClient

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
    client_class = MemberClient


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

    def get_guide(self):
        return self.client.get(reverse("free_tools:how_it_works")).content.decode()

    def test_the_page_renders_without_a_recorded_run(self):
        """With nothing recorded, both pages still render and claim no figures or date."""
        response = self.get_landing()
        self.assertEqual(response.status_code, 200)
        for html in (response.content.decode(), self.get_guide()):
            for part in ("142,600", "126,959", "live companies on", "evidence-line", "Register published"):  # the counts table
                self.assertNotIn(part, html)
        self.assertIn("A licence is not a job offer", response.content.decode())

    def test_the_page_shows_the_recorded_figures(self):
        run = self.make_run()
        html = self.get_guide()
        # The headline numbers, read from the run.
        self.assertIn("126,959", html)
        self.assertIn("5,696,300", html)
        # The organisation bands, as shares.
        self.assertIn("85.3%", html)
        self.assertIn("5.0%", html)
        self.assertIn("9.7%", html)
        # The dates, so every figure is dated.
        self.assertIn("4 December 2026", html)
        self.assertNotIn(">2026-12-04<", html)
        self.assertEqual(run.ingest.published_on.isoformat(), "2026-12-04")

    def test_the_home_page_dates_the_register_and_the_guide_links_to_it(self):
        self.make_run()
        self.assertIn("Register published: 2026-12-04", self.get_landing().content.decode())
        self.assertIn("assets.publishing.service.gov.uk", self.get_guide())

    def test_every_legal_key_is_surfaced(self):
        """The disclaimer wording is shown, not just filed away in the footer."""
        self.make_run()
        copy = legal_copy()
        home, guide = self.get_landing().content.decode(), self.get_guide()
        for html, key in ((home, "licence_only"), (home, "not_advice"), (home, "independent"), (guide, "not_complete")):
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
        """The core promise of the site, in the reader's own words, said once."""
        self.make_run()
        self.assertEqual(self.get_landing().content.decode().count("A licence is not a job offer"), 1)

    def test_the_guide_holds_the_matching_method_and_the_ledger(self):
        self.make_run()
        html = self.get_guide()
        for part in ("How the names were matched", f"<td>{CLEAN_MIN} or more</td>", f"<td>{QUESTIONABLE_MIN} to {CLEAN_MIN - 1}</td>",
                     "Download the list", "dated-table", "evidence-line", "Find your roles", "Search sponsors"):
            self.assertIn(part, html)
        self.assertEqual(html.split("<main ")[1].count('data-cta="hero"'), 1)  # the one hero button
        for tag in ("p", "h2", "h3", "div", "li"):
            self.assertEqual(len(re.findall(rf"<{tag}[ >]", html)), html.count(f"</{tag}>"), tag)

    def test_the_approved_landing_copy_is_on_the_home_page_word_for_word(self):
        """Wording approved on 31 Dec 2026 in founder/landing-page-plan-masters-31dec.md."""
        html = " ".join(self.get_landing().content.decode().split())
        for line in (
            "For international master's students in the UK",
            "Not sure which UK job fits your master's? Start here.",
            "Tell us your degree and your city. We show 3 to 5 roles that fit, then the licensed employers near you. Free to start.",
            "Takes 2 minutes. No card. We never promise a job or a visa.",
            "Job hunting in a new country is mostly guessing.",
            "Three steps from degree to employers",
            "Example: an MSc in Business Management",
            "Does not lead to sponsorship. Good for part-time work while you study.",
            "Questions students ask",
            "Spend your time on roles that fit.",
        ):
            with self.subTest(line=line[:40]):
                self.assertIn(line, html)

    def test_the_page_asks_for_the_same_one_thing_every_time(self):
        """Attention ratio: every primary action goes to sign-up, and the buy step is not on this page."""
        self.client.logout()
        html = self.get_landing().content.decode()
        main = html.split("<main ")[1].split("</main>")[0]
        self.assertGreaterEqual(main.count("Create free account"), 4)
        for button in re.findall(r'<a class="pill pill--primary" href="([^"]+)">', main):
            self.assertEqual(button, reverse("register"))
        self.assertNotIn("Buy now", html)

    def test_the_price_and_the_faq_are_on_the_page(self):
        html = self.get_landing().content.decode()
        self.assertIn("£9.99", html)
        self.assertEqual(html.count("<details>"), html.count("</details>"))
        self.assertGreaterEqual(html.count("<details>"), 8)
        self.assertNotIn("solicitor", html.lower().split("<main ")[1])  # the draft refund wording stays off the landing page

    def test_old_urls_redirect_for_good(self):
        for url in ("/tools/register/", "/stories/", "/stories/how-the-names-were-matched/"):
            with self.subTest(url=url):
                self.assertRedirects(self.client.get(url), "/how-it-works/", status_code=301)

    def test_the_page_needs_nothing_the_csp_blocks(self):
        """The stylesheet has no unsafe-inline, so no inline style may survive."""
        self.make_run()
        html = self.get_landing().content.decode()
        self.assertNotRegex(html, r"\sstyle=")
        self.assertNotRegex(html, r"\son[a-z]+=")

    def test_the_pathway_hero_opens_the_page_before_its_actions(self):
        self.make_run()
        html = self.get_landing().content.decode()
        self.assertNotIn("tech-text-hero", html)
        self.assertLess(html.index("data-pathway-hero"), html.index("hero-actions"))

    def test_the_opening_keeps_the_pathway_scene_and_drops_the_rotating_words(self):
        html = self.get_landing().content.decode()
        self.assertEqual(html.count('class="pathway__layer"'), 4)  # far, mid, near and tag canvases, all decorative
        self.assertIn("js/pathway-hero.js", html)
        self.assertEqual(html.count('class="orbit-line'), 0)


    def test_every_spacing_token_in_use_is_defined(self):
        base = Path(settings.BASE_DIR) / "static/css"
        tokens = (base / "tokens.css").read_text(encoding="utf-8")
        used = re.findall(r"var\((--space-\d+)\)", (base / "components.css").read_text(encoding="utf-8"))
        self.assertEqual(sorted({name for name in used if f"{name}:" not in tokens}), [])





    def test_the_headline_names_the_students_problem(self):
        html = self.get_landing().content.decode()
        headline = re.search(r"<h1[^>]*>(.*?)</h1>", html, flags=re.S).group(1)
        self.assertEqual(re.sub(r"<[^>]+>", "", headline), "Not sure which UK job fits your master's? Start here.")

    def test_the_two_actions_are_an_ink_pill_and_a_pale_pill(self):
        self.make_run()
        html = self.get_landing().content.decode()
        actions = html[html.index("hero-actions") : html.index("hero-note")]
        self.assertIn("pill--primary", actions)
        self.assertIn('href="#how"', actions)
        self.assertIn("pill--secondary", actions)
        self.assertEqual(actions.count("<a "), 2)
        self.assertLess(actions.index("pill--primary"), actions.index("pill--secondary"))



    def test_no_fact_section_appears_without_its_numbers(self):
        """A section that cannot be dated is left out, not padded out."""
        self.make_run()
        html = self.get_guide()
        # Every piece of evidence carries a date.
        line = html.split('class="evidence-line', 1)[1].split("</ul>", 1)[0]
        dated = [item for item in re.findall(r"<li>.*?</li>", line, flags=re.S) if "href" not in item]
        self.assertEqual(len(dated), 3)
        for item in dated:
            with self.subTest(item=item[:60]):
                self.assertRegex(item, r'<time datetime="\d{4}-\d{2}-\d{2}">')
