"""Part-time searches."""
from django.contrib.auth.decorators import login_not_required
from django.shortcuts import render
from django.views.decorators.http import require_GET
from jobs.part_time import clean_town, searches


@login_not_required
@require_GET
def part_time(request):
    """Part-time roles while studying: one outbound search per role. No sponsor licence is involved."""
    town = clean_town(request.GET.get("town", ""))
    return render(request, "jobs/part_time.html", {"town": town, "searches": searches(town)})
