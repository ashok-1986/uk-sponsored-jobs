import logging

from anymail.exceptions import AnymailError
from django.core import signing
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse

from accounts.security import private_hash

logger = logging.getLogger(__name__)

VERIFY_SALT = "accounts.verify-email"
VERIFY_MAX_AGE = 60 * 60 * 24
VERIFY_SESSION_KEY = "verify_user"


def send(subject, body, email):
    """True if the mail server took the message. Logs only the error type: the text can hold the address or link."""
    try:
        send_mail(subject, body, None, [email])
    except (OSError, AnymailError) as error:  # refused connections and timeouts; Anymail's own errors (refused recipient, unreadable reply)
        logger.error("Email send failed: %s", type(error).__name__)
        return False
    return True


def send_verification(request, user):
    # Signed, not encrypted, so the token holds a keyed hash of the email: URLs end up in logs.
    token = signing.dumps({"user": user.pk, "email": private_hash(user.email)}, salt=VERIFY_SALT)
    link = request.build_absolute_uri(reverse("verify_email", args=[token]))
    body = render_to_string("accounts/email/verify.txt", {"link": link})
    sent = send("Confirm your email address", body, user.email)
    if sent:
        # Remember which account this browser asked to confirm: only that browser is signed in by the link.
        request.session[VERIFY_SESSION_KEY] = user.pk
    return sent


def send_already_registered(request, email):
    """Sent instead of a verification email, so the sign-up page never reveals who has an account."""
    links = {
        "login": request.build_absolute_uri(reverse("login")),
        "reset": request.build_absolute_uri(reverse("password_reset")),
    }
    body = render_to_string("accounts/email/already_registered.txt", links)
    return send("You already have an account", body, email)
