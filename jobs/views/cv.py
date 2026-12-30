"""CV Pack."""
import logging
from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.http import require_http_methods
from billing.tiers import EntitlementService
from jobs.cv_services import CVParser, JDParser, CVMatcher


logger = logging.getLogger(__name__)
MAX_CV_BYTES = 5 * 1024 * 1024


@login_required
@require_http_methods(["GET", "POST"])
def cv_pack(request):
    """CV Pack: upload CV + JD → match score, missing skills, tailored draft."""
    tier = EntitlementService.tier_for(request.user)
    if not EntitlementService.can_access(tier, "cv_pack"):
        # Direction (which includes the CV Pack) cannot be bought yet, and Entry does not include it.
        return render(request, "jobs/cv_pack.html", {"coming_soon": True})

    if request.method == "POST":
        cv_file = request.FILES.get("cv_file")
        job_description = request.POST.get("job_description", "").strip()

        if cv_file and job_description:
            if cv_file.size > MAX_CV_BYTES:
                return render(request, "jobs/cv_pack.html", {
                    "error": "That file is over 5 MB. Please upload a smaller CV.",
                }, status=400)
            try:
                cv_text = CVParser.parse(cv_file.read(), cv_file.name)
            except Exception as e:  # any parser failure on an untrusted file is the user's file, not a server error
                logger.info("CV upload rejected: %s", type(e).__name__)
                return render(request, "jobs/cv_pack.html", {
                    "error": "We couldn't read that file. Upload your CV as a PDF, DOCX or plain-text file.",
                }, status=400)

            # Parse JD
            jd = JDParser.parse(job_description)

            # Match CV against JD
            matcher = CVMatcher()
            result = matcher.match(cv_text, jd)

            context = {
                "match_score": result.match_score,
                "missing_skills": result.missing_skills,
                "matched_skills": result.matched_skills,
                "matched_required": result.matched_required,
                "missing_required": result.missing_required,
                "matched_preferred": result.matched_preferred,
                "missing_preferred": result.missing_preferred,
                "tailored_cv_draft": result.tailored_cv_draft,
                "job_description": job_description,
            }
            return render(request, "jobs/cv_pack_result.html", context)

    return render(request, "jobs/cv_pack.html")
