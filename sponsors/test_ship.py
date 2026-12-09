"""The Companies House match runs off Neon: pull the register, match, push only the results back.

The "remote" here is a second schema of the test database, so the real table definitions are used.
"""

import io
import os
from contextlib import contextmanager
from datetime import date
from unittest import mock

import psycopg
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import SimpleTestCase, TestCase

from sponsors import ship
from sponsors.companies_house import MatchError
from sponsors.management.commands import ship_ch_match
from sponsors.models import CompaniesHouseMatch, IndexRun, Sponsor, SponsorIngest

TABLES = ("sponsor_ingest", "sponsor_index", "companies_house_match", "index_run")
SNAPSHOT = date(2026, 1, 1)


def connect():
    db = connection.settings_dict
    return psycopg.connect(
        host=db["HOST"], port=db["PORT"], dbname=db["NAME"], user=db["USER"], password=db["PASSWORD"],
        **db.get("OPTIONS", {}),
    )


def open_remote(*_):
    """A connection to the stand-in remote: the same database, looking at its own schema."""
    conn = connect()
    conn.execute("SET search_path TO remote_copy")
    conn.commit()
    return conn


@contextmanager
def remote_schema():
    with connect() as admin:
        admin.execute("DROP SCHEMA IF EXISTS remote_copy CASCADE")
        admin.execute("CREATE SCHEMA remote_copy")
        for table in TABLES:
            admin.execute(f"CREATE TABLE remote_copy.{table} (LIKE public.{table} INCLUDING ALL)")
    try:
        yield
    finally:
        with connect() as admin:
            admin.execute("DROP SCHEMA remote_copy CASCADE")


class ShipTests(TestCase):
    def setUp(self):
        self.enterContext(remote_schema())
        self.remote = self.enterContext(open_remote())
        self.remote.autocommit = True
        self.enterContext(mock.patch.object(ship, "_connect", open_remote))

    def seed(self):
        """Remote: a superseded version 6, the active version 7, and a stale match for a version 7 sponsor."""
        self.remote.execute(
            "INSERT INTO sponsor_ingest (id, source_url, sha256, published_on, ingested_at, row_count, status, error) "
            "VALUES (6, 'https://example.test/6.csv', 'a', NULL, now(), 1, 'superseded', ''), "
            "(7, 'https://example.test/7.csv', 'b', '2026-01-01', now(), 2, 'active', '')"
        )
        self.remote.execute(
            "INSERT INTO sponsor_index (id, ingest_id, organisation_name, normalised_name, town, county, "
            "type_rating, route) VALUES "
            "(1, 6, 'Old Ltd', 'OLD', 'Leeds', '', 'A rating', 'Skilled Worker'), "
            "(2, 7, 'Example Widgets Ltd', 'EXAMPLE WIDGETS', 'London', '', 'A rating', 'Skilled Worker'), "
            "(3, 7, 'Other Ltd', 'OTHER', 'York', '', 'A rating', 'Skilled Worker')"
        )
        self.remote.execute(
            "INSERT INTO companies_house_match (sponsor_id, company_number, company_name, company_status, "
            "postcode, post_town, sic_codes, match_score, match_method, band, matched_at) "
            "VALUES (2, '99999999', 'STALE', 'Active', '', '', '{}', 50, 'fuzzy', 'unmatched', now())"
        )

    def test_remote_state_reports_whether_the_active_version_is_matched(self):
        self.assertIsNone(ship.remote_state("remote"))
        self.seed()
        self.assertEqual(ship.remote_state("remote"), (7, False))
        self.remote.execute(
            "INSERT INTO index_run (ingest_id, snapshot_date, live_companies, register_rows, unique_entries, "
            "clean_rows, questionable_rows, unmatched_rows, clean_entries, questionable_entries, "
            "unmatched_entries, exact_rows, fuzzy_rows, ran_at) VALUES (7, '2026-01-01', 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, now())"
        )
        self.assertEqual(ship.remote_state("remote"), (7, True))

    def test_pull_copies_only_the_chosen_version_with_ids_intact(self):
        self.seed()
        ship.pull_register("remote", 7)
        self.assertEqual(list(SponsorIngest.objects.values_list("id", "status")), [(7, "active")])
        self.assertEqual(
            sorted(Sponsor.objects.values_list("id", "organisation_name", "ingest_id")),
            [(2, "Example Widgets Ltd", 7), (3, "Other Ltd", 7)],
        )

    def test_push_replaces_the_remote_matches_and_index_run(self):
        self.seed()
        ship.pull_register("remote", 7)
        CompaniesHouseMatch.objects.bulk_create([
            CompaniesHouseMatch(
                sponsor_id=2, company_number="00000001", company_name="EXAMPLE WIDGETS LIMITED",
                company_status="Active", postcode="ZZ1 1ZZ", post_town="LONDON", sic_codes=["62012", "62020"],
                match_score=100, match_method="exact", band="clean", snapshot_date=SNAPSHOT,
            ),
            CompaniesHouseMatch(sponsor_id=3, match_score=0, match_method="none", band="unmatched"),
        ])
        IndexRun.objects.create(
            ingest_id=7, snapshot_date=SNAPSHOT, live_companies=5_700_000, register_rows=2, unique_entries=2
        )

        self.assertEqual(ship.push_results("remote", 7), 2)

        rows = self.remote.execute(
            "SELECT sponsor_id, company_number, band, sic_codes FROM companies_house_match ORDER BY sponsor_id"
        ).fetchall()
        self.assertEqual(rows, [(2, "00000001", "clean", ["62012", "62020"]), (3, "", "unmatched", [])])
        self.assertEqual(
            self.remote.execute("SELECT live_companies FROM index_run WHERE ingest_id = 7").fetchone(),
            (5_700_000,),
        )
        self.assertEqual(self.remote.execute("SELECT count(*) FROM sponsor_index").fetchone(), (3,))  # untouched

    def test_push_refuses_when_the_remote_register_has_moved_on(self):
        self.seed()
        with self.assertRaisesMessage(MatchError, "now 7, not 6"):
            ship.push_results("remote", 6)
        self.assertEqual(self.remote.execute("SELECT company_name FROM companies_house_match").fetchall(), [("STALE",)])


