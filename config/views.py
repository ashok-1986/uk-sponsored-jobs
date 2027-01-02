from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from billing.tiers import Tier, display_price
from jobs.views.roles import FREE_EMPLOYERS, PAID_EMPLOYERS
from reference.models import SocOccupation
from sponsors.cities import city_options
from sponsors.stats import index_facts


@login_not_required
@require_GET
def home(request):
    """The landing page. Its one figure, the register date, is read from a recorded match run."""
    facts = index_facts()
    stats = [
        ("Organisations on the register", facts["unique_entries_label"], "gov.uk Register of Licensed Sponsors"),
        ("Register published", facts["register_published_on_long"], "Latest gov.uk file we matched"),
        ("Occupation codes", SocOccupation.objects.count() or None, "SOC 2020 codes in our role data"),
    ] if facts else []
    return render(request, "home.html", {
        "facts": facts,
        "stats": stats,
        "cities": city_options(),
        "quiz_enabled": settings.QUIZ_ENABLED,
        "invite_gate": bool(settings.INVITE_CODE),
        "entry_price": display_price(Tier.ENTRY),
        "free_employers": FREE_EMPLOYERS,
        "paid_employers": PAID_EMPLOYERS,
    })


@login_not_required
@require_GET
def health(request):
    """Web liveness. It reads no sponsor data, so a failed ingest cannot affect it."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return JsonResponse({"status": "ok"})
