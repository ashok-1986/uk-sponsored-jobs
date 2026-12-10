"""Part-time search links for students. Outbound only: nothing is scraped, stored or ranked here."""
import re
from urllib.parse import urlencode

# The roles pilot students ask for most; the page offers one search per role.
ROLES = (
    "Administrator",
    "Business analyst",
    "Data analyst",
    "Customer service executive",
    "HR assistant",
    "Project engineer",
    "Project coordinator",
)


def clean_town(raw):
    """A short, single-spaced town, or "" when nothing searchable was typed."""
    town = " ".join(raw.split())[:60]
    return town if re.search(r"[A-Za-z0-9]", town) else ""


def reed_url(role, town=""):
    # Same shape as Reed's own part-time links; hideTrainingJobs drops pay-for-training adverts.
    slug = lambda text: re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")  # shortcut: ASCII slug, non-ASCII letters are dropped
    path = f"part-time-{slug(role)}-jobs" + (f"-in-{slug(town)}" if town else "")
    query = {"keywords": role.lower(), "partTime": "true", "hideTrainingJobs": "true"}
    if town:
        query["locationName"] = town
    return f"https://www.reed.co.uk/jobs/{path}?{urlencode(query)}"


def indeed_url(role, town=""):
    query = {"q": role.lower(), "sc": "0kf:jt(parttime);"}  # Indeed's job-type filter
    if town:
        query["l"] = town
    return f"https://uk.indeed.com/jobs?{urlencode(query)}"


def searches(town=""):
    return [{"role": role, "reed": reed_url(role, town), "indeed": indeed_url(role, town)} for role in ROLES]
