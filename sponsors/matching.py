"""Strict matching of an employer name against register rows.

Identity is decided by the distinctive words only. Generic filler (group, holdings, services...)
may differ, but one extra distinctive word makes a different company: "Epic" is not "Epic Games".
A weak match is only ever a candidate to read, never an answer.

This is separate from sponsors/normalise.py on purpose: that function builds the stored
normalised_name that the Companies House match depends on, and must not change under it.
"""
import re
import unicodedata
from dataclasses import dataclass, field

CANDIDATE_CAP = 25

LEGAL_ENDINGS = {
    "ltd", "limited", "plc", "llp", "lp", "llc", "inc", "corp", "corporation", "co", "uk",
    "cic", "cyf", "cyfyngedig",
}
# Corporate-structure words only. Words like "systems", "capital" or "digital" can name a different company
# ("Apex" is not "Apex Systems"), so they are not here. Unreviewed: the owner should check this list.
GENERIC = {"group", "holdings", "holding"}
JOINERS = {"and"}

_BRACKETS = re.compile(r"\([^)]*\)|\[[^\]]*\]")
_TRADING_AS = re.compile(r"\s(?:t/as?|trading as)\b.*$")
_APOSTROPHES = re.compile(r"['’`]")
_NOT_ALNUM = re.compile(r"[^a-z0-9]+")


def clean_words(name):
    """Words of a name with case, accents, punctuation, brackets, trading text, joiners and endings removed."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    text = _TRADING_AS.sub("", _BRACKETS.sub(" ", text))
    text = text.replace("&", " and ").replace("+", " and ")
    words = [w for w in _NOT_ALNUM.sub(" ", _APOSTROPHES.sub("", text)).split() if w not in JOINERS]
    if words[:1] == ["the"]:
        words = words[1:]
    while words and words[-1] in LEGAL_ENDINGS:
        words.pop()
    return words


def _distinctive(words):
    """Drop generic filler from the END only. "Capital One" and "Digital Ocean" keep their first word."""
    end = len(words)
    while end > 1 and words[end - 1] in GENERIC:
        end -= 1
    return words[:end]


def _same_spacing(a, b):
    """True when two word lists differ only by where the spaces fall: "go daddy" and "godaddy", not "a bc" and "ab c"."""
    if not a or not b:
        return not a and not b
    if a[0] == b[0] and _same_spacing(a[1:], b[1:]):
        return True
    return any("".join(a[:k]) == b[0] and _same_spacing(a[k:], b[1:]) for k in range(2, len(a) + 1)) or any(
        "".join(b[:k]) == a[0] and _same_spacing(a[1:], b[k:]) for k in range(2, len(b) + 1)
    )


def match_level(query, register_name):
    """"exact", "strong", "weak" or None. Spacing is ignored, so "Go Daddy" equals "GoDaddy"."""
    q, r = clean_words(query), clean_words(register_name)
    if not q or not r:
        return None
    if _same_spacing(q, r):
        return "exact"
    qd, rd = _distinctive(q), _distinctive(r)
    if _same_spacing(qd, rd):
        return "strong"
    if set(qd) & set(rd):
        return "weak"
    return None


@dataclass
class Organisation:
    name: str
    rows: list = field(default_factory=list)  # (organisation_name, town, type_rating, route)


@dataclass
class Result:
    status: str  # "match", "ambiguous" or "none"
    level: str = ""  # "exact" or "strong" when something matched
    organisations: list = field(default_factory=list)
    total: int = 0  # organisations that matched, before the cap
    weak: list = field(default_factory=list)  # candidates to read, never an answer
    weak_total: int = 0


def find_employer(query, rows):
    """Match a typed employer name to register rows. One firm has many rows, so they are grouped by name.

    shortcut: scans every row it is given; filter rows in SQL before calling this on the full register.
    """
    orgs = {}
    for row in rows:
        orgs.setdefault(row[0].strip().casefold(), Organisation(row[0])).rows.append(row)

    tiers = {"exact": [], "strong": [], "weak": []}
    for org in orgs.values():
        level = match_level(query, org.name)
        if level:
            tiers[level].append(org)

    weak = tiers["weak"]
    for level in ("exact", "strong"):  # the closest tier decides; a looser tier never overrules it
        found = tiers[level]
        if found:
            status = "match" if len(found) == 1 else "ambiguous"
            return Result(status, level, found[:CANDIDATE_CAP], len(found), weak[:CANDIDATE_CAP], len(weak))
    return Result("none", "", [], 0, weak[:CANDIDATE_CAP], len(weak))
