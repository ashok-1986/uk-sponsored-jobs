"""Look up the salary minimum for an occupation code or official occupation name."""
from django.conf import settings
from django.db.models import Q
from django.http import Http404
from django.shortcuts import render
from django.views.decorators.http import require_GET

from reference.models import SalaryThreshold, SocOccupation
from reference.pay import minimums
from reference.role_status import public_status

SHOWN = 10


@require_GET
def pay_check(request):
    if not settings.PAY_CHECK_ENABLED:
        raise Http404
    query = request.GET.get("q", "").strip()[:100]
    found = []
    if query:
        found = list(SocOccupation.objects.filter(Q(code=query) | Q(title__icontains=query)).order_by("title")[:SHOWN])
    pay = minimums([role.code for role in found])
    for role in found:
        role.status = public_status(role.code)
        role.pay = pay.get(role.code)
    return render(request, "jobs/pay_check.html", {
        "query": query, "roles": found, "floors": SalaryThreshold.objects.order_by("key"),
    })
