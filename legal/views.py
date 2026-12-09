"""Views for legal pages."""
from django.contrib.auth.decorators import login_not_required
from django.shortcuts import render
from django.views.decorators.http import require_GET


@login_not_required
@require_GET
def privacy(request):
    """Privacy Policy page."""
    return render(request, "legal/privacy.html")


@login_not_required
@require_GET
def terms(request):
    """Terms of Service page."""
    return render(request, "legal/terms.html")
