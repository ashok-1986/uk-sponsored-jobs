from django.conf import settings
from django.contrib.auth import login, logout, views as auth_views
from django.contrib.auth.decorators import login_not_required, login_required
from django.core import signing
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.http import Http404, HttpResponseBadRequest, JsonResponse
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from billing.models import Entitlement
from billing.tiers import Tier
from accounts.emails import VERIFY_MAX_AGE, VERIFY_SALT, VERIFY_SESSION_KEY, send_already_registered, send_verification
from accounts.forms import HoursForm, LoginForm, NewPasswordForm, ProfileForm, RegisterForm, ResetForm
from accounts.alerts import active_ingest_id, read_unsubscribe
from accounts.hours import hours_cell
from jobs.saved import with_register
from accounts.models import Profile, User
from accounts.security import audit, client_ip, over_limit, private_hash, rate_limited
from free_tools.views import SOON_DAYS, days_until
from reference.models import SocOccupation

HOUR, QUARTER_HOUR = 60 * 60, 15 * 60  # rate-limit windows, PLAN.md A6


def message(request, heading, *paragraphs, eyebrow="One more step", action=None, status=200):
    context = {"eyebrow": eyebrow, "heading": heading, "paragraphs": paragraphs, "action": action}
    return render(request, "accounts/message.html", context, status=status)


@login_not_required
@require_http_methods(["GET", "POST"])
def register(request):
    # An invite link fills the field in. The code is only checked on submit, under the rate limit, so opening
    # links cannot be used to guess it. The form posts to the bare path, keeping the code out of later addresses.
    invite = request.GET.get("invite", "")[:64]
    form = RegisterForm(request.POST if request.method == "POST" else None, initial={"invite_code": invite})
    if request.method == "POST":
        if over_limit(("register:ip", client_ip(request), 5, HOUR)):
            return rate_limited(request)
        if form.is_valid():
            email, password, mode = (form.cleaned_data[key] for key in ("email", "password", "mode"))
            existing = User.objects.filter(email=email).first()
            sent = True
            sign_in_for = 0  # 0 means the link will not sign this browser in
            if existing is None:
                try:
                    with transaction.atomic():
                        user = User.objects.create_user(email, password)
                        Profile.objects.create(user=user, mode=mode)
                        if settings.INVITE_CODE and settings.BETA_GRANTS:  # the form has checked the code
                            Entitlement.objects.create(user=user, tier=Tier.CONVERSION, source=Entitlement.Source.BETA)
                    sent = send_verification(request, user)
                    sign_in_for = user.pk
                    audit(request, "register", user=user)
                except IntegrityError:  # same email registered a moment ago
                    existing = User.objects.get(email=email)
            if existing is not None:
                matches = existing.check_password(password)  # one password hash either way, so timing reveals nothing
                if existing.email_verified_at is None:  # never confirmed: a new link helps, "you already have an account" does not
                    sent = send_verification(request, existing)
                    if matches:  # a different password means someone else set this account up: no automatic sign-in
                        sign_in_for = existing.pk
                else:
                    sent = send_already_registered(request, email)
                audit(request, "register_existing", user=existing)
            request.session[VERIFY_SESSION_KEY] = sign_in_for  # always written, so the response never shows which case it was
            if not sent:  # same page for new and taken addresses, so it reveals nothing
                return message(
                    request, "We could not send the email",
                    "Wait a few minutes, then log in. If your email still needs confirming, we will send the link again.",
                    action=(reverse("login"), "Log in"),
                )
            return redirect("check_email")
    return render(request, "accounts/form.html", {
        "form": form,
        "eyebrow": "Get started",
        "heading": "Create your free account",
        "intro": "Takes 2 minutes. No card needed. We email you a link to confirm.",
        "submit": "Create free account",
        "post_to": request.path,
        "links": [(reverse("login"), "Already have an account? Log in")],
    })


@login_not_required
@require_GET
def check_email(request):
    return message(
        request, "Check your email",
        "We have sent an email to that address with what to do next.",
        "The confirmation link works for 24 hours.",
        "Log in and we will send the link again if it does not arrive.",
    )


@login_not_required
@require_GET
def verify_email(request, token):
    try:
        data = signing.loads(token, salt=VERIFY_SALT, max_age=VERIFY_MAX_AGE)
        user = User.objects.get(pk=data["user"])
        valid = private_hash(user.email) == data["email"]  # a link dies if the address changes
    except (signing.BadSignature, User.DoesNotExist, KeyError, TypeError):
        valid = False
    if not valid:
        return message(
            request, "This link has expired or is not valid",
            "Log in and we will send you a new confirmation link.",
            action=(reverse("login"), "Log in"), status=400,
        )
    if user.email_verified_at is None:
        user.email_verified_at = timezone.now()
        user.save(update_fields=["email_verified_at"])
        audit(request, "email_verified", user=user)
        # Sign in only the browser that asked for this link. Anyone can register someone else's address
        # with a password of their own, so a link opened elsewhere must not drop a person into that account.
        if request.session.pop(VERIFY_SESSION_KEY, None) == user.pk:
            login(request, user)
            return redirect("account")
    return message(request, "Email confirmed", "You can now log in.", action=(reverse("login"), "Log in"))