@mock.patch.dict(os.environ, {"REMOTE_DATABASE_URL": "postgresql://remote.test/db"})
class ShipCommandTests(SimpleTestCase):
    def setUp(self):
        self.calls = []

    def run_command(self, *args, host="localhost", state=(7, False)):
        def record(name, result=None):
            return lambda *a, **k: self.calls.append(name) or result

        with (
            mock.patch.dict(connection.settings_dict, {"HOST": host}),
            mock.patch.object(ship_ch_match, "remote_state", return_value=state),
            mock.patch.object(ship_ch_match, "pull_register", side_effect=record("pull")),
            mock.patch.object(ship_ch_match, "call_command", side_effect=record("match")),
            mock.patch.object(ship_ch_match, "push_results", side_effect=record("push", 2)),
        ):
            call_command("ship_ch_match", *args, stdout=io.StringIO())

    def test_pulls_then_matches_then_pushes(self):
        self.run_command()
        self.assertEqual(self.calls, ["pull", "match", "push"])

    def test_the_weekly_flag_skips_a_version_that_is_already_matched(self):
        self.run_command("--only-if-unmatched", state=(7, True))
        self.assertEqual(self.calls, [])

    def test_the_weekly_flag_still_matches_a_new_version(self):
        self.run_command("--only-if-unmatched", state=(8, False))
        self.assertEqual(self.calls, ["pull", "match", "push"])

    def test_the_monthly_run_rematches_even_a_matched_version(self):
        self.run_command(state=(7, True))
        self.assertEqual(self.calls, ["pull", "match", "push"])

    def test_refuses_a_database_that_is_not_on_localhost(self):
        with self.assertRaisesMessage(CommandError, "not on localhost"):
            self.run_command(host="ep-example.neon.tech")
        self.assertEqual(self.calls, [])

    def test_needs_the_remote_url(self):
        with mock.patch.dict(os.environ, {"REMOTE_DATABASE_URL": ""}):
            with self.assertRaisesMessage(CommandError, "REMOTE_DATABASE_URL"):
                self.run_command()
        self.assertEqual(self.calls, [])

    def test_needs_an_active_register_version(self):
        with self.assertRaisesMessage(CommandError, "No active register version"):
            self.run_command(state=None)
        self.assertEqual(self.calls, [])
