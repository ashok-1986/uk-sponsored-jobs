"""Views for job search, company profiles, role discovery, and candidate dashboard."""
import logging
from collections import Counter
from django.contrib.auth.decorators import login_not_required, login_required
from django.db.models import Count, Q, Case, When, IntegerField
from django.shortcuts import get_object_or_404, render, redirect
from django.views.decorators.http import require_GET, require_http_methods
from django.http import JsonResponse
from django.conf import settings

from billing.models import Application, Tier
from jobs.models import Vacancy
from reference.models import SocDegreeMap, SocOccupation, SocSkillMap
from sponsors.models import CHCompany, CompaniesHouseMatch, Sponsor
from jobs.services import RoleDiscoveryService, ShortlistService, EntitlementService
from jobs.cv_services import CVParser, JDParser, CVMatcher
from jobs.part_time import clean_town, searches

logger = logging.getLogger(__name__)
MAX_CV_BYTES = 5 * 1024 * 1024

@login_not_required
@require_GET
def job_search(request):
    """Search sponsors with filters: query, route, band, town."""
    query = request.GET.get("q", "").strip()
    route = request.GET.get("route", "").strip()
    band = request.GET.get("band", "").strip()
    town = request.GET.get("town", "").strip()

    # Base queryset: sponsors with their match data
    sponsors = Sponsor.objects.select_related("ch_match").filter(
        ingest__status="active"
    )

    if query:
        sponsors = sponsors.filter(
            Q(organisation_name__icontains=query) |
            Q(normalised_name__icontains=query)
        )
    if route:
        sponsors = sponsors.filter(route__iexact=route)
    if band:
        sponsors = sponsors.filter(ch_match__band=band)
    if town:
        sponsors = sponsors.filter(town__iexact=town)

    # Facets for filter UI
    routes = Sponsor.objects.filter(ingest__status="active").values_list(
        "route", flat=True
    ).distinct().order_by("route")
    bands = CompaniesHouseMatch.Band.choices
    towns = Sponsor.objects.filter(ingest__status="active").exclude(
        town=""
    ).values_list("town", flat=True).distinct().order_by("town")[:100]

    context = {
        "results": sponsors[:50],
        "total": sponsors.count(),
        "query": query,
        "selected_route": route,
        "selected_band": band,
        "selected_town": town,
        "routes": [r for r in routes if r],
        "bands": CompaniesHouseMatch.Band.choices,
        "towns": [t for t in towns if t],
    }
    return render(request, "jobs/search.html", context)


@login_not_required
@require_GET
def role_discover(request):
    """Role discovery: degree + skills → 3–5 role families with SOC codes + reasoning."""
    degree = request.GET.get("degree", "").strip()
    skills = request.GET.get("skills", "").strip()
    mode = request.GET.get("mode", "full_time")  # full_time or part_time

    service = RoleDiscoveryService()
    role_families = service.discover(degree=degree, skills=skills, mode=mode)

    context = {
        "degree": degree,
        "skills": skills,
        "mode": mode,
        "role_families": role_families,
    }
    return render(request, "jobs/role_discover.html", context)


@login_not_required
@require_GET
def part_time(request):
    """Part-time roles while studying: one outbound search per role. No sponsor licence is involved."""
    town = clean_town(request.GET.get("town", ""))
    return render(request, "jobs/part_time.html", {"town": town, "searches": searches(town)})


@login_not_required
@require_GET
def shortlist(request):
    """Shortlist: ranked sponsors filtered by selected role families + location + band."""
    # Get selected role families from session or GET
    role_codes = request.GET.getlist("role_code")
    if not role_codes and request.session.get("selected_roles"):
        role_codes = request.session.get("selected_roles", [])

    # Store in session for persistence
    if role_codes:
        request.session["selected_roles"] = role_codes

    location = request.GET.get("location", "").strip()
    band = request.GET.get("band", "").strip()

    service = ShortlistService()
    shortlist_items = service.build_shortlist(
        role_codes=role_codes,
        location=location,
        band=band,
        limit=50,
    )

    # Get role families for display
    selected_roles = list(SocOccupation.objects.filter(code__in=role_codes)) if role_codes else []

    # Facets for filter UI
    routes = Sponsor.objects.filter(ingest__status="active").values_list(
        "route", flat=True
    ).distinct().order_by("route")
    bands = CompaniesHouseMatch.Band.choices
    towns = Sponsor.objects.filter(ingest__status="active").exclude(
        town=""
    ).values_list("town", flat=True).distinct().order_by("town")[:100]

    context = {
        "shortlist_items": shortlist_items,
        "total": len(shortlist_items),
        "selected_roles": list(SocOccupation.objects.filter(code__in=role_codes)) if role_codes else [],
        "selected_location": location,
        "selected_band": band,
        "routes": [r for r in Sponsor.objects.filter(ingest__status="active").values_list("route", flat=True).distinct() if r],
        "bands": CompaniesHouseMatch.Band.choices,
        "towns": [t for t in Sponsor.objects.filter(ingest__status="active").exclude(town="").values_list("town", flat=True).distinct().order_by("town")[:100] if t],
        "all_role_families": SocOccupation.objects.all().order_by("title"),
    }
    return render(request, "jobs/shortlist.html", context)