def own_profile(user):
    # Always the signed-in user's own record; no ids in URLs. Accounts made outside registration have none yet.
    return Profile.objects.get_or_create(user=user, defaults={"mode": Profile.Mode.FULL_TIME})[0]


@login_required
@require_http_methods(["GET", "POST"])
def profile(request):
    details = own_profile(request.user)
    form = ProfileForm(request.POST if request.method == "POST" else None, instance=details)
    if request.method == "POST" and form.is_valid():
        if "alert_new_sponsors" in form.changed_data and form.cleaned_data["alert_new_sponsors"]:
            details.alerted_ingest_id = active_ingest_id()  # the first email covers only what is added from now
        form.save()
        return redirect("account")
    part_time = details.mode == Profile.Mode.PART_TIME
    return render(request, "accounts/profile.html", {
        "form": form, "mode_label": details.get_mode_display(),
        "switch_to": Profile.Mode.FULL_TIME if part_time else Profile.Mode.PART_TIME,
        "extras_on": settings.PROFILE_EXTRAS_ENABLED, "alerts_on": settings.ALERTS_ENABLED,
    })


@login_not_required
@require_http_methods(["GET", "POST"])
def unsubscribe(request, token):
    """From the link in an alert email. Works signed out. Only the button changes anything: scanners open links."""
    pk = read_unsubscribe(token)
    if pk is None:
        raise Http404
    done = request.method == "POST"
    if done:
        Profile.objects.filter(user_id=pk).update(alert_new_sponsors=False, alert_threshold=False)
    return render(request, "accounts/unsubscribe.html", {"done": done})


@login_required
@require_GET
def account(request):
    profile = own_profile(request.user)
    visa_end = profile.visa_end_date

    part_time = profile.mode == Profile.Mode.PART_TIME
    if part_time:
        next_step = (reverse("jobs:part_time"), "See part-time roles")
    elif profile.role_codes:
        next_step = (reverse("jobs:shortlist"), "See your shortlist")
    else:
        next_step = (reverse("jobs:role_discover"), "Find your roles")
    days_left = days_until(visa_end) if visa_end else None
    # Completeness in words, never a percentage: the four details our searches use.
    filled = sum(bool(value) for value in (profile.degree, profile.skills, profile.city, profile.experience))
    completeness = "Complete" if filled == 4 else "Started" if filled else "Not started"
    mine = request.user.saved_employers.all()
    saved_on = settings.SAVED_EMPLOYERS_ENABLED
    # Only what the student's own data shows needs doing. No scores, no invented urgency.
    actions = []
    if settings.NEXT_ACTIONS_ENABLED:
        if completeness != "Complete":
            actions.append((reverse("profile"), "Finish your profile"))
        if days_left is not None and 0 <= days_left < 90:
            actions.append((reverse("free_tools:visa_runway"),
                            f"Your visa has {days_left} days left. Check your dates"))
        waiting = mine.filter(status="to_approach").count() if saved_on else 0
        if waiting:
            actions.append((reverse("jobs:shortlist"),
                            f"Saved employers you have not approached yet: {waiting}"))
    return render(request, "accounts/account.html", {
        "actions_on": settings.NEXT_ACTIONS_ENABLED,
        "actions": actions,
        "saved_on": saved_on,
        "recent": with_register(mine[:3]) if saved_on else [],
        "stats": [
            ("Saved employers", mine.count() if saved_on else None, "On your list"),
            ("Visa days left", days_left if days_left is not None and days_left >= 0 else None, "From the date you entered"),
            ("Profile", completeness, "Degree, skills, city and experience"),
            *filter(None, [hours_cell(profile)]),
        ],
        "profile": profile,
        "complete": bool(profile.city and profile.degree),
        "next_step": next_step,
        "days_left": days_left,
        "visa_soon": days_left is not None and 0 <= days_left < SOON_DAYS,
        "saved_roles": SocOccupation.objects.filter(code__in=profile.role_codes).order_by("title"),
        "switch_to": Profile.Mode.FULL_TIME if part_time else Profile.Mode.PART_TIME,
    })


