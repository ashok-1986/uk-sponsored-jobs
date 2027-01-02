"""Sponsor search, company pages and the employer name check."""
from django.conf import settings
from django.db.models import Count, Q, Case, When, IntegerField
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET
from accounts.models import Profile
from jobs import saved
from jobs.models import Vacancy
from reference.pay import minimums
from reference.models import SocOccupation, SocSicMap
from reference.role_status import SHOWS_EMPLOYERS, public_status
from sponsors.cities import city_options
from sponsors.models import CHCompany, CompaniesHouseMatch, Sponsor
from sponsors.normalise import clean_city
from sponsors.verdict import MAX_BATCH, MIN_KEY, batch_summary, check_employer, register_date, search_key
from accounts.security import client_ip, over_limit, rate_limited


# Quick-pick chips. One is shown only if the active register has that route.
ROUTE_CHIPS = ("Skilled Worker", "Health and Care", "Scale-up", "Global Business Mobility")
ROUTE_FAMILY = "Global Business Mobility"  # the register lists its routes as "Global Business Mobility: ..."
A_RATED = "(A "  # "Worker (A rating)", "Worker (A (Premium))"

CHECKS_PER_10_MIN = 60  # per IP; generous because students can share one campus address


@require_GET
def job_search(request):
    """Search sponsors with filters: query, route, band, city."""
    query = request.GET.get("q", "").strip()
    route = request.GET.get("route", "").strip()
    band = request.GET.get("band", "").strip()
    a_rated = request.GET.get("rating") == "a"
    # Old links carry ?town=; it means the same city.
    town = request.GET.get("town", "").strip()
    city = request.GET.get("city", "").strip() or clean_city(town)
    # A fresh visit starts on the student's own city. Any value in the URL wins, even an empty one.
    prefilled = False
    if not request.GET:
        city = clean_city(Profile.objects.filter(user=request.user).values_list("city", flat=True).first() or "")
        prefilled = bool(city)
    if city and not clean_city(city):  # the form sends an old ?town= value back as city
        town, city = city, ""

    # Base queryset: sponsors with their match data
    register = Sponsor.objects.filter(ingest__status="active")
    sponsors = register.select_related("ch_match")

    if query:
        name = Q(organisation_name__icontains=query) | Q(normalised_name__icontains=query)
        # Name matches first, so a busy town cannot push them past the 50 shown.
        sponsors = sponsors.filter(name | Q(town__iexact=query) | Q(city__iexact=query)).order_by(
            Case(When(name, then=0), default=1, output_field=IntegerField()), "organisation_name", "pk"
        )
    if route == ROUTE_FAMILY:
        sponsors = sponsors.filter(route__istartswith=route)
    elif route:
        sponsors = sponsors.filter(route__iexact=route)
    if a_rated:
        sponsors = sponsors.filter(type_rating__icontains=A_RATED)
    if band:
        sponsors = sponsors.filter(ch_match__band=band)
    if city:
        sponsors = sponsors.filter(city__iexact=city)
    elif town:  # an old link to something that is not a city still filters as it did
        sponsors = sponsors.filter(town__iexact=town)

    # Facets for filter UI
    routes = Sponsor.objects.filter(ingest__status="active").values_list(
        "route", flat=True
    ).distinct().order_by("route")
    cities = city_options()
    selected = city or town
    if selected and selected not in cities:  # keep the choice selected, so changing another filter keeps it
        cities.append(selected)

    routes = [r for r in routes if r]
    chips = [c for c in ROUTE_CHIPS if any(r.startswith(c) for r in routes)]
    if selected_route := route:
        if selected_route not in routes:
            routes.append(selected_route)
    # Role words and codes go to the shortlist, which applies the review gate and the free employer cap.
    # Filtering the directory by role here would get round both.
    roles = []
    if len(query) >= 3:
        match = Q(code=query) if query.isdigit() else Q(title__icontains=query)
        roles = SocOccupation.objects.filter(match).order_by("title")[:3]

    total = sponsors.count()
    published = register_date()
    stats = [
        ("Register entries", register.count(), "One row for each organisation and route"),
        ("A-rated entries", register.filter(type_rating__icontains=A_RATED).count(), "Rows with an A rating"),
        ("Matching your search", total, "Rows matching the filters now"),
        ("Register published", published and f"{published.day} {published:%b %Y}", "Latest gov.uk file we loaded"),
    ]

    context = {
        "results": sponsors[:50],
        "total": total,
        "stats": stats if published or total else [],
        "published": published,
        "chips": chips,
        "saved_on": settings.SAVED_EMPLOYERS_ENABLED,
        "pay_on": settings.PAY_CHECK_ENABLED,
        "a_rated": a_rated,
        "roles": roles,
        "query": query,
        "selected_route": route,
        "selected_band": band,
        "selected_city": selected,
        "any_companies": CHCompany.objects.filter(
            company_number__in=CompaniesHouseMatch.objects.values("company_number")
        ).exists(),
        "routes": routes,
        "bands": CompaniesHouseMatch.Band.choices,
        "cities": cities,
        "prefilled": prefilled,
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
def sponsor_detail(request, pk):
    """One register entry. Ids change at each register load, so only the active version is served."""
    sponsor = get_object_or_404(Sponsor.objects.select_related("ch_match"), pk=pk, ingest__status="active")
    routes = (Sponsor.objects.filter(ingest_id=sponsor.ingest_id, normalised_name=sponsor.normalised_name,
                                     town__iexact=sponsor.town)
              .exclude(route="").values_list("route", flat=True).distinct().order_by("route"))
    match = getattr(sponsor, "ch_match", None)
    # The same rule as the shortlist: an A-rated Skilled Worker row, linked by industry code, reviewed roles only.
    roles = []
    # This page may be another route's row: take the industry codes from the row that qualifies.
    worker = Sponsor.objects.filter(
        ingest_id=sponsor.ingest_id, normalised_name=sponsor.normalised_name, town__iexact=sponsor.town,
        route="Skilled Worker", type_rating__startswith="Worker (A", ch_match__isnull=False,
    ).select_related("ch_match").first()
    if worker and worker.ch_match.sic_codes:
        codes = SocSicMap.objects.filter(sic_code__in=worker.ch_match.sic_codes).values_list("soc_id", flat=True)
        roles = [role for role in SocOccupation.objects.filter(code__in=codes).order_by("title")
                 if public_status(role.code) in SHOWS_EMPLOYERS]
    pay = minimums([role.code for role in roles if public_status(role.code) == "sponsorable"])
    for role in roles:
        role.pay = pay.get(role.code)
    published = register_date()
    published = published and f"{published.day} {published:%b %Y}"
    city = sponsor.city or sponsor.town
    stats = [
        ("Rating", sponsor.type_rating, "As written on the register"),
        ("City", city, "From the register address"),
        ("Routes", len(routes) or None, "Licensed routes for this employer"),
        ("Matched SOC codes", ", ".join(role.code for role in roles), "From our role data"),
    ]
    actions_on = settings.NEXT_ACTIONS_ENABLED
    picked = []
    if actions_on:
        picked = (Profile.objects.filter(user=request.user).values_list("role_codes", flat=True).first()
                  or request.session.get("selected_roles", []))
    ticking = actions_on and settings.SAVED_EMPLOYERS_ENABLED
    kept = saved.find(request.user, sponsor.organisation_name, sponsor.town) if ticking else None
    return render(request, "jobs/sponsor_detail.html", {
        "actions_on": actions_on, "ticking": ticking, "picked": bool(picked),
        "fits": [role.title for role in roles if role.code in picked],
        "steps": saved.PREP_STEPS, "done": kept.prep_done if kept else [],
        "sponsor": sponsor, "match": match, "routes": routes, "roles": roles,
        "city": city, "published": published, "stats": stats, "saved_on": settings.SAVED_EMPLOYERS_ENABLED,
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
