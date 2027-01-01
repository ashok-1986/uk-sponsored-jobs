"""The one feedback question on the shortlist and the pricing page."""
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from accounts.models import Feedback

BACK = {"shortlist": "jobs:shortlist", "pricing": "pricing"}
THANKS = "feedback_thanks"


def card(request, page, question):
    """Context for includes/feedback.html: the question, a thank-you right after answering, or nothing."""
    if not request.user.is_authenticated:
        return None
    if request.session.pop(THANKS, None) == page:
        return {"thanks": True}
    if Feedback.objects.filter(user=request.user, page=page).exists():
        return None
    return {"page": page, "question": question, "choices": Feedback.ANSWERS[page], "text_box": page == "shortlist"}


@require_POST
def give(request, page):
    if page not in Feedback.ANSWERS:
        raise Http404
    answer = request.POST.get("answer", "")
    if answer not in dict(Feedback.ANSWERS[page]):
        return HttpResponseBadRequest()
    text = " ".join(request.POST.get("text", "").split())[:200]
    Feedback.objects.update_or_create(user=request.user, page=page, defaults={"answer": answer, "text": text})
    request.session[THANKS] = page
    return redirect(BACK[page])
