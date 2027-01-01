"""CV Pack."""
import logging
from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.http import require_http_methods
from accounts.security import over_limit, used
from billing.tiers import EntitlementService
from jobs import llm
from jobs.cv_services import CVParser, JDParser, CVMatcher


logger = logging.getLogger(__name__)
MAX_CV_BYTES = 5 * 1024 * 1024
CHECKS_PER_DAY = 15  # per student: an abuse guard on the paid AI calls
DAY = 86400


def form_page(request, status=200, **context):
    left = CHECKS_PER_DAY - used("cv:user", str(request.user.pk), DAY)
    context.update(ai_on=llm.ai_on(), checks_left=max(0, left), checks_per_day=CHECKS_PER_DAY)
    return render(request, "jobs/cv_pack.html", context, status=status)


def add_ai_tips(cv_text, job_description, jd, result):
    """The keyword result, improved by the AI when it answers. It stands on its own when it does not."""
    try:
        tips = llm.tips(cv_text, job_description)
    except Exception as e:  # provider down, slow or talking nonsense: never a server error
        logger.warning("AI tips failed: %s", type(e).__name__)  # the type only, never the CV
        return result, {"ai_failed": True}
    known = {skill.lower() for skill in jd.required_skills + jd.preferred_skills}
    jd.required_skills += [skill for skill in tips["job_skills"] if skill.lower() not in known]
    result = CVMatcher().match(cv_text, jd, [s for s in tips["job_skills"] if llm.mentions(s, cv_text)])
    if llm.invented(tips["draft"], cv_text, tips["job_skills"]) or not tips["draft"]:
        return result, {"ai_reasons": tips["missing"], "draft_removed": True}
    result.tailored_cv_draft = tips["draft"]
    return result, {"ai_reasons": tips["missing"], "ai_draft": True}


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
                return form_page(request, 400, error="That file is over 5 MB. Please upload a smaller CV.")
            try:
                cv_text = CVParser.parse(cv_file.read(), cv_file.name)
            except Exception as e:  # any parser failure on an untrusted file is the user's file, not a server error
                logger.info("CV upload rejected: %s", type(e).__name__)
                return form_page(request, 400, error="We couldn't read that file. Upload your CV as a PDF, DOCX or plain-text file.")

            if over_limit(("cv:user", str(request.user.pk), CHECKS_PER_DAY, DAY)):
                return form_page(request, 429, error="You have used all your CV checks for today. Please come back tomorrow.")

            # Parse JD
            jd = JDParser.parse(job_description)

            # Match CV against JD
            matcher = CVMatcher()
            result = matcher.match(cv_text, jd)
            ai = {}
            if llm.ai_on():
                result, ai = add_ai_tips(cv_text, job_description, jd, result)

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
                "ai_on": llm.ai_on(),
                "checks_left": max(0, CHECKS_PER_DAY - used("cv:user", str(request.user.pk), DAY)),
                **ai,
            }
            return render(request, "jobs/cv_pack_result.html", context)

    return form_page(request)
