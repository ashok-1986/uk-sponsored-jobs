"""Degree and skills to role families."""
from collections import Counter
from dataclasses import dataclass
from typing import List, Tuple
from reference.matching import match_degree, match_skill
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

        skill_list = [s.strip() for s in skills.split(",") if s.strip()]
        degree_rows, skill_rows = [], []  # skill_rows: one list of matched rows per typed skill
        soc_scores = Counter()

        if mode == "part_time":
            # Part-time friendly SOCs only, matched on skills. Degree matching is less relevant.
            for skill in skill_list:
                skill_rows.append(list(SocSkillMap.objects.filter(
                    skill__icontains=skill, soc_id__in=self.PART_TIME_FRIENDLY_SOCS
                ).order_by("skill", "soc_id")))
            skill_weight = self.SKILL_WEIGHT * 2  # Higher weight for part-time skills
        else:
            if degree:
                degree_rows = match_degree(degree, list(SocDegreeMap.objects.order_by("degree_subject", "soc_id")))
            all_skills = list(SocSkillMap.objects.order_by("skill", "soc_id")) if skill_list else []
            skill_rows = [match_skill(skill, all_skills) for skill in skill_list]
            skill_weight = self.SKILL_WEIGHT

        for row in degree_rows:
            soc_scores[row.soc_id] += self.DEGREE_WEIGHT
        for rows in skill_rows:
            for row in rows:
                soc_scores[row.soc_id] += skill_weight

        # Best score first; the code breaks a tie, so the same input always gives the same list.
        top_soc_ids = sorted(soc_scores, key=lambda code: (-soc_scores[code], code))[: self.MAX_ROLES]
        titles = dict(SocOccupation.objects.filter(code__in=top_soc_ids).values_list("code", "title"))
        max_possible = self.DEGREE_WEIGHT * 3 + self.SKILL_WEIGHT * 5  # rough max

        role_families = []
        for soc_id in top_soc_ids:
            # Only rows the student's own words matched: the page says "From your degree".
            degree_reasons = [(r.degree_subject, r.reason) for r in degree_rows if r.soc_id == soc_id]
            skill_reasons = list(dict.fromkeys(
                (r.skill, r.reason) for rows in skill_rows for r in rows if r.soc_id == soc_id
            ))
            role_families.append(RoleFamily(
                code=soc_id,
                title=titles[soc_id],
                degree_reasons=degree_reasons[:3],
                skill_reasons=skill_reasons[:3],
                match_score=min(100, int((soc_scores[soc_id] / max_possible) * 100)),  # 0-100
            ))
        return role_families
