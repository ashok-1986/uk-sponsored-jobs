"""Part-time searches."""
from django.shortcuts import render
from django.views.decorators.http import require_GET
from jobs.part_time import ROLES, clean_town, searches
from reference.models import LaunchRole


@require_GET
def part_time(request):
    """Part-time roles while studying: one outbound search per role. No sponsor licence is involved."""
    town = clean_town(request.GET.get("town", ""))
    # ?role= narrows the list to that launch role's part-time titles, as the quiz result links do.
    role = LaunchRole.objects.filter(slug=request.GET.get("role", "")).first()
    roles = role.part_time_titles if role and role.part_time_titles else ROLES
    keyword = clean_town(request.GET.get("q", ""))  # same tidy-up as a town: short, single-spaced, searchable
    if keyword:
        roles = (keyword,)
    return render(request, "jobs/part_time.html",
                  {"town": town, "role": role, "keyword": keyword, "searches": searches(town, roles)})
