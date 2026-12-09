"""
Free tools for traffic and lead generation:
- Visa Runway Planner
- Plain-word Register Pages (SEO)
"""
import json
from datetime import date, timedelta
from django.contrib.auth.decorators import login_not_required, login_required
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST
from django.urls import reverse

from sponsors.models import Sponsor
from sponsors.stats import index_facts


@login_not_required
@require_GET
def visa_runway_planner(request):
    """Visa Runway Planner: calculate how long a visa holder can stay/work."""
    # Get query params
    visa_type = request.GET.get("visa_type", "graduate")  # graduate, skilled_worker, student
    visa_expiry = request.GET.get("visa_expiry")  # YYYY-MM-DD
    graduation_date = request.GET.get("graduation_date")  # YYYY-MM-DD

    today = date.today()
    result = {"visa_type": visa_type, "today": today.isoformat()}

    if visa_expiry:
        try:
            expiry = date.fromisoformat(visa_expiry)
            days_left = (expiry - today).days
            months_left = days_left / 30.44
            result["days_left"] = max(0, days_left)
            result["months_left"] = round(max(0, months_left), 1)
            result["expired"] = days_left < 0
            result["expiry_date"] = visa_expiry

            # Calculate key milestones
            if not result["expired"]:
                # 3 months warning
                warning_date = expiry - timedelta(days=90)
                if warning_date > today:
                    result["warning_in_days"] = (warning_date - today).days
                else:
                    result["warning_passed"] = True

                # 1 month warning
                warning_date_30 = expiry - timedelta(days=30)
                if warning_date_30 > today:
                    result["warning_30_in_days"] = (warning_date_30 - today).days

        except ValueError:
            result["error"] = "Invalid visa_expiry format. Use YYYY-MM-DD."

    if visa_type == "graduate" and graduation_date:
        try:
            grad = date.fromisoformat(graduation_date)
            # Graduate visa: 2 years (3 years for PhD)
            # Assume 2 years unless PhD
            visa_end = grad + timedelta(days=730)  # 2 years
            result["visa_end_date"] = visa_end.isoformat()
            result["visa_duration_years"] = 2

            if "days_left" not in result:
                days_left = (visa_end - date.today()).days
                result["days_left"] = max(0, days_left)
                result["months_left"] = round(max(0, days_left / 30.44), 1)

        except ValueError:
            result["error"] = "Invalid graduation_date format. Use YYYY-MM-DD."

    # Add contextual advice
    if result.get("days_left", 0) < 180 and not result.get("expired", False):
        result["advice"] = "Your visa expires in less than 6 months. Start job hunting now or prepare visa extension."
    elif result.get("expired"):
        result["advice"] = "Your visa has expired. You must leave the UK or have a valid application pending."

    # Add sponsor search link
    result["sponsor_search_url"] = reverse("jobs:search")

    return render(request, "free_tools/visa_runway.html", {
        "result": result,
        "visa_types": ["graduate", "skilled_worker", "student"],
    })


@login_not_required
@require_GET
def occupation_redirect(request, soc_code=None):
    """These pages duplicated /disciplines/ and claimed sponsor counts nobody has; old links land on the same occupation."""
    if soc_code:
        return redirect("disciplines:occupation_detail", code=soc_code, permanent=True)
    return redirect("disciplines:index", permanent=True)


@login_not_required
@require_GET
def sponsor_register_plain(request):
    """Plain-word register page for SEO - explains the register in plain English."""
    facts = index_facts()

    context = {
        "facts": facts,
        "page_title": "UK Register of Licensed Sponsors - Plain English Guide",
        "meta_description": "Understand the UK Register of Licensed Sponsors in plain English. What it is, what it tells you, and how to use it for job hunting.",
    }
    return render(request, "free_tools/register_plain.html", context)