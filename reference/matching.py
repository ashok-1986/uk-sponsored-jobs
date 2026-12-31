"""Match what a student types against the degree and skill maps. Plain text rules: same input, same rows."""
import csv
import re
from functools import lru_cache

from django.conf import settings

# Dropped as whole words before comparing.
FILLER = frozenset("bsc msc ba ma mba beng meng hons degree in of and with".split())
# Too broad to link two subjects on their own: "Food Science" is not Computer Science.
GENERIC = frozenset({"science", "sciences", "studies", "engineering", "management"})


def normalise(text):
    """Lower case, no punctuation or filler words. "+" and "#" stay, so C++ and C# stay themselves."""
    words = re.findall(r"[a-z0-9+#]+", re.sub(r"[.'’]", "", text.lower()))
    return " ".join(word for word in words if word not in FILLER)


@lru_cache
def aliases(filename):
    with (settings.BASE_DIR / "data" / "soc" / filename).open(newline="", encoding="utf-8-sig") as f:
        return {normalise(row["alias"]): normalise(row["canonical"]) for row in csv.DictReader(f)}


def _within(part, whole):
    return f" {part} " in f" {whole} "


def _main_words(text):
    return {word for word in text.split() if len(word) >= 4 and word not in GENERIC}


def match_degree(typed, rows):
    """Rows whose subject holds, or is held by, the typed degree. A shared main word is the fallback."""
    wanted = normalise(typed)
    if not wanted:  # only filler words: "MSc" must not match every row
        return []
    wanted = {wanted, aliases("degree_aliases.csv").get(wanted, wanted)}
    keyed = [(row, normalise(row.degree_subject)) for row in rows]
    found = [row for row, key in keyed if any(_within(w, key) or _within(key, w) for w in wanted)]
    # A broad row ("Management") inside a longer subject counts only beside a narrower match that is not
    # the subject itself: "Business Management" keeps it, "Project Management" and "Hotel Management" do not.
    broad = {key for _, key in keyed if key not in wanted and set(key.split()) <= GENERIC}
    narrower = [row for row, key in keyed if row in found and key not in broad]
    if not narrower or any(key in wanted for _, key in keyed):
        found = narrower
    if found:
        return found
    words = set().union(*(_main_words(w) for w in wanted))
    return [row for row, key in keyed if words & _main_words(key)]


def match_skill(typed, rows):
    """Rows whose skill holds the typed skill, as whole words."""
    wanted = normalise(typed)
    if not wanted:
        return []
    wanted = aliases("skill_aliases.csv").get(wanted, wanted)
    return [row for row in rows if _within(wanted, normalise(row.skill))]
