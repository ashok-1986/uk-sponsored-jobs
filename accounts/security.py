import time

from django.conf import settings
from django.db import connection
from django.shortcuts import render
from django.utils.crypto import salted_hmac

from accounts.models import AuditLog, RateLimit


def client_ip(request):
    if settings.BEHIND_TLS_PROXY:
        # shortcut: trusts the last X-Forwarded-For hop, right for exactly one proxy; revisit when hosting is chosen.
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            return forwarded.split(",")[-1].strip()
    return request.META.get("REMOTE_ADDR")


def private_hash(value):
    """Keyed hash, so logs and counters never hold a raw email address."""
    return salted_hmac("accounts.private-hash", value).hexdigest()[:32]


def audit(request, event, user=None, **detail):
    """Record a security event. Never pass passwords, tokens or raw email addresses in detail."""
    AuditLog.objects.create(event=event, user=user, ip=client_ip(request), detail=detail)


_UPSERT = """
    INSERT INTO rate_limit (key, window_start, count) VALUES (%s, %s, 1)
    ON CONFLICT (key, window_start) DO UPDATE SET count = rate_limit.count + 1
    RETURNING count
"""


def _hit(key, limit, window_seconds):
    """Count one attempt in a fixed window. The upsert is atomic, so parallel requests cannot slip past."""
    window_start = int(time.time()) // window_seconds * window_seconds
    with connection.cursor() as cursor:
        cursor.execute(_UPSERT, [key, window_start])
        (count,) = cursor.fetchone()
        cursor.execute("DELETE FROM rate_limit WHERE key = %s AND window_start < %s", [key, window_start])
    return count > limit


def over_limit(*limits):
    """Each limit is (name, value, max attempts, window seconds). Every counter is hit, then checked."""
    results = [_hit(f"{name}:{private_hash(value or '')}", most, window) for name, value, most, window in limits]
    return any(results)


def used(name, value, window_seconds):
    """How many attempts over_limit has counted in the current window."""
    window_start = int(time.time()) // window_seconds * window_seconds
    row = RateLimit.objects.filter(key=f"{name}:{private_hash(value or '')}", window_start=window_start).first()
    return row.count if row else 0


def rate_limited(request):
    audit(request, "rate_limited", path=request.path)
    context = {"eyebrow": "Please wait", "heading": "Too many attempts", "paragraphs": ["Please wait a few minutes, then try again."]}
    return render(request, "accounts/message.html", context, status=429)
