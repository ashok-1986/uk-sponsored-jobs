from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from accounts.security import audit, private_hash


@receiver(user_logged_in)
def logged_in(sender, request, user, **kwargs):
    audit(request, "login", user=user)


@receiver(user_login_failed)
def login_failed(sender, credentials, request=None, **kwargs):
    if request is not None:
        audit(request, "login_failed", email_hash=private_hash(credentials.get("username", "")))


@receiver(user_logged_out)
def logged_out(sender, request, user, **kwargs):
    audit(request, "logout", user=user)
