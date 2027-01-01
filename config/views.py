from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from billing.tiers import Tier, display_price
from jobs.views.roles import FREE_EMPLOYERS, PAID_EMPLOYERS
from sponsors.stats import index_facts


@login_not_required
@require_GET
def home(request):
    """The landing page. Its one figure, the register date, is read from a recorded match run."""
    return render(request, "home.html", {
        "facts": index_facts(),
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
