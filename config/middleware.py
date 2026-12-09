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
