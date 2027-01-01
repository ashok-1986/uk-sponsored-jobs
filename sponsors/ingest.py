import csv
import hashlib
import io
import json
import re
import urllib.request
from datetime import date

from django.db import transaction

from sponsors.models import Sponsor, SponsorIngest
from sponsors.normalise import clean_city, normalise_name

CONTENT_API = (
    "https://www.gov.uk/api/content/government/publications/register-of-licensed-sponsors-workers"
)
EXPECTED_HEADER = ["Organisation Name", "Town/City", "County", "Type & Rating", "Route"]
KEEP_VERSIONS = 4
MIN_ROW_RATIO = 0.8  # PLAN.md A5: a much shorter file is more likely broken than real


class IngestError(Exception):
    pass


def fetch(url):
    with urllib.request.urlopen(url, timeout=120) as response:
        return response.read()


def find_csv_url():
    """The CSV URL changes with every update, so ask the gov.uk Content API for it."""
    attachments = json.loads(fetch(CONTENT_API))["details"].get("attachments", [])
    urls = [a["url"] for a in attachments if a.get("content_type") == "text/csv"]
    if len(urls) != 1:
        raise IngestError(f"Expected one CSV attachment on gov.uk, found {len(urls)}")
    return urls[0]


def parse(data):
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig")))
    header = [cell.strip() for cell in next(reader, [])]
    if header != EXPECTED_HEADER:
        raise IngestError(f"Unexpected header: {header}")
    rows = []
    for line, row in enumerate(reader, start=2):
        if not any(cell.strip() for cell in row):
            continue
        if len(row) != len(EXPECTED_HEADER):
            raise IngestError(f"Line {line} has {len(row)} columns")
        name, town, county, type_rating, route = (cell.strip() for cell in row)
        if not name:
            raise IngestError(f"Line {line} has no organisation name")
        rows.append(Sponsor(
            organisation_name=name, normalised_name=normalise_name(name),
            town=town, city=clean_city(town), county=county, type_rating=type_rating, route=route,
        ))
    return rows


def published_on(url):
    found = re.search(r"(\d{4}-\d{2}-\d{2})\.csv$", url)
    return date.fromisoformat(found.group(1)) if found else None


def ingest(source_url=None, data=None):
    """Load one register version and make it active. Returns None if the file is unchanged.

    The active version changes only after the whole file has loaded and passed its checks,
    so a failed run leaves the site serving the previous version.
    """
    url = source_url or find_csv_url()
    data = fetch(url) if data is None else data
    digest = hashlib.sha256(data).hexdigest()
    active = SponsorIngest.objects.filter(status=SponsorIngest.Status.ACTIVE).first()
    if active and active.sha256 == digest:
        return None

    version = SponsorIngest.objects.create(source_url=url, sha256=digest, published_on=published_on(url))
    try:
        rows = parse(data)
        if active and len(rows) < MIN_ROW_RATIO * active.row_count:
            raise IngestError(
                f"{len(rows)} rows is under {MIN_ROW_RATIO:.0%} of the active version's {active.row_count}"
            )
        with transaction.atomic():
            for row in rows:
                row.ingest = version
            Sponsor.objects.bulk_create(rows, batch_size=5000)
            SponsorIngest.objects.filter(status=SponsorIngest.Status.ACTIVE).update(
                status=SponsorIngest.Status.SUPERSEDED
            )
            version.row_count = len(rows)
            version.status = SponsorIngest.Status.ACTIVE
            version.save(update_fields=["row_count", "status"])
    except Exception as exc:
        version.status = SponsorIngest.Status.FAILED
        version.error = str(exc)[:2000]
        version.save(update_fields=["status", "error"])
        raise
    prune()
    return version


def prune():
    """Keep the newest good versions. Deleting a version cascades to its rows and matches."""
    keep = list(
        SponsorIngest.objects.filter(
            status__in=[SponsorIngest.Status.ACTIVE, SponsorIngest.Status.SUPERSEDED]
        ).order_by("-id").values_list("id", flat=True)[:KEEP_VERSIONS]
    )
    SponsorIngest.objects.filter(id__lt=min(keep)).delete()
