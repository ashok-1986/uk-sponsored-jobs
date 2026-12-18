"""Three honest verdicts for an employer name: licensed, ambiguous or unconfirmed.

Not finding a name is weak evidence. The register lists the legal name of the licence holder: a
subsidiary may hire under its parent's licence, a brand name is not the registered name, and the
register lags new licences. So no verdict ever tells a student that an employer is ruled out.
"""
from dataclasses import dataclass, field

from django.db.models import F, Value
from django.db.models.functions import Replace

from sponsors.matching import clean_words, find_employer
from sponsors.models import Sponsor, SponsorIngest

LICENSED, AMBIGUOUS, UNCONFIRMED = "licensed", "ambiguous", "unconfirmed"
MAX_BATCH = 20
SKILLED_WORKER = "skilled worker"
_KINDS = {"match": LICENSED, "ambiguous": AMBIGUOUS, "none": UNCONFIRMED}


@dataclass
class Verdict:
    query: str
    kind: str
    organisations: list = field(default_factory=list)  # matching.Organisation, the licence holder(s)
    total: int = 0
    weak: list = field(default_factory=list)  # similar names to read: never the answer
    skilled_worker: bool = False
    rating: str = ""  # as the register publishes it, for the Skilled Worker row


def build_verdict(query, result):
    verdict = Verdict(query, _KINDS[result.status], result.organisations, result.total, result.weak)
    if verdict.kind == LICENSED:
        sw_rows = [r for org in result.organisations for r in org.rows if r[3].strip().casefold() == SKILLED_WORKER]
        verdict.skilled_worker = bool(sw_rows)
        verdict.rating = sw_rows[0][2] if sw_rows else ""
    return verdict


def batch_summary(verdicts):
    kinds = [v.kind for v in verdicts]
    return {
        "total": len(verdicts),
        "licensed": kinds.count(LICENSED),
        "skilled_worker": sum(v.skilled_worker for v in verdicts),
        "ambiguous": kinds.count(AMBIGUOUS),
        "unconfirmed": kinds.count(UNCONFIRMED),
    }


def register_date():
    version = SponsorIngest.objects.filter(status=SponsorIngest.Status.ACTIVE).first()
    return version.published_on if version else None


def candidate_rows(query):
    """Active register rows whose name starts like the query once spaces and punctuation are ignored.

    shortcut: a 3-letter prefix keeps accents and odd punctuation from hiding a row, at the cost of
    handing the matcher a few thousand rows. Add a trigram index if this gets slow.
    """
    words = clean_words(query)
    if not words:
        return []
    compact = F("organisation_name")
    for char in (" ", "'", "’", ".", "-"):
        compact = Replace(compact, Value(char), Value(""))
    rows = Sponsor.objects.filter(ingest__status=SponsorIngest.Status.ACTIVE).annotate(compact=compact)
    return list(rows.filter(compact__icontains="".join(words)[:3]).values_list(
        "organisation_name", "town", "type_rating", "route"
    ))


def check_employer(query):
    return build_verdict(query, find_employer(query, candidate_rows(query)))
