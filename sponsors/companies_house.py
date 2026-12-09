"""Companies House enrichment: load the monthly snapshot, match it to the active register version."""

import csv
import io
import random
import re
import shutil
import urllib.request
import zipfile
from collections import Counter, defaultdict
from datetime import date

from django.conf import settings
from django.db import connection, transaction

from sponsors.ingest import fetch
from sponsors.models import CHCompany, CompaniesHouseMatch, IndexRun, Sponsor, SponsorIngest
from sponsors.normalise import normalise_name

DOWNLOAD_SITE = "https://download.companieshouse.gov.uk/"
SNAPSHOT_ZIP = re.compile(r"BasicCompanyDataAsOneFile-(\d{4}-\d{2}-\d{2})\.zip")
FIELDS = ["CompanyNumber", "CompanyName", "CompanyStatus", "RegAddress.PostCode", "RegAddress.PostTown"]
SIC_FIELDS = [f"SICCode.SicText_{i}" for i in range(1, 5)]
CLEAN_MIN, QUESTIONABLE_MIN = 90, 70  # PLAN.md A4
FUZZY_BATCH = 500
SAMPLE_SIZE = 50
Band, Method = CompaniesHouseMatch.Band, CompaniesHouseMatch.Method


class MatchError(Exception):
    pass


def latest_snapshot():
    """Path and date of the newest monthly snapshot, downloaded once into var/ch."""
    found = SNAPSHOT_ZIP.search(fetch(DOWNLOAD_SITE + "en_output.html").decode("utf-8", "replace"))
    if not found:
        raise MatchError("No snapshot link on the Companies House download page")
    path = settings.DATA_DIR / "ch" / found.group(0)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        with urllib.request.urlopen(DOWNLOAD_SITE + found.group(0), timeout=600) as response:
            with part.open("wb") as out:
                shutil.copyfileobj(response, out)
        part.rename(path)
    return path, date.fromisoformat(found.group(1))


def read_snapshot(path, snapshot_date):
    with zipfile.ZipFile(path) as archive, archive.open(archive.namelist()[0]) as raw:
        reader = csv.reader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline=""))
        header = [name.strip() for name in next(reader)]  # the real header has stray spaces
        missing = [field for field in FIELDS + SIC_FIELDS if field not in header]
        if missing:
            raise MatchError(f"Snapshot is missing columns: {missing}")
        number, name, status, postcode, town = (header.index(field) for field in FIELDS)
        sics = [header.index(field) for field in SIC_FIELDS]
        for row in reader:
            if len(row) != len(header) or not row[number].strip():
                continue  # malformed upstream row; one bad line must not block the monthly load
            yield (
                row[number].strip(),
                row[name].strip()[:300],
                normalise_name(row[name])[:300],
                row[status].strip()[:100],
                row[postcode].strip()[:20],
                row[town].strip().upper()[:100],
                [row[i].split(" - ")[0].strip() for i in sics if row[i][:1].isdigit()],
                snapshot_date,
            )


def load_snapshot(path, snapshot_date):
    """Replace ch_company with the snapshot in one transaction, so a failed load keeps the old copy."""
    columns = "company_number, name, normalised_name, status, postcode, post_town, sic_codes, snapshot_date"
    with transaction.atomic():
        with connection.schema_editor() as editor:  # rebuilding indexes after COPY is much faster
            for index in CHCompany._meta.indexes:
                editor.remove_index(CHCompany, index)
        with connection.cursor() as cursor:
            cursor.execute("TRUNCATE ch_company")
            with cursor.cursor.copy(f"COPY ch_company ({columns}) FROM STDIN") as copy:
                for record in read_snapshot(path, snapshot_date):
                    copy.write_row(record)
        with connection.schema_editor() as editor:
            for index in CHCompany._meta.indexes:
                editor.add_index(CHCompany, index)
    return CHCompany.objects.count()


EXACT_SQL = """
    SELECT s.id, c.company_number, c.name, c.status, c.postcode, c.post_town, c.sic_codes
    FROM sponsor_index s JOIN ch_company c ON c.normalised_name = s.normalised_name
    WHERE s.ingest_id = %s AND s.normalised_name <> ''
"""

FUZZY_SQL = """
    SELECT q.name, c.company_number, c.name, c.status, c.postcode, c.post_town, c.sic_codes,
           round(similarity(c.normalised_name, q.name) * 100)::int
    FROM unnest(%s::text[]) AS q(name)
    CROSS JOIN LATERAL (
        SELECT * FROM ch_company
        WHERE normalised_name %% q.name
        ORDER BY similarity(normalised_name, q.name) DESC, company_number
        LIMIT 5
    ) c
"""


def exact_candidates(version_id):
    found = defaultdict(list)
    with connection.cursor() as cursor:
        cursor.execute(EXACT_SQL, [version_id])
        for sponsor_id, *company in cursor.fetchall():
            found[sponsor_id].append((*company, 100))
    return found


def fuzzy_candidates(names, progress=None):
    """Trigram candidates scoring at least QUESTIONABLE_MIN, for names with no exact match."""
    found = defaultdict(list)
    with transaction.atomic(), connection.cursor() as cursor:
        threshold = str(QUESTIONABLE_MIN / 100)
        cursor.execute("SELECT set_config('pg_trgm.similarity_threshold', %s, true)", [threshold])
        for start in range(0, len(names), FUZZY_BATCH):
            cursor.execute(FUZZY_SQL, [names[start : start + FUZZY_BATCH]])
            for name, *company in cursor.fetchall():
                found[name].append(tuple(company))
            if progress:
                progress(min(start + FUZZY_BATCH, len(names)), len(names))
    return found


