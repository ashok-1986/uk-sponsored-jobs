from datetime import date

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.http import Http404
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from .calc import BLURBS, life_path


@sensitive_post_parameters("birth_date")  # keeps the date out of error reports
@login_not_required
@never_cache
@require_http_methods(["GET", "POST"])
def numerology(request):
    """The birth date is read, turned into a number and dropped: never stored, logged or sent anywhere."""
    if not settings.NUMEROLOGY_ENABLED:
        raise Http404
    context = {"today": date.today().isoformat()}
    if request.method == "POST":
        try:
            born = date.fromisoformat(request.POST.get("birth_date", ""))
        except ValueError:
            born = None
        if born and date(1900, 1, 1) <= born <= date.today():
            context["number"] = life_path(born)
            context["blurb"] = BLURBS[context["number"]]
        else:
            context["error"] = "Enter your date of birth, between 1900 and today."
    return render(request, "numerology/page.html", context)