@login_required
@require_POST
def save_hours(request):
    if not settings.HOURS_TRACKER_ENABLED:
        raise Http404
    form = HoursForm(request.POST, instance=own_profile(request.user))
    if not form.is_valid():
        return HttpResponseBadRequest()
    form.save()
    return redirect("jobs:part_time")


@login_required
@require_POST
def switch_door(request):
    mode = request.POST.get("mode")
    if mode not in Profile.Mode.values:
        return HttpResponseBadRequest()
    Profile.objects.filter(user=request.user).update(mode=mode)
    return redirect("account")


class LoginView(auth_views.LoginView):
    form_class = LoginForm
    template_name = "accounts/form.html"
    redirect_authenticated_user = True
    extra_context = {
        "eyebrow": "Welcome back",
        "heading": "Log in",
        "submit": "Log in",
        "links": [
            (reverse_lazy("password_reset"), "Forgot your password?"),
            (reverse_lazy("register"), "Create an account"),
        ],
    }

    def post(self, request, *args, **kwargs):
        email = request.POST.get("username", "").strip().lower()
        if over_limit(
            ("login:ip", client_ip(request), 20, QUARTER_HOUR),
            ("login:email", email, 5, QUARTER_HOUR),
        ):
            return rate_limited(request)
        return super().post(request, *args, **kwargs)


class PasswordResetView(auth_views.PasswordResetView):
    form_class = ResetForm
    template_name = "accounts/form.html"
    email_template_name = "accounts/email/password_reset.txt"
    subject_template_name = "accounts/email/password_reset_subject.txt"
    success_url = reverse_lazy("password_reset_done")
    extra_context = {
        "eyebrow": "Password",
        "heading": "Reset your password",
        "intro": "Enter your email address and we will send you a link to choose a new password.",
        "submit": "Send reset link",
    }

    def post(self, request, *args, **kwargs):
        if over_limit(("reset:ip", client_ip(request), 5, HOUR)):
            return rate_limited(request)
        audit(request, "password_reset_requested")
        return super().post(request, *args, **kwargs)


class PasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    form_class = NewPasswordForm
    template_name = "accounts/form.html"
    success_url = reverse_lazy("password_reset_complete")
    extra_context = {
        "eyebrow": "Password",
        "heading": "Choose a new password",
        "submit": "Save password",
        "invalid": "This reset link has expired or has already been used. Ask for a new one.",
    }

    def form_valid(self, form):
        response = super().form_valid(form)
        audit(self.request, "password_reset_done", user=form.user)
        return response


@login_not_required
@require_GET
def password_reset_done(request):
    return message(
        request, "Check your email",
        "If that address has an account, we have sent a link to choose a new password.",
        "The link works for one hour.",
        eyebrow="Password",
    )


@login_not_required
@require_GET
def password_reset_complete(request):
    return message(
        request, "Password changed", "You can now log in with your new password.", eyebrow="Password",
        action=(reverse("login"), "Log in"),
    )


@login_required
@require_GET
def export_data(request):
    """The student's own details as a file. CV text is never stored, so there is none to give."""
    user = request.user
    details = own_profile(user)
    data = {
        "email": user.email,
        "profile": {name: getattr(details, name) for name in (
            "mode", "degree", "skills", "city", "experience", "visa_end_date", "role_codes",
            "course_level", "term_hours_per_week", "university", "relocate_cities", "graduation_month",
            "alert_new_sponsors", "alert_threshold",
            "interest_scores", "interest_taken_at", "created_at", "updated_at")},
        "feedback": list(user.feedback.values("page", "answer", "text", "created_at")),
        "security_events": list(user.auditlog_set.values("event", "ip", "created_at")),
        "payments": list(user.orders.values("tier", "amount_pence", "status", "created_at")),
        "saved_employers": list(user.saved_employers.values("name", "town", "status", "next_step", "prep_done", "created_at")),
    }
    audit(request, "data_exported", user=user)
    response = JsonResponse(data, json_dumps_params={"indent": 2})
    response["Content-Disposition"] = 'attachment; filename="bridgenauts-my-data.json"'
    return response


@login_required
@require_http_methods(["GET", "POST"])
def delete_account(request):
    user = request.user
    kept = user.orders.exists()  # payment records are PROTECTed: they outlive accounts
    wrong = False
    if request.method == "POST" and not kept:
        if over_limit(("delete:user", str(user.pk), 5, HOUR)):
            return rate_limited(request)
        if user.check_password(request.POST.get("password", "")):
            audit(request, "account_deleted", user=user)
            logout(request)
            user.delete()
            return message(request, "Account deleted", "Your account and profile have been removed.", eyebrow="Your data")
        wrong = True
    return render(request, "accounts/delete.html", {"kept": kept, "wrong": wrong})
