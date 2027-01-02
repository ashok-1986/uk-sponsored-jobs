"""Role discovery and the shortlist."""
from urllib.parse import urlencode

from django import forms
from django.conf import settings
from django.db.models import Q
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST
from accounts import feedback
from accounts.hours import hours_cell
from accounts.models import Profile
from jobs.models import SavedEmployer, Vacancy
from jobs.saved import with_register
from reference.pay import minimums
from reference.models import LaunchRole, SocOccupation, SocSicMap
from reference.role_status import NOT_CHECKED, SHOWS_EMPLOYERS, public_status
from sponsors.models import CompaniesHouseMatch, Sponsor
from sponsors.normalise import clean_city
from sponsors.verdict import register_date
from billing.tiers import EntitlementService, Tier, display_price
from jobs.services import RoleDiscoveryService, ShortlistService


FREE_EMPLOYERS = 3   # PRD 8.1: free gets the match count and 3 named employers
PAID_EMPLOYERS = 50  # shortcut: no paging yet, add it before selling a longer paid list


@require_GET
def role_discover(request):
    """Role discovery: degree + skills → 3–5 role families with SOC codes + reasoning."""
    degree = request.GET.get("degree", "").strip()
    skills = request.GET.get("skills", "").strip()
    mode = "part_time" if request.GET.get("mode") == "part_time" else "full_time"
    # Part-time matching needs a skill. With a degree only, send them to the part-time searches.
    if mode == "part_time" and request.GET.get("degree", "").strip() and not skills:
        return redirect("jobs:part_time")

    profile = Profile.objects.filter(user=request.user).first() if request.user.is_authenticated else None
    prefilled = False
    # A value in the URL always wins, even an empty one: that is how "Clear" gets an empty form.
    if profile and "degree" not in request.GET and "skills" not in request.GET:
        degree, skills = profile.degree, profile.skills
        prefilled = bool(degree or skills)

    # Saved skills alone only fill the form. A saved degree is enough to search.
    searched = bool(degree) or (bool(skills) and not prefilled)
    role_families = RoleDiscoveryService().discover(degree=degree, skills=skills, mode=mode) if searched else []

    for family in role_families:
        family.status = public_status(family.code)
        family.shows_employers = family.status in SHOWS_EMPLOYERS
    # Figures only where a person has found the role sponsorable; shortage-list roles have other rules.
    pay = minimums([family.code for family in role_families if family.status == "sponsorable"])
    for family in role_families:
        family.pay = pay.get(family.code)

    open_codes = [family.code for family in role_families if family.shows_employers]
    city = clean_city(request.GET.get("city", "")) or (profile.city if profile else "")
    stats = []
    if role_families:
        published = register_date()
        nearby = ShortlistService().count_employers(open_codes, city, "") if city and open_codes else None
        stats = [
            ("Roles matched", len(role_families), "From your degree and skills"),
            ("Sponsors near you", nearby, f"In {city}, for these roles"),
            ("Register published", published and f"{published.day} {published:%b %Y}", "Latest gov.uk file we loaded"),
        ]

    context = {
        "stats": stats,
        "city": city,
        "open_codes": open_codes,
        "searched": searched,
        "prefilled": prefilled,
        "offer_save": bool(profile and degree and degree != profile.degree and len(degree) <= 200),
        "degree": degree,
        "skills": skills,
        "mode": mode,
        "role_families": role_families,
    }
    return render(request, "jobs/role_discover.html", context)


class DegreeForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ["degree"]


@require_POST
def save_degree(request):
    """Keep the degree just searched on the signed-in student's profile."""
    form = DegreeForm(request.POST, instance=get_object_or_404(Profile, user=request.user))
    if not form.is_valid() or not form.cleaned_data["degree"]:
        return HttpResponseBadRequest()
    form.save()
    again = {"degree": form.cleaned_data["degree"], "skills": request.POST.get("skills", "")}
    if request.POST.get("mode") == "part_time":
        again["mode"] = "part_time"
    return redirect(f"{reverse('jobs:role_discover')}?{urlencode(again)}")


