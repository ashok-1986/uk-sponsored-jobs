"""The city list students pick from: the sponsor search filter and the profile form."""
from django.db.models import Count

from sponsors.models import Sponsor

CITY_MIN_SPONSORS = 5
MAX_CITIES = 80


def city_options():
    """Cities with enough sponsors to be worth a filter, busiest first."""
    rows = (Sponsor.objects.filter(ingest__status="active").exclude(city="").values("city")
            .annotate(n=Count("normalised_name", distinct=True)).filter(n__gte=CITY_MIN_SPONSORS)
            .order_by("-n", "city")[:MAX_CITIES])
    return [row["city"] for row in rows]
