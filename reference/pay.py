"""The salary a Skilled Worker visa needs, from the loaded gov.uk figures. No figure is written in code."""
from django.conf import settings

from reference.models import GoingRate, SalaryThreshold


def minimums(codes):
    """{code: {"going", "usual", "new", "source_url", "checked_on"}} for codes with a single going rate."""
    if not settings.PAY_CHECK_ENABLED:
        return {}
    floors = dict(SalaryThreshold.objects.values_list("key", "amount"))
    if not {"general", "new_entrant"} <= floors.keys():
        return {}
    return {rate.soc_code: {
        "going": rate.general_rate,
        "usual": max(rate.general_rate, floors["general"]),
        "new": max(rate.new_entrant_rate, floors["new_entrant"]),
        "source_url": rate.source_url,
        "checked_on": rate.checked_on,
    } for rate in GoingRate.objects.filter(soc_code__in=codes)}
