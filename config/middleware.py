from django.conf import settings
from django.http import HttpResponse


def limit_request_size(get_response):
    """Django has no cap on upload size and the CSRF check parses the body before login is checked,
    so refuse a big body here, before anything writes it to disk."""

    def middleware(request):
        try:
            length = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = 0
        if length > settings.MAX_REQUEST_BYTES:
            return HttpResponse("That upload is too large.", status=413, content_type="text/plain")
        return get_response(request)

    return middleware


def permissions_policy(get_response):
    """Django has no setting for Permissions-Policy, so it is set here."""

    def middleware(request):
        response = get_response(request)
        response.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
        )
        return response

    return middleware
