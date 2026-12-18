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
# Words that describe a kind of business, not which business. Unreviewed: the owner should check this list.
# "digital", "industries" and "software" are here so that "Siemens" matches "Siemens Digital Industries Software".
GENERIC = {
    "group", "holdings", "holding", "services", "service", "solutions", "technologies", "technology",
    "consulting", "consultancy", "capital", "international", "industries", "industry", "digital",
    "software", "global", "systems",
}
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


def match_level(query, register_name):
    """"exact", "strong", "weak" or None. Spacing is ignored, so "Go Daddy" equals "GoDaddy"."""
    q, r = clean_words(query), clean_words(register_name)
    if not q or not r:
        return None
    if "".join(q) == "".join(r):
        return "exact"
    qd, rd = _distinctive(q), _distinctive(r)
    if "".join(qd) == "".join(rd):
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
