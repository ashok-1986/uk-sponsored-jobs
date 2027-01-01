"""The dated facts the site is allowed to state.

Every figure comes from a recorded match run. When no run has been recorded
there is nothing to say, so the caller gets None and omits the section rather
than filling it with a guess.
"""

from sponsors.models import IndexRun

BANDS = (
    ("clean", "Clean"),
    ("questionable", "Questionable"),
    ("unmatched", "Unmatched"),
)


def _percent(part, whole):
    """One decimal place, the way the monthly report states it."""
    return round(part / whole * 100, 1) if whole else 0.0


def _count(value):
    """A count as the report writes it: 142,600."""
    return f"{value:,}"


def _date(value):
    """A date as the ledger writes it: 2026-12-04."""
    return value.strftime("%Y-%m-%d")


def _long_date(value):
    """A date as a reader writes it: 4 December 2026."""
    return f"{value.day} {value:%B %Y}"


def index_facts():
    """The facts of the most recent match run, or None if there has not been one."""
    run = IndexRun.objects.select_related("ingest").first()
    if run is None:
        return None

    rows = run.register_rows
    entries = run.unique_entries
    return {
        "run_id": run.pk,
        "register_published_on": run.ingest.published_on,
        "register_published_on_label": _date(run.ingest.published_on),
        "register_published_on_long": _long_date(run.ingest.published_on),
        "register_source_url": run.ingest.source_url,
        "register_rows": rows,
        "register_rows_label": _count(rows),
        "unique_entries": entries,
        "unique_entries_label": _count(entries),
        "snapshot_date": run.snapshot_date,
        "snapshot_date_label": _date(run.snapshot_date),
        "snapshot_date_long": _long_date(run.snapshot_date),
        "live_companies": run.live_companies,
        "live_companies_label": _count(run.live_companies),
        "clean_rows": run.clean_rows,
        "questionable_rows": run.questionable_rows,
        "unmatched_rows": run.unmatched_rows,
        "clean_entries": run.clean_entries,
        "questionable_entries": run.questionable_entries,
        "unmatched_entries": run.unmatched_entries,
        "exact_rows": run.exact_rows,
        "exact_rows_label": _count(run.exact_rows),
        "fuzzy_rows": run.fuzzy_rows,
        "fuzzy_rows_label": _count(run.fuzzy_rows),
        "clean_percent": _percent(run.clean_entries, entries),
        "questionable_percent": _percent(run.questionable_entries, entries),
        "unmatched_percent": _percent(run.unmatched_entries, entries),
        "ran_at": run.ran_at,
        "ran_on_label": _date(run.ran_at),
        "ran_on_long": _long_date(run.ran_at),
    }


def organisation_bands(facts):
    """The distinct organisations we found, split by how well each name matched.

    The register lists an organisation once per route. A reader asking "is this
    employer real" is asking about the organisation, not about the route, so
    the figure is drawn from the organisation counts rather than the row counts.
    """
    if not facts:
        return []
    bands = []
    for key, label in BANDS:
        count = facts[f"{key}_entries"]
        share = facts[f"{key}_percent"]
        bands.append(
            {
                "key": key,
                "label": label,
                "count": count,
                "count_label": _count(count),
                "share": share,
                "share_label": f"{share}%",
            }
        )
    return bands


def proof_items(facts, dates="label"):
    """The dated evidence ledger for one recorded run; empty when there is none."""
    if not facts:
        return []
    return [
        {
            "date": facts[f"register_published_on_{dates}"],
            "iso": facts["register_published_on_label"],
            "title": "Register published",
            "copy": (
                f"{facts['register_rows_label']} rows loaded from the gov.uk "
                "Register of Licensed Sponsors."
            ),
            "url": facts["register_source_url"],
            "link_label": "gov.uk",
        },
        {
            "date": facts[f"snapshot_date_{dates}"],
            "iso": facts["snapshot_date_label"],
            "title": "Companies House snapshot",
            "copy": f"{facts['live_companies_label']} live companies staged for the name match.",
        },
        {
            "date": facts[f"ran_on_{dates}"],
            "iso": facts["ran_on_label"],
            "title": "Names matched",
            "copy": (
                f"{facts['exact_rows_label']} rows matched exactly, "
                f"{facts['fuzzy_rows_label']} by fuzzy match, "
                f"{facts['unmatched_rows']:,} left unmatched."
            ),
        },
        {
            "date": facts[f"ran_on_{dates}"],
            "iso": facts["ran_on_label"],
            "title": "Index published",
            "copy": (
                "The figures on this page are read from this run, not recounted "
                "on each request."
            ),
        },
    ]
