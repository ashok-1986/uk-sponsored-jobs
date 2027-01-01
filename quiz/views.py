"""The work-style quiz, for signed-in students, behind QUIZ_ENABLED.

Answers live in the session only while the quiz is being taken. The profile keeps six scores and a date.
"""
from functools import wraps

from django.conf import settings
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts.models import Profile
from quiz import copy, scoring
from quiz.items import items
from reference.models import LaunchRole
from reference.role_status import SHOWS_EMPLOYERS, public_status

ANSWERS_KEY = "quiz_answers"
CHOICES = (("2", "Like"), ("1", "Not sure"), ("0", "Dislike"))


def flagged(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not settings.QUIZ_ENABLED:
            raise Http404
        return view(request, *args, **kwargs)

    return wrapper


def saved(user):
    """The student's own profile, if it holds a result. No ids in URLs, so nobody can ask for another's."""
    return Profile.objects.filter(user=user, interest_scores__isnull=False).first()


@flagged
@require_GET
def start(request):
    return render(request, "quiz/start.html", {"total": len(items()), "has_result": saved(request.user) is not None})


@flagged
@require_http_methods(["GET", "POST"])
def question(request, number):
    questions = items()
    if not 1 <= number <= len(questions):
        raise Http404
    item = questions[number - 1]
    answers = request.session.get(ANSWERS_KEY, {})
    if request.method == "POST":
        value = request.POST.get("answer")
        if value not in dict(CHOICES):
            return HttpResponseBadRequest("Choose an answer.")
        answers = {**answers, item["id"]: int(value)}
        if number < len(questions):
            request.session[ANSWERS_KEY] = answers
            return redirect("quiz:question", number + 1)
        return finish(request, answers)
    return render(request, "quiz/question.html", {
        "item": item,
        "number": number,
        "previous": number - 1,
        "total": len(questions),
        "choices": CHOICES,
        "chosen": str(answers.get(item["id"], "")),
    })


def finish(request, answers):
    request.session.pop(ANSWERS_KEY, None)
    if not scoring.enough(answers):
        return render(request, "quiz/result.html", {"no_result": True, "numerology_enabled": settings.NUMEROLOGY_ENABLED})
    result = {"interest_scores": scoring.type_scores(answers, items()), "interest_taken_at": timezone.now()}
    Profile.objects.update_or_create(  # an account made outside registration has no profile yet
        user=request.user, defaults=result, create_defaults={**result, "mode": Profile.Mode.FULL_TIME}
    )
    return redirect("quiz:result")


@flagged
@require_GET
def result(request):
    profile = saved(request.user)
    if profile is None:
        return redirect("quiz:start")
    scores = profile.interest_scores
    top_type = scoring.top_types(scores)[0]
    roles = [
        {"slug": role.slug, "interest_weights": role.interest_weights, "role": role}
        for role in LaunchRole.objects.all()
    ]
    ranked = scoring.top_roles(scores, roles, count=len(roles))
    for card in ranked:
        role = card["role"]
        card["status"] = public_status(role.main_soc_id)
        card["shows"] = card["status"] in SHOWS_EMPLOYERS
        card["fit"] = scoring.fit(scores, role.interest_weights)
        card["why"] = copy.why(top_type, role.slug, role.interest_weights)
    cards = ranked[:3]
    full_time = profile.mode != Profile.Mode.PART_TIME
    closest = []
    if full_time and not any(card["shows"] for card in cards):
        near = {code for card in cards for code in card["role"].nearest_sponsorable}
        # Reviewed and sponsorable only: the named near ones first, then by score (the sort keeps that order).
        closest = sorted(
            (card for card in ranked if card["shows"]),
            key=lambda card: not near.intersection([card["role"].main_soc_id, *card["role"].other_socs]),
        )[:3]
    return render(request, "quiz/result.html", {
        "cards": cards, "closest": closest, "full_time": full_time, "taken_at": profile.interest_taken_at, "numerology_enabled": settings.NUMEROLOGY_ENABLED,
    })


@require_POST
def delete(request):
    """Not behind the flag: turning the quiz off must not strand a student's saved result."""
    request.session.pop(ANSWERS_KEY, None)
    Profile.objects.filter(user=request.user).update(interest_scores=None, interest_taken_at=None)
    return redirect("quiz:start" if settings.QUIZ_ENABLED else "account")
