"""Three honest verdicts for an employer name: licensed, ambiguous or unconfirmed.

Not finding a name is weak evidence. The register lists the legal name of the licence holder: a
subsidiary may hire under its parent's licence, a brand name is not the registered name, and the
register lags new licences. So no verdict ever tells a student that an employer is ruled out.
"""
from dataclasses import dataclass, field

from django.db.models import Value
from django.db.models.functions import Replace

from sponsors.matching import GENERIC, find_employer
from sponsors.models import Sponsor, SponsorIngest
from sponsors.normalise import normalise_name

LICENSED, AMBIGUOUS, UNCONFIRMED = "licensed", "ambiguous", "unconfirmed"
MAX_BATCH = 20
MIN_KEY = 2    # one letter is not a search
SHORT_KEY = 3  # up to this length, the name must start the register name, not just appear inside it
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
        ratings = {r[2] for r in sw_rows}
        verdict.rating = ratings.pop() if len(ratings) == 1 else ""  # rows that disagree are shown, not guessed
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


def prefilter_key(query):
    """The stored-name text to look for: the query normalised like the register, minus trailing filler."""
    words = normalise_name(query).split()
    while len(words) > 1 and words[-1].casefold() in GENERIC:
        words.pop()
    return " ".join(words)


def search_key(query):
    return prefilter_key(query).replace(" ", "")


def candidate_rows(query):
    """Active register rows whose name, ignoring spaces, contains the query's key. The matcher then judges them.

    shortcut: whole-phrase match, so a weak candidate that shares only one word of a long query is not
    fetched; accents are not folded (the stored name drops them). No row cap, so a very common key reads
    many rows: time it on the real register and add a trigram index if it is slow.
    A short key matches only whole words at the start (spaces ignored), so "BT" skips "Obtain".
    """
    key = search_key(query)
    if len(key) < MIN_KEY:
        return []
    rows = Sponsor.objects.filter(ingest__status=SponsorIngest.Status.ACTIVE).annotate(
        compact=Replace("normalised_name", Value(" "), Value(""))
    )
    if len(key) > SHORT_KEY:
        rows = rows.filter(compact__icontains=key)
    else:
        # The full name too: dropping "Group" from "BT Group" must not lose a firm registered as "BTGroup".
        full = normalise_name(query).replace(" ", "")
        rows = rows.filter(normalised_name__regex="|".join("^" + " ?".join(k) + "( |$)" for k in {key, full}))
    return list(rows.values_list("organisation_name", "town", "type_rating", "route"))


def check_employer(query):
    return build_verdict(query, find_employer(query, candidate_rows(query)))
