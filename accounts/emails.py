from django.core import signing
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse

from accounts.security import private_hash

VERIFY_SALT = "accounts.verify-email"
VERIFY_MAX_AGE = 60 * 60 * 24


def send_verification(request, user):
    # Signed, not encrypted, so the token holds a keyed hash of the email: URLs end up in logs.
    token = signing.dumps({"user": user.pk, "email": private_hash(user.email)}, salt=VERIFY_SALT)
    link = request.build_absolute_uri(reverse("verify_email", args=[token]))
    body = render_to_string("accounts/email/verify.txt", {"link": link})
    send_mail("Confirm your email address", body, None, [user.email])


def send_already_registered(request, email):
    """Sent instead of a verification email, so the sign-up page never reveals who has an account."""
    links = {
        "login": request.build_absolute_uri(reverse("login")),
        "reset": request.build_absolute_uri(reverse("password_reset")),
    }
    body = render_to_string("accounts/email/already_registered.txt", links)
    send_mail("You already have an account", body, None, [email])
