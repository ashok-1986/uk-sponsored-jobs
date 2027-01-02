"""Saved-employer actions. Every query is limited to the signed-in student."""
from django.conf import settings
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from jobs import saved
from jobs.models import SavedEmployer
from sponsors.models import Sponsor


def _back(request):
    back = request.POST.get("back", "")
    if url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(back)
    return redirect("jobs:shortlist")


@require_POST
def save_employer(request):
    """From a register row (sponsor=id), or typed by hand (name, town)."""
    if not settings.SAVED_EMPLOYERS_ENABLED:
        raise Http404
    if pk := request.POST.get("sponsor", ""):
        row = get_object_or_404(Sponsor, pk=pk if pk.isdigit() else 0, ingest__status="active")
        name, town = row.organisation_name, row.town
    else:
        name, town = request.POST.get("name", ""), request.POST.get("town", "")
    if not saved.save(request.user, name, town):
        return HttpResponseBadRequest("Nothing saved. The name is empty or your list is full.")
    return _back(request)


@require_POST
def save_prep(request, pk):
    """Ticks for one register employer. Ticking also keeps the employer on the saved list."""
    if not (settings.SAVED_EMPLOYERS_ENABLED and settings.NEXT_ACTIONS_ENABLED):
        raise Http404
    row = get_object_or_404(Sponsor, pk=pk, ingest__status="active")
    if not saved.save(request.user, row.organisation_name, row.town):
        return HttpResponseBadRequest("Nothing saved. Your list is full.")
    employer = saved.find(request.user, row.organisation_name, row.town)
    ticked = request.POST.getlist("step")
    employer.prep_done = [key for key, _ in saved.PREP_STEPS if key in ticked]
    employer.save(update_fields=["prep_done"])
    return redirect("jobs:sponsor_detail", pk=row.pk)


@require_POST
def update_saved(request, pk):
    if not settings.SAVED_EMPLOYERS_ENABLED:
        raise Http404
    employer = get_object_or_404(SavedEmployer, pk=pk, user=request.user)
    if "remove" in request.POST:
        employer.delete()
        return _back(request)
    status = request.POST.get("status", "")
    if status not in SavedEmployer.Status.values:
        return HttpResponseBadRequest()
    employer.status = status
    employer.next_step = request.POST.get("next_step", "").strip()[:200]
    employer.save(update_fields=["status", "next_step"])
    return _back(request)
