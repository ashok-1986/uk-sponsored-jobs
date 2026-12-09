"""Views for browsing by discipline: degree subjects, skills, and occupations."""
from collections import defaultdict

from django.contrib.auth.decorators import login_not_required
from django.db.models import Count
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET

from reference.models import SocDegreeMap, SocOccupation, SocSkillMap


@login_not_required
@require_GET
def discipline_index(request):
    """Index page: all degree subjects and skills as entry points."""
    # Degree subjects with count of mapped occupations
    degree_subjects = SocDegreeMap.objects.values("degree_subject").annotate(
        occ_count=Count("soc", distinct=True)
    ).order_by("-occ_count", "degree_subject")

    # Skills with count of mapped occupations
    skills = SocSkillMap.objects.values("skill").annotate(
        occ_count=Count("soc", distinct=True)
    ).order_by("-occ_count", "skill")

    context = {
        "degree_subjects": degree_subjects,
        "skills": skills,
    }
    return render(request, "disciplines/index.html", context)


@login_not_required
@require_GET
def degree_detail(request, slug):
    """Degree subject detail: occupations mapped to this degree."""
    # Find the degree subject (case-insensitive, slugified)
    degree_maps = SocDegreeMap.objects.filter(
        degree_subject__iexact=slug.replace("-", " ")
    ).select_related("soc").order_by("soc__code")

    if not degree_maps.exists():
        # Try to find by partial match
        degree_maps = SocDegreeMap.objects.filter(
            degree_subject__icontains=slug.replace("-", " ")
        ).select_related("soc").order_by("soc__code")

    occupations = []
    seen = set()
    for dm in degree_maps:
        if dm.soc_id not in seen:
            seen.add(dm.soc_id)
            occupations.append({
                "code": dm.soc.code,
                "title": dm.soc.title,
                "reason": dm.reason,
            })

    context = {
        "degree_subject": degree_maps.first().degree_subject if degree_maps else slug.replace("-", " ").title(),
        "occupations": occupations,
        "total": len(occupations),
    }
    return render(request, "disciplines/degree_detail.html", context)


@login_not_required
@require_GET
def skill_detail(request, slug):
    """Skill detail: occupations mapped to this skill."""
    skill_maps = SocSkillMap.objects.filter(
        skill__iexact=slug.replace("-", " ")
    ).select_related("soc").order_by("soc__code")

    if not skill_maps.exists():
        skill_maps = SocSkillMap.objects.filter(
            skill__icontains=slug.replace("-", " ")
        ).select_related("soc").order_by("soc__code")

    occupations = []
    seen = set()
    for sm in skill_maps:
        if sm.soc_id not in seen:
            seen.add(sm.soc_id)
            occupations.append({
                "code": sm.soc.code,
                "title": sm.soc.title,
                "reason": sm.reason,
            })

    context = {
        "skill": skill_maps.first().skill if skill_maps else slug.replace("-", " ").title(),
        "occupations": occupations,
        "total": len(occupations),
    }
    return render(request, "disciplines/skill_detail.html", context)


@login_not_required
@require_GET
def occupation_detail(request, code):
    """Occupation detail: degree maps and skill maps for this SOC code."""
    occupation = get_object_or_404(SocOccupation, code=code)

    degree_maps = SocDegreeMap.objects.filter(soc=occupation).order_by("degree_subject")
    skill_maps = SocSkillMap.objects.filter(soc=occupation).order_by("skill")

    # Group skills by category for readability
    skills_by_category = defaultdict(list)
    for sm in skill_maps:
        skills_by_category["All"].append(sm.skill)

    context = {
        "occupation": occupation,
        "degree_maps": degree_maps,
        "skill_maps": skill_maps,
        "skills_by_category": dict(skills_by_category),
    }
    return render(request, "disciplines/occupation_detail.html", context)
