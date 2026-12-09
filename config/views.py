from django.contrib.auth.decorators import login_not_required
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from sponsors.stats import index_facts, organisation_bands


@login_not_required
@require_GET
def home(request):
    """The landing page.

    Every number on it is read from a recorded match run. When no run has been
    recorded the fact sections are omitted rather than filled with a guess.
    """
    facts = index_facts()
    context = {
        "facts": facts,
        "bands": organisation_bands(facts),
        "capability_items": [
            {
                "title": "Check the route",
                "copy": "The register says which immigration routes an organisation is licensed for.",
            },
            {
                "title": "Check the rating",
                "copy": "Worker, Temporary Worker or Creative Worker: the rating is on the row.",
            },
            {
                "title": "Check the match",
                "copy": "We mark every entry clean, questionable or unmatched, so a weak match reads as weak.",
            },
        ],
    }

    if facts:
        context["band_total_label"] = facts["unique_entries_label"]
        context["band_total_copy"] = (
            f"organisations in the register, each checked against "
            f"{facts['live_companies_label']} live companies"
        )
        context["stakes_cards"] = [
            {
                "title": "Every licensed sponsor",
                "copy": (
                    f"{facts['register_rows_label']} rows from the gov.uk publication, "
                    f"published {facts['register_published_on_long']}."
                ),
            },
            {
                "title": f"{facts['unique_entries_label']} organisations",
                "copy": (
                    "The register lists an organisation once for each route it is "
                    "licensed for, so the same employer repeats."
                ),
            },
            {
                "title": f"Checked against {facts['live_companies_label']} companies",
                "copy": (
                    "We match every row to a live Companies House record and keep "
                    "the score, so a weak match reads as weak."
                ),
            },
        ]
        context["proof_items"] = [
            {
                "date": facts["register_published_on_label"],
                "title": "Register published",
                "copy": (
                    f"{facts['register_rows_label']} rows loaded from the gov.uk "
                    "Register of Licensed Sponsors."
                ),
                "url": facts["register_source_url"],
                "link_label": "gov.uk",
            },
            {
                "date": facts["snapshot_date_label"],
                "title": "Companies House snapshot",
                "copy": f"{facts['live_companies_label']} live companies staged for the name match.",
            },
            {
                "date": facts["ran_on_label"],
                "title": "Names matched",
                "copy": (
                    f"{facts['exact_rows_label']} rows matched exactly, "
                    f"{facts['fuzzy_rows_label']} by fuzzy match, "
                    f"{facts['unmatched_rows']:,} left unmatched."
                ),
            },
            {
                "date": facts["ran_on_label"],
                "title": "Index published",
                "copy": (
                    "The figures on this page are read from this run, not recounted "
                    "on each request."
                ),
            },
        ]
    return render(request, "home.html", context)


@login_not_required
@require_GET
def health(request):
    """Web liveness. It reads no sponsor data, so a failed ingest cannot affect it."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return JsonResponse({"status": "ok"})
