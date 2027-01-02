"""Opt-in email alerts: the unsubscribe link and the "new sponsors in your cities" text."""
from django.conf import settings
from django.core import signing
from django.db.models import Q
from django.urls import reverse

from sponsors.models import Sponsor, SponsorIngest

SALT = "accounts.unsubscribe"
LISTED = 20


def active_ingest_id():
    return SponsorIngest.objects.filter(status="active").values_list("pk", flat=True).first()


def unsubscribe_link(user):
    # No expiry: a link in an old email must still stop the emails. It can do nothing else.
    return settings.SITE_URL + reverse("unsubscribe", args=[signing.dumps(user.pk, salt=SALT)])


def read_unsubscribe(token):
    try:
        return signing.loads(token, salt=SALT)
    except signing.BadSignature:
        return None


def new_sponsors(profile):
    """("Name, Town" for each new sponsor in the student's cities, the register version compared with)."""
    cities = [city.strip() for city in [profile.city, *profile.relocate_cities.split(",")] if city.strip()]
    active = active_ingest_id()
    if not cities or not active:
        return [], active
    kept = SponsorIngest.objects.filter(status="superseded").order_by("pk").values_list("pk", flat=True)
    # shortcut: register versions are pruned, so after a long gap this compares with the oldest one kept.
    before = profile.alerted_ingest_id if profile.alerted_ingest_id in [*kept, active] else kept.first()
    if before is None or before == active:
        return [], active
    here = Q()
    for city in cities:
        here |= Q(town__iexact=city) | Q(city__iexact=city)

    def rows(ingest):
        return {(name, town.upper()): f"{shown}, {town}" for name, town, shown in
                Sponsor.objects.filter(here, ingest_id=ingest)
                .values_list("normalised_name", "town", "organisation_name")}

    old, new = rows(before), rows(active)
    return sorted(text for key, text in new.items() if key not in old), active
