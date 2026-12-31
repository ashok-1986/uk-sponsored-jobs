"""Sponsor search, company pages and the employer name check."""
from django.db.models import Count, Q, Case, When, IntegerField
from django.shortcuts import render
from django.views.decorators.http import require_GET
from jobs.models import Vacancy
from sponsors.models import CHCompany, CompaniesHouseMatch, Sponsor
from sponsors.verdict import MAX_BATCH, MIN_KEY, batch_summary, check_employer, register_date, search_key
from accounts.security import client_ip, over_limit, rate_limited


CHECKS_PER_10_MIN = 60  # per IP; generous because students can share one campus address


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
        name = Q(organisation_name__icontains=query) | Q(normalised_name__icontains=query)
        # Name matches first, so a busy town cannot push them past the 50 shown.
        sponsors = sponsors.filter(name | Q(town__iexact=query)).order_by(
            Case(When(name, then=0), default=1, output_field=IntegerField()), "organisation_name", "pk"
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
        "any_companies": CHCompany.objects.filter(
            company_number__in=CompaniesHouseMatch.objects.values("company_number")
        ).exists(),
        "routes": [r for r in routes if r],
        "bands": CompaniesHouseMatch.Band.choices,
        "towns": [t for t in towns if t],
    }
    return render(request, "jobs/search.html", context)


@require_GET
def employer_check(request):
    """Is this employer on the register? One legal name, or one per line (up to MAX_BATCH)."""
    text = request.GET.get("q", "")[:2000]
    names = [line.strip()[:200] for line in text.splitlines() if line.strip()][:MAX_BATCH]
    too_short = [name for name in names if len(search_key(name)) < MIN_KEY]
    names = [name for name in names if name not in too_short]
    # One hit per name, so a batch of 20 cannot buy 20 lookups for the price of one.
    hits = [over_limit(("check:ip", client_ip(request), CHECKS_PER_10_MIN, 600)) for _ in names]
    if any(hits):
        return rate_limited(request)
    verdicts = [check_employer(name) for name in names]
    return render(request, "jobs/employer_check.html", {
        "query": text,
        "verdicts": verdicts,
        "too_short": too_short,
        "blank": "q" in request.GET and not names and not too_short,
        "summary": batch_summary(verdicts) if len(verdicts) > 1 else None,
        "register_date": register_date(),
    })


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
        "open_roles": Vacancy.objects.live().filter(company_number=company_number).order_by("title"),
        "matches": matches,
        "routes": [r for r in routes if r],
        "match_count": matches.count(),
        "clean_count": matches.filter(band="clean").count(),
        "questionable_count": matches.filter(band="questionable").count(),
        "unmatched_count": matches.filter(band="unmatched").count(),
    }
    return render(request, "jobs/company_detail.html", context)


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
