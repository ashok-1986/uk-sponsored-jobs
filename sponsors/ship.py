"""Run the Companies House match off Neon.

The snapshot is several GB and Neon's free tier holds 1 GB, so CI copies the active register version
to a scratch Postgres, matches there, and writes only the match rows back. Ids travel with the rows,
so each match still points at the right sponsor on the remote.
"""

import psycopg
from django.db import connection, transaction

from sponsors.companies_house import MatchError

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

# (table, columns, WHERE with {v} = register version id)
REGISTER = [
    ("sponsor_ingest", "id, source_url, sha256, published_on, ingested_at, row_count, status, error", "id = {v}"),
    (
        "sponsor_index",
        "id, ingest_id, organisation_name, normalised_name, town, county, type_rating, route",
        "ingest_id = {v}",
    ),
]
RESULTS = [
    (
        "companies_house_match",
        "sponsor_id, company_number, company_name, company_status, postcode, post_town, sic_codes, "
        "match_score, match_method, band, snapshot_date, matched_at",
        "sponsor_id IN (SELECT id FROM sponsor_index WHERE ingest_id = {v})",
    ),
    (
        "index_run",
        "ingest_id, snapshot_date, live_companies, register_rows, unique_entries, clean_rows, "
        "questionable_rows, unmatched_rows, clean_entries, questionable_entries, unmatched_entries, "
        "exact_rows, fuzzy_rows, ran_at",
        "ingest_id = {v}",
    ),
]


def _connect(remote):
    return psycopg.connect(remote, connect_timeout=60)  # a suspended Neon compute needs a few seconds to wake


def _copy(source, target, table, columns, where):
    with source.copy(f"COPY (SELECT {columns} FROM {table} WHERE {where}) TO STDOUT") as out:
        with target.copy(f"COPY {table} ({columns}) FROM STDIN") as into:
            for chunk in out:
                into.write(chunk)


def remote_state(remote):
    """(active version id, whether it already has a match run), or None when no version is active."""
    with _connect(remote) as conn:
        return conn.execute(
            "SELECT i.id, EXISTS (SELECT 1 FROM index_run r WHERE r.ingest_id = i.id) "
            "FROM sponsor_ingest i WHERE i.status = 'active'"
        ).fetchone()


def pull_register(remote, version_id):
    """Replace the local register tables with the remote's version `version_id`, ids intact."""
    with _connect(remote) as src, transaction.atomic(), connection.cursor() as local:
        local.execute("TRUNCATE sponsor_ingest CASCADE")
        for table, columns, where in REGISTER:
            _copy(src.cursor(), local.cursor, table, columns, where.format(v=int(version_id)))


def push_results(remote, version_id):
    """Replace the remote's match rows and index run for `version_id`, all or nothing. Returns the match count."""
    with _connect(remote) as dst, connection.cursor() as local:
        # FOR SHARE holds the version row, so a register refresh cannot supersede it before we commit.
        active = dst.execute("SELECT id FROM sponsor_ingest WHERE status = 'active' FOR SHARE").fetchone()
        if active is None or active[0] != version_id:
            raise MatchError(
                f"The remote's active register is now {active and active[0]}, not {version_id}. Run again."
            )
        cursor = dst.cursor()
        for table, columns, where in RESULTS:
            where = where.format(v=int(version_id))
            cursor.execute(f"DELETE FROM {table} WHERE {where}")
            _copy(local.cursor, cursor, table, columns, where)
        return dst.execute(
            "SELECT count(*) FROM companies_house_match "
            "WHERE sponsor_id IN (SELECT id FROM sponsor_index WHERE ingest_id = %s)",
            [version_id],
        ).fetchone()[0]
