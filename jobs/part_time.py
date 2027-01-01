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


def nhs_url(role, town=""):
    # NHS Jobs' own search URL. workingPattern=part-time was checked on 16 Dec 2026; distance only applies with a location.
    query = {"keyword": role.lower(), "workingPattern": "part-time"}
    if town:
        query["location"] = town
        query["distance"] = "20"
    return f"https://www.jobs.nhs.uk/candidate/search/results?{urlencode(query)}"


def searches(town="", roles=ROLES):
    return [{"role": role, "nhs": nhs_url(role, town)} for role in roles]
