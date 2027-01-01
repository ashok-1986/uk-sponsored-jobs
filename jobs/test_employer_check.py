"""The employer check page: three verdicts, route and rating, a batch summary, and honest wording."""
import datetime
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from sponsors.models import Sponsor, SponsorIngest
from sponsors.normalise import normalise_name
from sponsors.verdict import candidate_rows, check_employer
from config.member_client import MemberClient

AS_OF = datetime.date(2026, 12, 4)
ROWS = [
    ("Siemens PLC", "London", "Worker (A rating)", "Skilled Worker"),
    ("Acme Ltd", "Leeds", "Temporary Worker (A rating)", "Temporary Worker"),
    ("Smith & Sons Ltd", "Leeds", "Worker (A rating)", "Skilled Worker"),
    ("Smith and Sons Limited", "Bristol", "Worker (B rating)", "Skilled Worker"),
    ("Epic Games UK Limited", "London", "Worker (A rating)", "Skilled Worker"),
]
FORBIDDEN = ("not a sponsor", "does not sponsor", "cannot sponsor", "not a licensed sponsor", "no sponsors match")


class EmployerCheckViewTests(TestCase):
    client_class = MemberClient

    def get(self, q):
        with mock.patch("sponsors.verdict.candidate_rows", return_value=ROWS), \
                mock.patch("jobs.views.sponsors.register_date", return_value=AS_OF), \
                mock.patch("jobs.views.sponsors.over_limit", return_value=False):
            return self.client.get(reverse("jobs:employer_check"), {"q": q})

    def test_licensed_on_skilled_worker(self):
        response = self.get("Siemens")
        self.assertContains(response, "holds a licence on the Skilled Worker route")
        self.assertContains(response, "Worker (A rating)")
        self.assertContains(response, "A licence is not a job offer. Employers choose whether to sponsor a role.")
        self.assertContains(response, "Register as of 4 Dec 2026")
        self.assertContains(response, "Not legal advice. No job or visa is guaranteed.")

    def test_licensed_on_another_route_says_not_skilled_worker(self):
        self.assertContains(self.get("Acme"), "NOT on the Skilled Worker route")

    def test_ambiguous_lists_the_candidates_and_does_not_guess(self):
        response = self.get("Smith and Sons")
        self.assertContains(response, "2 organisations on the register could be this employer")
        self.assertContains(response, "Smith &amp; Sons Ltd")
        self.assertContains(response, "Smith and Sons Limited")

    def test_unconfirmed_message_is_exact(self):
        response = self.get("Zenith")
        self.assertContains(
            response,
            "Not found in the register as of 4 Dec 2026. This is unconfirmed, not a no. "
            "Check the employer's legal company name, then search again.",
        )

    def test_similar_names_are_shown_as_possibly_different_companies(self):
        response = self.get("Epic")
        self.assertContains(response, "Epic Games UK Limited")
        self.assertContains(response, "may be different companies")
        self.assertNotContains(response, "holds a licence")

    def test_batch_shows_a_summary(self):
        response = self.get("Siemens\nAcme\nSmith and Sons\nZenith")
        self.assertContains(response, "Checked 4 employers: 2 licensed (1 on the Skilled Worker route), 1 ambiguous, 1 unconfirmed.")

    def test_a_batch_is_capped_at_twenty(self):
        response = self.get("\n".join(f"Name {n}" for n in range(25)))
        self.assertContains(response, "Checked 20 employers")

    def test_empty_page_has_no_verdict(self):
        with mock.patch("jobs.views.sponsors.register_date", return_value=AS_OF):
            response = self.client.get(reverse("jobs:employer_check"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "unconfirmed")


    def test_a_one_letter_name_is_not_searched_or_counted(self):
        response = self.get("a\nSiemens")
        self.assertContains(response, "Too short to search: a. Type the full legal name of the employer.")
        self.assertNotContains(response, "Not found in the register")
        self.assertNotContains(response, "Checked 2 employers")


class CheckRateLimitTests(TestCase):
    client_class = MemberClient

    def check(self, q="Siemens"):
        return self.client.get(reverse("jobs:employer_check"), {"q": q})

    def test_the_61st_check_in_ten_minutes_is_refused(self):
        with mock.patch("accounts.security.time.time", return_value=1_800_000_000):
            for _ in range(60):
                self.assertEqual(self.check().status_code, 200)
            self.assertEqual(self.check().status_code, 429)
            self.assertEqual(self.client.get(reverse("jobs:employer_check")).status_code, 200)


    def test_every_name_in_a_batch_counts(self):
        batch = "\n".join(f"Name {n}" for n in range(20))
        with mock.patch("accounts.security.time.time", return_value=1_800_000_000):
            for _ in range(3):
                self.assertEqual(self.check(batch).status_code, 200)
            self.assertEqual(self.check().status_code, 429)


class ShortNameTests(TestCase):
    """A short name must not pull every register row that merely contains those letters."""

    def setUp(self):
        active = SponsorIngest.objects.create(source_url="https://example.test/a.csv", sha256="a" * 64, status="active")
        for name in ["BT PLC", "BT Group PLC", "BT (UK) Holdings Ltd", "IBM United Kingdom Limited",
                     "J S Ltd", "J S (2019) Ltd", "BTGroup Ltd", "Obtain Ltd", "Sibmar Ltd"]:
            Sponsor.objects.create(ingest=active, organisation_name=name, normalised_name=normalise_name(name),
                                   town="London", type_rating="Worker (A rating)", route="Skilled Worker")

    def fetched(self, query):
        return sorted(r[0] for r in candidate_rows(query))

    def test_letters_inside_another_word_are_not_fetched(self):
        self.assertEqual(self.fetched("BT"), ["BT (UK) Holdings Ltd", "BT Group PLC", "BT PLC"])
        self.assertEqual(self.fetched("IBM"), ["IBM United Kingdom Limited"])

    def test_filler_and_spacing_still_match(self):
        self.assertIn("BT Group PLC", self.fetched("BT Group"))
        self.assertIn("BTGroup Ltd", self.fetched("BT Group"))  # the full name joined up, not just the short key
        self.assertEqual(self.fetched("JS"), ["J S (2019) Ltd", "J S Ltd"])


class WordingTests(SimpleTestCase):
    def test_no_old_wording_that_says_an_employer_cannot_sponsor(self):
        base = Path(settings.BASE_DIR)
        files = [p for p in (*base.joinpath("templates").rglob("*.html"), *base.joinpath("sponsors").glob("*.py"),
                             *base.joinpath("jobs").glob("*.py")) if not p.name.startswith("test")]
        for path in files:
            text = path.read_text(encoding="utf-8").lower()
            for phrase in FORBIDDEN:
                with self.subTest(file=path.name, phrase=phrase):
                    self.assertNotIn(phrase, text)

    def test_the_verdict_screen_makes_no_promise(self):
        text = Path(settings.BASE_DIR, "templates", "jobs", "employer_check.html").read_text(encoding="utf-8").lower()
        self.assertNotIn("will sponsor", text)
        self.assertNotIn("guaranteed to", text)


class CandidateRowsTests(TestCase):
    """Typed name to verdict through the real filter. Needs the database."""

    def setUp(self):
        active = SponsorIngest.objects.create(source_url="https://example.test/a.csv", sha256="a" * 64, status="active")
        self.old = SponsorIngest.objects.create(source_url="https://example.test/b.csv", sha256="b" * 64, status="superseded")
        for name in ["B&Q Limited", "Go Daddy Ltd", "O'Brien Care Limited", "P&O Ferries Ltd", "Acme Ltd"]:
            Sponsor.objects.create(ingest=active, organisation_name=name, normalised_name=normalise_name(name),
                                   town="London", type_rating="Worker (A rating)", route="Skilled Worker")
        Sponsor.objects.create(ingest=self.old, organisation_name="Old Co Ltd", normalised_name="OLD CO",
                               town="Leeds", type_rating="Worker (A rating)", route="Skilled Worker")

    def test_punctuation_variants_are_fetched(self):
        for query, found in [("B&Q", "B&Q Limited"), ("B and Q", "B&Q Limited"), ("P&O Ferries", "P&O Ferries Ltd"),
                             ("OBrien Care", "O'Brien Care Limited"), ("Acme Group", "Acme Ltd"), ("GoDaddy", "Go Daddy Ltd"), ("Go  Daddy", "Go Daddy Ltd")]:
            with self.subTest(query=query):
                self.assertIn(found, [r[0] for r in candidate_rows(query)])

    def test_no_candidate_is_dropped_when_a_key_is_common(self):
        active = SponsorIngest.objects.get(sha256="a" * 64)
        Sponsor.objects.bulk_create(
            Sponsor(ingest=active, organisation_name=f"Zed {n} Ltd", normalised_name=f"ZED {n}", route="Skilled Worker")
            for n in range(5200)
        )
        self.assertEqual(len(candidate_rows("Zed")), 5200)

    def test_only_the_active_register_is_read(self):
        self.assertEqual(candidate_rows("Old Co"), [])

    def test_blank_query_reads_nothing(self):
        self.assertEqual(candidate_rows(""), [])

    def test_typed_name_to_verdict(self):
        for query in ["B&Q", "B and Q Ltd", "P&O Ferries"]:
            with self.subTest(query=query):
                v = check_employer(query)
                self.assertEqual((v.kind, v.skilled_worker), ("licensed", True))
        self.assertEqual(check_employer("Zenith").kind, "unconfirmed")
