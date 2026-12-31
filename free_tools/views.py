"""
Free tools for traffic and lead generation:
- Visa Runway Planner
- How the sponsor list works
"""
import calendar
import json
from datetime import date, timedelta
from django.contrib.auth.decorators import login_not_required, login_required
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST
from django.urls import reverse

from accounts.models import Profile
from sponsors.models import Sponsor
from sponsors.stats import index_facts, organisation_bands, proof_items

# https://www.gov.uk/graduate-visa, read 10 December 2026. The length depends on the application date.
# A doctorate gets 3 years, which this tool does not count.
GRADUATE_18_MONTHS_FROM = date(2027, 1, 1)
SOON_DAYS = 180  # under this, the visa counts as ending soon


def days_until(day):
    """Days from today to a visa date; negative once it has passed."""
    return (day - date.today()).days


def add_months(day, months):
    """The same day some months later, kept inside that month (31 August + 18 months is 28 February)."""
    years, month = divmod(day.month - 1 + months, 12)
    year, month = day.year + years, month + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


@login_not_required
@require_GET
def visa_runway_planner(request):
    """Visa Runway Planner: calculate how long a visa holder can stay/work."""
    # Get query params
    visa_type = request.GET.get("visa_type", "graduate")  # graduate, skilled_worker, student
    visa_expiry = request.GET.get("visa_expiry")  # YYYY-MM-DD
    application_date = request.GET.get("application_date")  # YYYY-MM-DD, Graduate visa only

    today = date.today()
    result = {"visa_type": visa_type, "today": today.isoformat()}

    # A signed-in student's saved date fills the form. Anything in the URL wins.
    if request.user.is_authenticated and "visa_expiry" not in request.GET and not application_date:
        saved = Profile.objects.filter(user=request.user).values_list("visa_end_date", flat=True).first()
        visa_expiry = saved.isoformat() if saved else None
    elif request.user.is_authenticated and visa_type == "graduate" and application_date and visa_expiry:
        # The form sends the prefilled date back beside an application date. It is the old visa's, so the
        # Graduate calculation must not count down to it. A different, typed date still wins.
        saved = Profile.objects.filter(user=request.user).values_list("visa_end_date", flat=True).first()
        try:
            # Compare dates, not text: 20310501 is the same day as 2031-05-01.
            if saved == date.fromisoformat(visa_expiry):
                visa_expiry = None
        except ValueError:
            pass  # reported below
    result["visa_expiry"] = visa_expiry

    if visa_expiry:
        try:
            expiry = date.fromisoformat(visa_expiry)
            days_left = days_until(expiry)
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

    if visa_type == "graduate" and application_date:
        try:
            applied = date.fromisoformat(application_date)
            new_rule = applied >= GRADUATE_18_MONTHS_FROM
            # The visa starts on approval, so counting from the application date errs on the early side.
            visa_end = add_months(applied, 18 if new_rule else 24)
            result["visa_end_date"] = visa_end.isoformat()
            result["visa_length"] = "18 months" if new_rule else "2 years"
            result["application_date"] = application_date

            if "days_left" not in result:
                days_left = (visa_end - date.today()).days
                result["days_left"] = max(0, days_left)
                result["months_left"] = round(max(0, days_left / 30.44), 1)

        except ValueError:
            result["error"] = "Invalid application_date format. Use YYYY-MM-DD."

    # Add contextual advice
    if result.get("days_left", 0) < SOON_DAYS and not result.get("expired", False):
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
def how_it_works(request):
    """One page on the register and our name matching. Every figure comes from a recorded run."""
    facts = index_facts()
    context = {"facts": facts, "bands": organisation_bands(facts), "proof_items": proof_items(facts)}
    return render(request, "free_tools/how_it_works.html", context)
