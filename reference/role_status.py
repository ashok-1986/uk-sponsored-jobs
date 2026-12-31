"""The one place that says what a student is told about sponsorship for a role."""
from django.db.models import Q

from reference.models import LaunchRole

NOT_CHECKED = LaunchRole.Sponsor.NOT_CHECKED
SHOWS_EMPLOYERS = frozenset({LaunchRole.Sponsor.SPONSORABLE, LaunchRole.Sponsor.SHORTAGE_LIST_ONLY})


def public_status(soc_code):
    """The researched status, but only once a person has reviewed the role. Every page uses this."""
    role = LaunchRole.objects.filter(Q(main_soc_id=soc_code) | Q(other_socs__contains=[soc_code])).first()
    if role is None or role.review_status != LaunchRole.Review.REVIEWED:
        return NOT_CHECKED
    return role.sponsor_status
