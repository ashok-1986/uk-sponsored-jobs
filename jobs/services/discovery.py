"""Degree and skills to role families."""
from collections import Counter
from dataclasses import dataclass
from typing import List, Tuple
from django.db.models import Q
from reference.models import SocDegreeMap, SocOccupation, SocSkillMap


@dataclass
class RoleFamily:
    """A role family matched to the candidate's profile."""
    code: str
    title: str
    degree_reasons: List[Tuple[str, str]]  # (degree_subject, reason)
    skill_reasons: List[Tuple[str, str]]   # (skill, reason)
    match_score: float  # 0-100


class RoleDiscoveryService:
    """Maps degree + skills → 3-5 role families with SOC codes and reasoning."""

    DEGREE_WEIGHT = 2.0
    SKILL_WEIGHT = 1.0
    MAX_ROLES = 5

    # Part-time friendly SOC 2020 codes (retail, hospitality, care, etc.). Editorial list, not from a source:
    # entries were re-coded to official SOC 2020 codes by title on 2026-12-06; see data/soc/README.md.
    PART_TIME_FRIENDLY_SOCS = {
        "6112",  # Teaching assistants
        "6113",  # Educational support assistants
        "6117",  # Playworkers
        "6131",  # Nursing auxiliaries and assistants
        "6132",  # Ambulance staff (excluding paramedics)
        "6133",  # Dental nurses
        "6211",  # Sports and leisure assistants
        "6212",  # Travel agents
        "6213",  # Air travel assistants
        "6214",  # Rail travel assistants
        "6219",  # Leisure and travel service occupations not elsewhere classified.
        "6221",  # Hairdressers and barbers
        "6222",  # Beauticians and related occupations
        "6231",  # Housekeepers and related occupations
        "6232",  # Caretakers
        "6240",  # Cleaning and housekeeping managers and supervisors
        "7111",  # Sales and retail assistants
        "7112",  # Retail cashiers and check-out operators
        "7113",  # Telephone salespersons
        "7122",  # Debt, rent and other cash collectors
        "7123",  # Roundspersons and van salespersons
        "7124",  # Market and street traders and assistants
        "9219",  # Elementary administration occupations not elsewhere classified.
        "9229",  # Elementary cleaning occupations not elsewhere classified.
    }

    def __init__(self):
        self._degree_cache = None
        self._skill_cache = None

    def discover(self, degree: str = "", skills: str = "", mode: str = "full_time") -> List[RoleFamily]:
        """
        Discover role families from degree and skills.
        
        Args:
            degree: Degree subject (e.g., "Computer Science")
            skills: Comma-separated skills (e.g., "Python, React, AWS")
            mode: "full_time" or "part_time"
            
        Returns:
            List of RoleFamily objects (max 5), sorted by match score
        """
        degree = degree.strip()
        skills = skills.strip()
        mode = mode.lower()

        if not degree and not skills:
            return []

        soc_scores = Counter()

        if mode == "part_time":
            # For part-time, use part-time friendly SOCs and weight by skill match only
            if skills:
                skill_list = [s.strip() for s in skills.split(",") if s.strip()]
                for skill in skill_list:
                    skill_maps = SocSkillMap.objects.filter(
                        skill__icontains=skill
                    ).select_related("soc")
                    for sm in skill_maps:
                        if sm.soc_id in self.PART_TIME_FRIENDLY_SOCS:
                            soc_scores[sm.soc_id] += self.SKILL_WEIGHT * 2  # Higher weight for part-time skills
            # For part-time, degree matching is less relevant
        else:
            # Full-time mode: use degree and skills mapping
            # Score by degree
            if degree:
                degree_maps = SocDegreeMap.objects.filter(
                    degree_subject__icontains=degree
                ).select_related("soc")
                for dm in degree_maps:
                    soc_scores[dm.soc_id] += self.DEGREE_WEIGHT

            # Score by skills
            if skills:
                skill_list = [s.strip() for s in skills.split(",") if s.strip()]
                for skill in skill_list:
                    skill_maps = SocSkillMap.objects.filter(
                        skill__icontains=skill
                    ).select_related("soc")
                    for sm in skill_maps:
                        soc_scores[sm.soc_id] += self.SKILL_WEIGHT

        # Get top SOC codes
        top_soc_ids = [soc_id for soc_id, _ in soc_scores.most_common(self.MAX_ROLES)]

        role_families = []
        for soc_id in top_soc_ids:
            try:
                occ = SocOccupation.objects.get(code=soc_id)
                
                # Get degree reasons
                # Only rows the student's own words matched: the page says "From your degree".
                degree_reasons = []
                if degree and mode != "part_time":
                    degree_reasons = list(SocDegreeMap.objects.filter(
                        soc_id=soc_id, degree_subject__icontains=degree
                    ).values_list("degree_subject", "reason")[:3])

                # Get skill reasons
                typed = Q()
                for skill in filter(None, (s.strip() for s in skills.split(","))):
                    typed |= Q(skill__icontains=skill)
                skill_reasons = []
                if typed:
                    skill_reasons = list(SocSkillMap.objects.filter(
                        typed, soc_id=soc_id
                    ).values_list("skill", "reason")[:3])

                # Calculate match score (0-100)
                max_possible = self.DEGREE_WEIGHT * 3 + self.SKILL_WEIGHT * 5  # rough max
                raw_score = soc_scores[soc_id]
                match_score = min(100, int((raw_score / max_possible) * 100))

                role_families.append(RoleFamily(
                    code=occ.code,
                    title=occ.title,
                    degree_reasons=degree_reasons,
                    skill_reasons=skill_reasons,
                    match_score=match_score,
                ))
            except SocOccupation.DoesNotExist:
                pass

        # Sort by match score descending
        role_families.sort(key=lambda r: r.match_score, reverse=True)
        return role_families