@require_GET
def shortlist(request):
    """Shortlist: ranked sponsors filtered by selected role families + location + band."""
    # Codes in the URL are a fresh choice: kept on the profile when signed in, else in the session.
    role_codes = request.GET.getlist("role_code")
    signed_in = request.user.is_authenticated
    profiles = Profile.objects.filter(user=request.user) if signed_in else Profile.objects.none()
    if role_codes:
        # Only codes we know are kept. The page still answers for what was asked.
        known = list(SocOccupation.objects.filter(code__in=role_codes).values_list("code", flat=True))
        if known and signed_in:
            profiles.update(role_codes=known)
        elif known:
            request.session["selected_roles"] = known
    else:
        role_codes = profiles.values_list("role_codes", flat=True).first() or request.session.get("selected_roles", [])

    location = request.GET.get("location", "").strip()
    band = request.GET.get("band", "").strip()

    # The cap is applied on the server, so a free page never contains the other names.
    paid = EntitlementService.can_access(EntitlementService.tier_for(request.user), "shortlist")
    selected_roles = list(SocOccupation.objects.filter(code__in=role_codes))
    # Employers are listed only for a role a person has reviewed and found sponsorable.
    status = {role.code: public_status(role.code) for role in selected_roles}
    open_codes = [code for code, value in status.items() if value in SHOWS_EMPLOYERS]

    service = ShortlistService()
    shortlist_items = service.build_shortlist(
        role_codes=open_codes,
        location=location,
        band=band,
        limit=PAID_EMPLOYERS if paid else FREE_EMPLOYERS,
    )

    checked = set(SocSicMap.objects.filter(soc_id__in=open_codes).values_list("soc_id", flat=True))
    unsponsorable = [code for code, value in status.items() if value == "not_sponsorable"]
    nearest = {
        code
        for role in LaunchRole.objects.filter(
            Q(main_soc_id__in=unsponsorable) | Q(other_socs__has_any_keys=unsponsorable)
        )
        for code in role.nearest_sponsorable
        if public_status(code) in SHOWS_EMPLOYERS
    }

    # Facets for filter UI
    routes = Sponsor.objects.filter(ingest__status="active").values_list(
        "route", flat=True
    ).distinct().order_by("route")
    bands = CompaniesHouseMatch.Band.choices
    towns = Sponsor.objects.filter(ingest__status="active").exclude(
        town=""
    ).values_list("town", flat=True).distinct().order_by("town")[:100]

    published = register_date()
    context = {
        "stats": [
            ("Roles selected", len(selected_roles) or None, "Change them any time"),
            ("Matching employers", service.count_employers(open_codes, location, band) if open_codes else None,
             "One for each name and town"),
            ("Register published", published and f"{published.day} {published:%b %Y}", "Latest gov.uk file we loaded"),
            *filter(None, [hours_cell(profiles.first())]),
        ],
        "shortlist_items": shortlist_items,
        "total": service.count_employers(open_codes, location, band),
        "paid": paid,
        "paid_employers": PAID_EMPLOYERS,
        "entry_price": display_price(Tier.ENTRY),
        "has_vacancies": Vacancy.objects.live().exists(),
        "selected_roles": selected_roles,
        "no_role": not role_codes,
        "not_checked": bool(role_codes) and not checked,
        "unchecked_roles": [r.title for r in selected_roles if status[r.code] == NOT_CHECKED],
        "shortage_roles": [r.title for r in selected_roles if status[r.code] == "shortage_list_only"],
        "unsponsorable_roles": [r.title for r in selected_roles if r.code in unsponsorable],
        "unlinked_roles": [r.title for r in selected_roles if r.code in open_codes and r.code not in checked],
        "nearest_roles": SocOccupation.objects.filter(code__in=nearest),
        "unknown_role": len(set(role_codes)) > len(selected_roles),  # a flag, so URL text is never echoed
        "selected_location": location,
        "selected_band": band,
        "routes": [r for r in Sponsor.objects.filter(ingest__status="active").values_list("route", flat=True).distinct() if r],
        "bands": CompaniesHouseMatch.Band.choices,
        "towns": [t for t in Sponsor.objects.filter(ingest__status="active").exclude(town="").values_list("town", flat=True).distinct().order_by("town")[:100] if t],
        "all_role_families": SocOccupation.objects.all().order_by("title"),
    }
    if settings.SAVED_EMPLOYERS_ENABLED and signed_in:
        mine = SavedEmployer.objects.filter(user=request.user)
        status = request.GET.get("status", "")
        status = status if status in SavedEmployer.Status.values else ""
        context["saved_on"] = True
        # Where Save, Update and Remove return to. Built here, so other URL text is never echoed.
        context["back"] = request.path + (f"?status={status}" if status else "")
        context["saved"] = with_register(mine.filter(status=status) if status else mine)
        context["saved_status"] = status
        context["statuses"] = SavedEmployer.Status.choices
        total_saved = mine.count()
        context["stats"] += [
            ("Saved employers", total_saved, "On your list"),
            ("Approached", mine.filter(status=SavedEmployer.Status.APPROACHED).count() if total_saved else None,
             "Marked by you"),
        ]
    if shortlist_items:  # only someone who has seen employers has used the shortlist
        context["card"] = feedback.card(request, "shortlist", "Was this useful?")
    return render(request, "jobs/shortlist.html", context)
