"""Saved employers: add them, and find each one on the current register."""
from jobs.models import SavedEmployer
from sponsors.models import Sponsor
from sponsors.normalise import normalise_name

LIMIT = 200  # per student: enough for any job search, small enough that a script cannot fill the table


def save(user, name, town=""):
    """False when there is nothing to save or the list is full. Saving twice keeps one."""
    name, town = " ".join(name.split())[:500], " ".join(town.split())[:200].upper()
    key = normalise_name(name)[:500]
    if not key:
        return False
    mine = SavedEmployer.objects.filter(user=user)
    if mine.filter(normalised_name=key, town=town).exists():
        return True
    if mine.count() >= LIMIT:
        return False
    SavedEmployer.objects.get_or_create(user=user, normalised_name=key, town=town, defaults={"name": name})
    return True


def with_register(employers):
    """Set .sponsor on each: its row on the active register, or None."""
    employers = list(employers)
    rows = Sponsor.objects.filter(ingest__status="active",
                                  normalised_name__in={e.normalised_name for e in employers}).order_by("route", "pk")
    found = {}
    for row in rows:
        found.setdefault((row.normalised_name, row.town.upper()), row)
        found.setdefault((row.normalised_name, row.city.upper()), row)  # the town as the directory shows it
        found.setdefault((row.normalised_name, ""), row)  # added by hand with no town
    for employer in employers:
        employer.sponsor = found.get((employer.normalised_name, employer.town))
    return employers
