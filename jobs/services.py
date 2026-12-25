"""
Core business logic for role discovery, shortlist ranking, and candidate services.
"""
from collections import Counter
from dataclasses import dataclass
from typing import List, Optional, Tuple
from django.db.models import Count, Q, Case, When, IntegerField
from django.db.models.functions import MD5, Concat, Upper

from billing.models import Tier
from reference.models import SocDegreeMap, SocOccupation, SocSicMap, SocSkillMap
from sponsors.models import CHCompany, CompaniesHouseMatch, Sponsor


@dataclass
class RoleFamily:
    """A role family matched to the candidate's profile."""
    code: str
    title: str
    degree_reasons: List[Tuple[str, str]]  # (degree_subject, reason)
    skill_reasons: List[Tuple[str, str]]   # (skill, reason)
    match_score: float  # 0-100


@dataclass
class ShortlistItem:
    """A single employer in the candidate's shortlist."""
    sponsor_id: int
    organisation_name: str
    town: str
    county: str
    route: str
    match_band: str
    match_score: int
    company_name: Optional[str]
    company_number: Optional[str]
    company_status: Optional[str]
    postcode: Optional[str]
    post_town: Optional[str]
    sic_codes: List[str]
    careers_url: str
    live_vacancy_count: int = 0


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


class ShortlistService:
    """Ranks sponsors by role relevance, location, and match quality."""

    def __init__(self):
        pass

    def build_shortlist(
        self,
        role_codes: List[str],
        location: str = "",
        band: str = "",
        limit: int = 50
    ) -> List[ShortlistItem]:
        """
        Build a ranked shortlist of sponsors.
        
        Args:
            role_codes: SOC codes to match against
            location: Town/city/county filter
            band: Match band filter (clean/questionable/unmatched)
            limit: Max results
            
        Returns:
            List of ShortlistItem objects, ranked by relevance
        """
        # Best match band first, then employers whose first industry code fits the role. Inside a group
        # the order is a hash of name and town: not alphabetical, and the same on every reload, so
        # refreshing cannot walk a free visitor past the employer cap.
        sponsors = self._matching(role_codes, location, band).annotate(
            match_quality=Case(
                When(ch_match__band="clean", then=3),
                When(ch_match__band="questionable", then=2),
                When(ch_match__band="unmatched", then=1),
                default=0,
                output_field=IntegerField(),
            ),
            main_business=Case(
                When(ch_match__sic_codes__0__in=self._sic_codes(role_codes), then=1),
                default=0,
                output_field=IntegerField(),
            ),
            mixed=MD5(Concat("normalised_name", Upper("town"))),
        ).order_by("-match_quality", "-main_business", "mixed", "route")

        # The register has one row per route, so gather rows into one entry per employer.
        # shortcut: reads at most 20 rows per employer asked for, raise it if one ever holds more.
        employers = {}  # (name, town) -> (best-ranked row, routes)
        for sponsor in sponsors[: limit * 20]:
            key = (sponsor.normalised_name, sponsor.town.upper())
            if key not in employers:
                if len(employers) == limit:
                    break
                employers[key] = (sponsor, [])
            employers[key][1].append(sponsor.route)

        # Build shortlist items
        shortlist = []
        for sponsor, routes in employers.values():
            match = getattr(sponsor, "ch_match", None)  # no match row until the matching job has run
            item = ShortlistItem(
                sponsor_id=sponsor.id,
                organisation_name=sponsor.organisation_name,
                town=sponsor.town,
                county=sponsor.county,
                route=", ".join(dict.fromkeys(filter(None, routes))),
                match_band=match.band if match else "unmatched",
                match_score=match.match_score if match else 0,
                company_name=match.company_name if match else None,
                company_number=match.company_number if match else None,
                company_status=match.company_status if match else None,
                postcode=match.postcode if match else None,
                post_town=match.post_town if match else None,
                sic_codes=match.sic_codes if match else [],
                careers_url=self._get_careers_url(match) if match else "",
            )
            shortlist.append(item)

        return shortlist

    def count_employers(self, role_codes: List[str], location: str = "", band: str = "") -> int:
        """How many employers match: one per name and town, however many routes each holds."""
        rows = self._matching(role_codes, location, band)
        return rows.values("normalised_name", town_key=Upper("town")).distinct().count()

    def _matching(self, role_codes: List[str], location: str, band: str):
        """Register rows of the active version that pass the role, location and match-quality filters.

        Only A-rated Skilled Worker rows: the other routes and ratings are no use to a graduate.
        """
        sponsors = Sponsor.objects.select_related("ch_match").filter(
            ingest__status="active", route="Skilled Worker", type_rating__startswith="Worker (A"
        )

        soc_codes = []
        if role_codes:
            soc_codes = list(SocOccupation.objects.filter(code__in=role_codes).values_list("code", flat=True))
        if soc_codes:
            sponsors = self._filter_by_role(sponsors, soc_codes)

        location = location.strip()
        if location:
            sponsors = sponsors.filter(Q(town__icontains=location) | Q(county__icontains=location))

        if band:
            sponsors = sponsors.filter(ch_match__band=band)
        return sponsors

    def _filter_by_role(self, sponsors, soc_codes: List[str]):
        """Keep sponsors whose Companies House industry codes include one linked to these occupations.

        The register has no occupation data, so the link is data/soc/sic_map.csv (editorial, unreviewed).
        Sponsors with no Companies House match, or no industry code on it, drop out.
        """
        return sponsors.filter(ch_match__sic_codes__overlap=self._sic_codes(soc_codes))

    def _sic_codes(self, soc_codes: List[str]) -> List[str]:
        return list(SocSicMap.objects.filter(soc_id__in=soc_codes).values_list("sic_code", flat=True).distinct())

    def _get_careers_url(self, match: Optional[CompaniesHouseMatch]) -> str:
        """Generate careers page URL for a company."""
        if not match or not match.company_number:
            return ""
        # In production, this would query a careers URL database
        # For now, return a search link
        return f"https://www.google.com/search?q={match.company_name}+careers"