def decide(sponsor_id, town, candidates, method, snapshot_date):
    """Best candidate. A tie on score that the register town cannot break is questionable."""
    top = max(candidate[-1] for candidate in candidates)
    best = sorted(candidate for candidate in candidates if candidate[-1] == top)
    if len(best) > 1:
        same_town = [candidate for candidate in best if town and candidate[4] == town.upper()]
        if len(same_town) == 1:
            best = same_town
    number, name, status, postcode, post_town, sic_codes, score = best[0]
    if score >= CLEAN_MIN and len(best) == 1:
        band = Band.CLEAN
    elif score >= QUESTIONABLE_MIN:
        band = Band.QUESTIONABLE
    else:
        band = Band.UNMATCHED
    return CompaniesHouseMatch(
        sponsor_id=sponsor_id, company_number=number, company_name=name, company_status=status,
        postcode=postcode, post_town=post_town, sic_codes=sic_codes, match_score=score,
        match_method=method, band=band, snapshot_date=snapshot_date,
    )


def match_active_version(snapshot_date, progress=None):
    """Write one match row for every row of the active register version, matched or not."""
    version = SponsorIngest.objects.get(status=SponsorIngest.Status.ACTIVE)
    sponsors = list(Sponsor.objects.filter(ingest=version).values_list("id", "normalised_name", "town"))
    exact = exact_candidates(version.id)
    names = sorted({name for sponsor_id, name, _ in sponsors if sponsor_id not in exact and name})
    fuzzy = fuzzy_candidates(names, progress)

    matches = []
    for sponsor_id, name, town in sponsors:
        if sponsor_id in exact:
            matches.append(decide(sponsor_id, town, exact[sponsor_id], Method.EXACT, snapshot_date))
        elif fuzzy.get(name):
            matches.append(decide(sponsor_id, town, fuzzy[name], Method.FUZZY, snapshot_date))
        else:
            matches.append(CompaniesHouseMatch(
                sponsor_id=sponsor_id, match_score=0, match_method=Method.NONE, band=Band.UNMATCHED
            ))
    with transaction.atomic():
        CompaniesHouseMatch.objects.filter(sponsor__ingest=version).delete()
        CompaniesHouseMatch.objects.bulk_create(matches, batch_size=5000)
    return version, matches


def match_and_report(snapshot_date, progress=None):
    version, matches = match_active_version(snapshot_date, progress)
    sponsors = {
        s.id: s for s in Sponsor.objects.filter(ingest=version).only("organisation_name", "town", "normalised_name")
    }

    # The register repeats an organisation once per route, so also count unique name + town entries.
    unique = {}
    for match in matches:
        sponsor = sponsors[match.sponsor_id]
        unique.setdefault((sponsor.normalised_name, sponsor.town.upper()), match)
    row_bands = Counter(match.band for match in matches)
    unique_bands = Counter(match.band for match in unique.values())
    methods = Counter(match.match_method for match in matches)

    questionable = [match for match in unique.values() if match.band == Band.QUESTIONABLE]
    sample = random.Random(42).sample(questionable, min(SAMPLE_SIZE, len(questionable)))
    live_companies = CHCompany.objects.count()
    settings.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    sample_path = settings.REPORTS_DIR / f"ch_match_sample_{date.today():%Y-%m-%d}.csv"
    with sample_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "register_name", "register_town", "company_name", "company_number", "company_post_town",
            "company_postcode", "score", "method", "why_flagged", "correct_yes_no",
        ])
        for match in sample:
            sponsor = sponsors[match.sponsor_id]
            why = "tie between companies" if match.match_score >= CLEAN_MIN else "score below 90"
            writer.writerow([
                sponsor.organisation_name, sponsor.town, match.company_name, match.company_number,
                match.post_town, match.postcode, match.match_score, match.match_method, why, "",
            ])

    def line(band):
        return (
            f"{band:<13}{row_bands[band]:>9,}{row_bands[band] / len(matches):>8.1%}"
            f"{unique_bands[band]:>12,}{unique_bands[band] / len(unique):>8.1%}"
        )

    # Record the figures, so the site states them rather than recounting a
    # 5.7 million row table on every request.
    IndexRun.objects.update_or_create(
        ingest=version,
        defaults={
            "snapshot_date": snapshot_date,
            "live_companies": live_companies,
            "register_rows": len(matches),
            "unique_entries": len(unique),
            "clean_rows": row_bands[Band.CLEAN],
            "questionable_rows": row_bands[Band.QUESTIONABLE],
            "unmatched_rows": row_bands[Band.UNMATCHED],
            "clean_entries": unique_bands[Band.CLEAN],
            "questionable_entries": unique_bands[Band.QUESTIONABLE],
            "unmatched_entries": unique_bands[Band.UNMATCHED],
            "exact_rows": methods[Method.EXACT],
            "fuzzy_rows": methods[Method.FUZZY],
        },
    )

    return "\n".join([
        "Companies House match report",
        f"Register: version {version.id}, published {version.published_on}",
        f"Companies House snapshot: {snapshot_date}, {live_companies:,} live companies",
        f"Rows: {len(matches):,} | unique entries (name + town): {len(unique):,}",
        "",
        f"{'band':<13}{'rows':>9}{'%':>8}{'unique':>12}{'%':>8}",
        line(Band.CLEAN), line(Band.QUESTIONABLE), line(Band.UNMATCHED),
        "",
        f"Exact name matches: {methods[Method.EXACT]:,} rows. Fuzzy: {methods[Method.FUZZY]:,} rows.",
        f"Clean match rate: {row_bands[Band.CLEAN] / len(matches):.1%} of rows "
        f"(the 70-85% target is an assumption).",
        f"{len(sample)} questionable matches for hand checking: {sample_path}",
    ])
