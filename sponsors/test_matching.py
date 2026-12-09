import csv
import io
import tempfile
import zipfile
from datetime import date
from pathlib import Path

from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings

from sponsors.companies_house import MatchError, load_snapshot, match_and_report
from sponsors.ingest import ingest
from sponsors.models import CHCompany, CompaniesHouseMatch
from sponsors.normalise import normalise_name

SNAPSHOT = date(2026, 1, 1)
REGISTER_HEADER = "Organisation Name,Town/City,County,Type & Rating,Route\n"


class NormaliseTests(SimpleTestCase):
    def test_register_and_companies_house_spellings_agree(self):
        cases = {
            "Example Widgets Ltd": "EXAMPLE WIDGETS",
            "EXAMPLE WIDGETS LIMITED": "EXAMPLE WIDGETS",
            "Example Widgets Ltd Ltd": "EXAMPLE WIDGETS",
            "Example Widgets Ltd.": "EXAMPLE WIDGETS",
            "Smith & Example Plc": "SMITH AND EXAMPLE",
            "Example Kitchen Ltd T/A Example Grill": "EXAMPLE KITCHEN",
            "Example Kitchen Ltd (trading as Example Grill)": "EXAMPLE KITCHEN",
            "Example-Tech (UK) Limited": "EXAMPLE TECH UK",
            "J.Example's Bakery Ltd": "JEXAMPLES BAKERY",
            "The Example Trust": "EXAMPLE TRUST",
            "  example   care  services  ": "EXAMPLE CARE SERVICES",
            "Example Cyfyngedig": "EXAMPLE",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(normalise_name(raw), expected)


def company(number, name, town="LONDON"):
    return CHCompany(
        company_number=number, name=name, normalised_name=normalise_name(name), status="Active",
        postcode="ZZ1 1ZZ", post_town=town, sic_codes=["62012"], snapshot_date=SNAPSHOT,
    )


class MatchTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        CHCompany.objects.bulk_create([
            company("00000001", "EXAMPLE WIDGETS LIMITED"),
            company("00000002", "EXAMPLE TWINS LTD", "LEEDS"),
            company("00000003", "EXAMPLE TWINS PLC", "YORK"),
            company("00000004", "EXAMPLE ENGINEERING SERVICES LIMITED"),
        ])
        rows = [
            ("Example Widgets Ltd", "London"),
            ("Example Twins Ltd", "Leeds"),
            ("Example Twins Ltd", "Bristol"),
            ("Example Engineering Service Ltd", "London"),
            ("Completely Unrelated Name Ltd", "London"),
        ]
        body = "".join(f"{name},{town},,Worker (A rating),Skilled Worker\n" for name, town in rows)
        ingest("https://x.test/r_-_2026-01-01.csv", (REGISTER_HEADER + body).encode())
        cls.reports = tempfile.TemporaryDirectory()
        with override_settings(REPORTS_DIR=Path(cls.reports.name)):
            cls.report = match_and_report(SNAPSHOT)

    @classmethod
    def tearDownClass(cls):
        cls.reports.cleanup()
        super().tearDownClass()

    def match(self, name, town):
        return CompaniesHouseMatch.objects.get(sponsor__organisation_name=name, sponsor__town=town)

    def test_exact_match_is_clean(self):
        m = self.match("Example Widgets Ltd", "London")
        self.assertEqual((m.band, m.match_method, m.match_score), ("clean", "exact", 100))
        self.assertEqual((m.company_number, m.sic_codes), ("00000001", ["62012"]))

    def test_register_town_breaks_a_tie(self):
        m = self.match("Example Twins Ltd", "Leeds")
        self.assertEqual((m.band, m.company_number), ("clean", "00000002"))

    def test_unbroken_tie_is_questionable(self):
        self.assertEqual(self.match("Example Twins Ltd", "Bristol").band, "questionable")

    def test_near_spelling_is_a_fuzzy_match(self):
        m = self.match("Example Engineering Service Ltd", "London")
        self.assertEqual((m.match_method, m.company_number), ("fuzzy", "00000004"))
        self.assertGreaterEqual(m.match_score, 70)

    def test_unmatched_rows_are_kept(self):
        m = self.match("Completely Unrelated Name Ltd", "London")
        self.assertEqual((m.band, m.match_method, m.company_number), ("unmatched", "none", ""))
        self.assertEqual(CompaniesHouseMatch.objects.count(), 5)

    def test_report_and_hand_check_sample(self):
        self.assertIn("Rows: 5 | unique entries (name + town): 5", self.report)
        [sample] = Path(self.reports.name).glob("ch_match_sample_*.csv")
        with sample.open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertIn("Bristol", [row["register_town"] for row in rows])
        self.assertEqual(rows[0]["correct_yes_no"], "")


class LoadSnapshotTests(TestCase):
    def write_zip(self, folder, header, rows):
        text = io.StringIO()
        csv.writer(text).writerows([header, *rows])
        path = Path(folder) / "snapshot.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("snapshot.csv", text.getvalue())
        return path

    def test_loads_fake_snapshot_and_rebuilds_indexes(self):
        header = ["CompanyName", " CompanyNumber", "CompanyStatus", "RegAddress.PostCode",
                  "RegAddress.PostTown", *[f"SICCode.SicText_{i}" for i in range(1, 5)]]
        rows = [
            ["EXAMPLE DATA LIMITED", "00000009", "Active", "ZZ1 1ZZ", "London",
             "62012 - Business and domestic software development", "", "", ""],
            ["EXAMPLE SHELL LTD", "00000010", "Active", "ZZ2 2ZZ", "LEEDS", "None Supplied", "", "", ""],
            ["SHORT ROW LTD", "00000011"],
        ]
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(load_snapshot(self.write_zip(folder, header, rows), SNAPSHOT), 2)
        loaded = CHCompany.objects.get(company_number="00000009")
        self.assertEqual((loaded.normalised_name, loaded.post_town, loaded.sic_codes),
                         ("EXAMPLE DATA", "LONDON", ["62012"]))
        self.assertEqual(CHCompany.objects.get(company_number="00000010").sic_codes, [])
        with connection.cursor() as cursor:
            cursor.execute("SELECT indexname FROM pg_indexes WHERE tablename = 'ch_company'")
            self.assertIn("ch_company_name_trgm", {row[0] for row in cursor.fetchall()})

    def test_missing_column_fails_and_keeps_old_copy(self):
        CHCompany.objects.create(**{f.name: getattr(company("00000001", "OLD LTD"), f.name)
                                    for f in CHCompany._meta.fields})
        with tempfile.TemporaryDirectory() as folder:
            path = self.write_zip(folder, ["CompanyName"], [["X LTD"]])
            with self.assertRaisesMessage(MatchError, "missing columns"):
                load_snapshot(path, SNAPSHOT)
        self.assertTrue(CHCompany.objects.filter(company_number="00000001").exists())
