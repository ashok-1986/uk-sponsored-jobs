"""Vacancy pages."""
from django.contrib.auth.decorators import login_not_required
from django.core.paginator import Paginator
from django.db.models import F, Q
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET
from jobs.models import Vacancy
from sponsors.models import CompaniesHouseMatch
from sponsors.verdict import LICENSED, check_employer


def add_licence_verdicts(vacancies):
    """Set .verdict on each: licensed, ambiguous or unconfirmed. A company number is used only when set."""
    numbers = {v.company_number for v in vacancies if v.company_number}
    licensed = set(
        CompaniesHouseMatch.objects.filter(
            company_number__in=numbers, band="clean", sponsor__ingest__status="active"
        ).values_list("company_number", flat=True)
    ) if numbers else set()
    # shortcut: up to 20 unthrottled name checks a page; cache or store verdicts before the feed list grows.
    by_name = {}
    for vacancy in vacancies:
        if vacancy.company_number in licensed:
            vacancy.verdict = LICENSED
            continue
        if vacancy.company_name not in by_name:
            by_name[vacancy.company_name] = check_employer(vacancy.company_name).kind
        vacancy.verdict = by_name[vacancy.company_name]


@login_not_required
@require_GET
def vacancy_list(request):
    """Vacancy list page with filters."""
    query = request.GET.get("q", "").strip()
    location = request.GET.get("location", "").strip()
    employment_type = request.GET.get("employment_type", "").strip()
    remote_type = request.GET.get("remote_type", "").strip()
    source = request.GET.get("source", "").strip()

    vacancies = Vacancy.objects.live()

    if query:
        vacancies = vacancies.filter(
            Q(title__icontains=query) |
            Q(company_name__icontains=query) |
            Q(description__icontains=query)
        )
    if location:
        vacancies = vacancies.filter(
            Q(location__icontains=location) |
            Q(company_name__icontains=location)
        )
    if employment_type:
        vacancies = vacancies.filter(employment_type=employment_type)
    if remote_type:
        vacancies = vacancies.filter(remote_type=remote_type)
    if source:
        vacancies = vacancies.filter(source=source)

    page_obj = Paginator(vacancies.order_by(F("posted_at").desc(nulls_last=True), "-pk"), 20).get_page(
        request.GET.get("page")
    )
    add_licence_verdicts(page_obj)

    # Facets for filter UI
    sources = Vacancy.objects.live().values_list("source", flat=True).distinct()
    employment_types = Vacancy.EmploymentType.choices

    context = {
        "page_obj": page_obj,
        "any_live": Vacancy.objects.live().exists(),
        "query": query,
        "selected_location": location,
        "selected_employment_type": employment_type,
        "selected_remote_type": remote_type,
        "selected_source": source,
        "sources": sources,
        "employment_types": employment_types,
        "remote_types": Vacancy.RemoteType.choices,
    }
    return render(request, "jobs/vacancy_list.html", context)


@login_not_required
@require_GET
def vacancy_detail(request, pk: int):
    """Vacancy detail page."""
    vacancy = get_object_or_404(Vacancy.objects.live(), pk=pk)
    add_licence_verdicts([vacancy])
    context = {"vacancy": vacancy}
    return render(request, "jobs/vacancy_detail.html", context)
