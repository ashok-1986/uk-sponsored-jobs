import io
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from sponsors.ingest import KEEP_VERSIONS, IngestError, find_csv_url, ingest
from sponsors.models import CompaniesHouseMatch, Sponsor, SponsorIngest

HEADER = "Organisation Name,Town/City,County,Type & Rating,Route\n"


def register_csv(rows, start=0):
    """A fake register. Every organisation name is invented."""
    body = "".join(
        f" Example Org {i} Ltd ,Testtown,,Worker (A rating),Skilled Worker\n"
        for i in range(start, start + rows)
    )
    return (HEADER + body).encode()


def url(day):
    return f"https://assets.example.test/SP_-_Register_-_2026-01-{day:02d}.csv"


class IngestTests(TestCase):
    def test_good_file_becomes_active(self):
        version = ingest(url(1), register_csv(10))
        self.assertEqual(version.status, "active")
        self.assertEqual(version.row_count, 10)
        self.assertEqual(str(version.published_on), "2026-01-01")
        sponsor = version.sponsors.get(organisation_name="Example Org 0 Ltd")  # trimmed
        self.assertEqual(sponsor.normalised_name, "EXAMPLE ORG 0")

    def test_bad_header_fails_and_previous_version_stays_active(self):
        first = ingest(url(1), register_csv(10))
        with self.assertRaisesMessage(IngestError, "Unexpected header"):
            ingest(url(2), b"Name,Town\nX,Y\n")
        self.assertEqual(SponsorIngest.objects.get(status="active"), first)
        failed = SponsorIngest.objects.get(status="failed")
        self.assertIn("Unexpected header", failed.error)
        self.assertEqual(failed.sponsors.count(), 0)

    def test_truncated_file_is_rejected(self):
        first = ingest(url(1), register_csv(100))
        with self.assertRaisesMessage(IngestError, "under 80%"):
            ingest(url(2), register_csv(50))
        self.assertEqual(SponsorIngest.objects.get(status="active"), first)

    def test_same_file_twice_creates_no_new_version(self):
        ingest(url(1), register_csv(10))
        self.assertIsNone(ingest(url(1), register_csv(10)))
        self.assertEqual(SponsorIngest.objects.count(), 1)

    def test_only_newest_versions_kept_and_pruning_cascades(self):
        for day in range(1, KEEP_VERSIONS + 2):
            version = ingest(url(day), register_csv(10, start=day))
            CompaniesHouseMatch.objects.create(
                sponsor=version.sponsors.first(), match_score=0, match_method="none", band="unmatched"
            )
        self.assertEqual(SponsorIngest.objects.count(), KEEP_VERSIONS)
        self.assertEqual(SponsorIngest.objects.order_by("id").first().published_on.day, 2)
        self.assertEqual(SponsorIngest.objects.filter(status="active").count(), 1)
        self.assertEqual(Sponsor.objects.count(), KEEP_VERSIONS * 10)
        self.assertEqual(CompaniesHouseMatch.objects.count(), KEEP_VERSIONS)

    def test_site_still_serves_after_failed_ingest(self):
        ingest(url(1), register_csv(10))
        with self.assertRaises(IngestError):
            ingest(url(2), b"broken")
        self.assertEqual(self.client.get("/api/health/").status_code, 200)
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_csv_url_comes_from_content_api(self):
        api = b'{"details": {"attachments": [{"content_type": "text/csv", "url": "https://x.test/r.csv"}]}}'
        with mock.patch("sponsors.ingest.fetch", return_value=api):
            self.assertEqual(find_csv_url(), "https://x.test/r.csv")

    def test_command_reports_failure_and_keeps_active(self):
        first = ingest(url(1), register_csv(10))
        with (
            mock.patch("sponsors.ingest.find_csv_url", return_value=url(2)),
            mock.patch("sponsors.ingest.fetch", return_value=b"broken"),
            self.assertRaisesMessage(CommandError, "active version unchanged"),
        ):
            call_command("ingest_register", stdout=io.StringIO())
        self.assertEqual(SponsorIngest.objects.get(status="active"), first)
