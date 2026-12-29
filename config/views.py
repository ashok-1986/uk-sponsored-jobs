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
    }

    if facts:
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
