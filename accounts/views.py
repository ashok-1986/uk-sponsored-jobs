from django.contrib.auth import login, views as auth_views
from django.contrib.auth.decorators import login_not_required, login_required
from django.core import signing
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.http import HttpResponseBadRequest
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts.emails import VERIFY_MAX_AGE, VERIFY_SALT, VERIFY_SESSION_KEY, send_already_registered, send_verification
from accounts.forms import LoginForm, RegisterForm
from accounts.models import Profile, User
from accounts.security import audit, client_ip, over_limit, private_hash, rate_limited

HOUR, QUARTER_HOUR = 60 * 60, 15 * 60  # rate-limit windows, PLAN.md A6


def message(request, heading, *paragraphs, action=None, status=200, switch_to=None):
    context = {"heading": heading, "paragraphs": paragraphs, "action": action, "switch_to": switch_to}
    return render(request, "accounts/message.html", context, status=status)


@login_not_required
@require_http_methods(["GET", "POST"])
def register(request):
    form = RegisterForm(request.POST if request.method == "POST" else None)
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
        "heading": "Create your account",
        "submit": "Create account",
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


@login_required
@require_GET
def account(request):
    profile = request.user.profile  # always the signed-in user's own record; no ids in URLs
    if profile.mode == Profile.Mode.PART_TIME:
        return redirect("jobs:part_time")
    return message(
        request, "Your account",
        f"Signed in as {request.user.email}.",
        "You chose: a full-time job with visa sponsorship.",
        "Start with the roles your degree and skills point to, then see which employers hold a sponsor licence.",
        action=(reverse("jobs:role_discover"), "Find your roles"),
        switch_to=Profile.Mode.PART_TIME,
    )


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
    template_name = "accounts/form.html"
    email_template_name = "accounts/email/password_reset.txt"
    subject_template_name = "accounts/email/password_reset_subject.txt"
    success_url = reverse_lazy("password_reset_done")
    extra_context = {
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
    template_name = "accounts/form.html"
    success_url = reverse_lazy("password_reset_complete")
    extra_context = {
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
    )


@login_not_required
@require_GET
def password_reset_complete(request):
    return message(
        request, "Password changed", "You can now log in with your new password.",
        action=(reverse("login"), "Log in"),
    )