@login_required
def dashboard(request):
    """Candidate dashboard: applications pipeline, saved roles, profile completion."""
    from accounts.models import Profile

    profile = request.user.profile
    is_full_time = profile.mode == Profile.Mode.FULL_TIME

    tier = EntitlementService.tier_for(request.user)
    can_access_cv = EntitlementService.can_access(tier, "cv_pack")

    # Get user's applications
    applications_qs = Application.objects.filter(user=request.user).select_related(
        "sponsor", "sponsor__ch_match"
    ).order_by("-created_at")

    applications = {
        "saved": applications_qs.filter(status=Application.Status.SAVED)[:10],
        "applied": applications_qs.filter(status=Application.Status.APPLIED)[:10],
        "in_review": applications_qs.filter(status=Application.Status.IN_REVIEW)[:10],
        "interview": applications_qs.filter(status=Application.Status.INTERVIEW)[:10],
        "offer": applications_qs.filter(status=Application.Status.OFFER)[:5],
        "rejected": applications_qs.filter(status=Application.Status.REJECTED)[:10],
    }

    context = {
        "is_full_time": is_full_time,
        "applications": applications,
        "user": request.user,
        "can_access_cv": can_access_cv,
        "current_tier": tier,
    }
    return render(request, "jobs/dashboard.html", context)


@login_required
@require_http_methods(["GET", "POST"])
def cv_pack(request):
    """CV Pack: upload CV + JD → match score, missing skills, tailored draft."""
    tier = EntitlementService.tier_for(request.user)
    if not EntitlementService.can_access(tier, "cv_pack"):
        # Free+Single Scan pilot: CV Pack cannot be bought yet, and Single Scan does not include it.
        return render(request, "jobs/cv_pack.html", {"coming_soon": True})

    if request.method == "POST":
        cv_file = request.FILES.get("cv_file")
        job_description = request.POST.get("job_description", "").strip()

        if cv_file and job_description:
            if cv_file.size > MAX_CV_BYTES:
                return render(request, "jobs/cv_pack.html", {
                    "error": "That file is over 5 MB. Please upload a smaller CV.",
                }, status=400)
            try:
                cv_text = CVParser.parse(cv_file.read(), cv_file.name)
            except Exception as e:  # any parser failure on an untrusted file is the user's file, not a server error
                logger.info("CV upload rejected: %s", type(e).__name__)
                return render(request, "jobs/cv_pack.html", {
                    "error": "We couldn't read that file. Upload your CV as a PDF, DOCX or plain-text file.",
                }, status=400)

            # Parse JD
            jd = JDParser.parse(job_description)

            # Match CV against JD
            matcher = CVMatcher()
            result = matcher.match(cv_text, jd)

            context = {
                "match_score": result.match_score,
                "missing_skills": result.missing_skills,
                "matched_skills": result.matched_skills,
                "matched_required": result.matched_required,
                "missing_required": result.missing_required,
                "matched_preferred": result.matched_preferred,
                "missing_preferred": result.missing_preferred,
                "tailored_cv_draft": result.tailored_cv_draft,
                "job_description": job_description,
            }
            return render(request, "jobs/cv_pack_result.html", context)

    return render(request, "jobs/cv_pack.html")


@login_not_required
@require_GET
def company_detail(request, company_number):
    """Company profile with all sponsor routes and match details."""
    try:
        company = CHCompany.objects.get(company_number=company_number)
    except CHCompany.DoesNotExist:
        company = None

    # Find all matches to this company
    matches = CompaniesHouseMatch.objects.select_related("sponsor").filter(
        company_number=company_number
    ) if company else CompaniesHouseMatch.objects.none()

    # Distinct routes this company is licensed for
    routes = matches.values_list("sponsor__route", flat=True).distinct()

    context = {
        "company": company,
        "matches": matches,
        "routes": [r for r in routes if r],
        "match_count": matches.count(),
        "clean_count": matches.filter(band="clean").count(),
        "questionable_count": matches.filter(band="questionable").count(),
        "unmatched_count": matches.filter(band="unmatched").count(),
    }
    return render(request, "jobs/company_detail.html", context)


@login_not_required
@require_GET
def company_index(request):
    """List of all companies with sponsor matches, paginated."""
    # Aggregate match counts per company_number from CompaniesHouseMatch
    match_aggregates = CompaniesHouseMatch.objects.exclude(
        company_number=""
    ).values("company_number").annotate(
        match_count=Count("id"),
        clean_count=Count("id", filter=Q(band="clean")),
    ).filter(match_count__gt=0).order_by("-match_count")

    # Get company details for the aggregated company_numbers
    company_numbers = [m["company_number"] for m in match_aggregates]
    companies = CHCompany.objects.filter(company_number__in=company_numbers)

    # Build a lookup dict for match counts
    match_lookup = {m["company_number"]: m for m in match_aggregates}

    # Filter by query
    query = request.GET.get("q", "").strip()
    if query:
        companies = companies.filter(name__icontains=query)

    # Attach match counts to company objects for template
    for company in companies:
        m = match_lookup.get(company.company_number)
        if m:
            company.match_count = m["match_count"]
            company.clean_count = m["clean_count"]
        else:
            company.match_count = 0
            company.clean_count = 0

    context = {
        "companies": companies[:100],
        "total": companies.count(),
        "query": query,
    }
    return render(request, "jobs/company_index.html", context)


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


@login_required
@require_GET
def checkout_start(request, tier: str):
    """Redirect to billing checkout for the given tier."""
    from billing.models import Tier
    if tier not in dict(Tier.choices):
        return JsonResponse({"error": "Invalid tier"}, status=400)
    return redirect("billing:checkout_start", tier=tier)
