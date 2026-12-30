"""Vacancy pages."""
from django.contrib.auth.decorators import login_not_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET
from jobs.models import Vacancy


@login_not_required
@require_GET
def vacancy_list(request):
    """Vacancy list page with filters."""
    query = request.GET.get("q", "").strip()
    location = request.GET.get("location", "").strip()
    employment_type = request.GET.get("employment_type", "").strip()
    remote_type = request.GET.get("remote_type", "").strip()
    source = request.GET.get("source", "").strip()

    vacancies = Vacancy.objects.select_related("ch_company").filter(
        expires_at__isnull=True) | Vacancy.objects.filter(expires_at__gte=timezone.now())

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

    vacancies = vacancies.select_related("ch_company").order_by("-posted_at")

    # Pagination
    from django.core.paginator import Paginator
    paginator = Paginator(vacancies, 20)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    # Facets for filter UI
    sources = Vacancy.objects.values_list("source", flat=True).distinct()
    employment_types = Vacancy.EmploymentType.choices
    remote_types = Vacancy.RemoteType.choices

    context = {
        "page_obj": page_obj,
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
    vacancy = get_object_or_404(Vacancy, pk=pk)
    context = {"vacancy": vacancy}
    return render(request, "jobs/vacancy_detail.html", context)