class EntitlementService:
    """Manages user entitlements and feature access."""

    # Keyed by Tier so they match what Entitlement.tier stores; ordered lowest to highest.
    # The old keys give the same features as the tier that replaced them, so old buyers lose nothing.
    _ENTRY = {"shortlist": True, "cv_pack": False, "rescans_days": 0}
    _DIRECTION = {"shortlist": True, "cv_pack": True, "rescans_days": 0}
    _CONVERSION = {"shortlist": True, "cv_pack": True, "rescans_days": 90}

    TIER_FEATURES = {
        Tier.FREE: {"shortlist": False, "cv_pack": False, "rescans_days": 0},
        Tier.SINGLE_SCAN: _ENTRY,
        Tier.ENTRY: _ENTRY,
        Tier.SCAN_CV_PACK: _DIRECTION,
        Tier.DIRECTION: _DIRECTION,
        Tier.ACCESS_90_DAY: _CONVERSION,
        Tier.CONVERSION: _CONVERSION,
    }

    # Only the current tiers are priced; nothing may go above 1999 (£19.99).
    TIER_PRICES = {
        Tier.FREE: 0,
        Tier.ENTRY: 999,        # £9.99 in pence
        Tier.DIRECTION: 1699,   # £16.99
        Tier.CONVERSION: 1999,  # £19.99
    }

    @classmethod
    def tier_for(cls, user) -> str:
        """The user's highest tier among their active entitlements; free if none or signed out."""
        if not user.is_authenticated:
            return Tier.FREE
        active =[e.tier for e in user.entitlements.all() if e.is_active()]
        return max(active, key=list(cls.TIER_FEATURES).index, default=Tier.FREE)

    @classmethod
    def get_features(cls, tier: str) -> dict:
        return cls.TIER_FEATURES.get(tier, cls.TIER_FEATURES["free"])

    @classmethod
    def get_price(cls, tier: str) -> int:
        return cls.TIER_PRICES.get(tier, 0)

    @classmethod
    def can_access(cls, tier: str, feature: str) -> bool:
        features = cls.get_features(tier)
        return features.get(feature, False)