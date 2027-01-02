"""Term-time hours, as the student entered them. Nothing here tracks real work."""
from django.conf import settings

# Immigration Rules, Appendix Student, checked 2 January 2027: hours a week in term time.
CAPS = {"degree": 20, "below_degree": 10}


def hours_cell(profile):
    """A stat-strip cell, or None when switched off or not entered."""
    cap = CAPS.get(profile.course_level) if profile else None
    if not settings.HOURS_TRACKER_ENABLED or cap is None or profile.term_hours_per_week is None:
        return None
    over = " That is over your limit." if profile.term_hours_per_week > cap else ""
    return ("Term-time hours a week", f"{profile.term_hours_per_week} / {cap}", "You entered this." + over)
