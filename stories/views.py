"""Views for stories, notes and editorial content."""
from django.contrib.auth.decorators import login_not_required
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse_lazy
from django.views.decorators.http import require_GET


# A note either has its own body or links to the page that already covers its subject.
# Nothing is listed until it is written. "Why a licence is not a job offer" waits for the
# solicitor-reviewed legal copy (BLOCKED.md); its card promised a legal explanation.
STORIES = [
    {
        "url": reverse_lazy("free_tools:register_plain"),
        "link_label": "Read the guide",
        "meta": "2026-12-04",
        "title": "What the register actually says",
        "copy": "A short explanation of the columns and what they do not mean.",
        "thumb": "/static/images/thumb-register.svg",
        "thumb_alt": "Register columns and what they mean",
    },
    {
        "url": "/stories/how-the-names-were-matched/",
        "link_label": "Read the guide",
        "meta": "2026-12-05",
        "title": "How the names were matched",
        "copy": "The bands, the thresholds and what a questionable match means.",
        "thumb": "/static/images/thumb-matching.svg",
        "thumb_alt": "Name matching process and thresholds",
        # Thresholds and the tie rule are CLEAN_MIN, QUESTIONABLE_MIN and decide() in sponsors/companies_house.py.
        "body": [
            "The register lists organisation names, not company numbers. We match each name to a company in the "
            "Companies House data and give the match a band: clean, questionable or unmatched.",
            "Names are compared after we normalise them, and each comparison scores out of 100. A clean match "
            "scores 90 or more with a single best company; when two companies tie, the town on the register can "
            "settle it. A questionable match scores from 70 to 89, or ties at 90 or more where the town cannot "
            "settle it. Anything lower, or a name with no candidate at all, is unmatched.",
            "What this means for you: when you see a sponsor on the portal, you also see how well we could verify "
            "the name. A clean match gives confidence the employer exists as a legal entity. A questionable match "
            "means you should verify independently. An unmatched entry means the name on the register does not "
            "correspond to any company we could find.",
        ],
    },
]


@login_not_required
@require_GET
def stories_index(request):
    """The collection index. No index card: it would link to this same page."""
    return render(request, "stories/index.html", {"stories": STORIES})


@login_not_required
@require_GET
def story_detail(request, slug):
    """A note with its own body. Any other slug is a 404, not some other note."""
    story_map = {s["url"].split("/")[-2]: s for s in STORIES if "body" in s}
    story = story_map.get(slug)
    if story is None:
        raise Http404("No such note")
    context = {"story": story}
    return render(request, "stories/detail.html", context)
