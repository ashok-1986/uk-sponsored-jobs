"""Ranks sponsors for the shortlist."""
from dataclasses import dataclass
from typing import List, Optional
from django.db.models import Q, Case, When, IntegerField
from django.db.models.functions import MD5, Concat, Upper
from reference.models import SocOccupation, SocSicMap
from sponsors.models import CompaniesHouseMatch, Sponsor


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
