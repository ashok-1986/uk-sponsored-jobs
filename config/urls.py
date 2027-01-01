from django.contrib import admin
from django.http import Http404
from django.shortcuts import redirect
from django.urls import include, path
from django.views.generic import RedirectView

from billing.views import pricing
from config import views
from numerology.views import numerology


def staff_login(request):
    """Admin gets no password form of its own: the site's login has the rate limit and the audit log.

    A visitor never reaches this (login is required first), so whoever does is already signed in.
    """
    if not request.user.is_staff:
        raise Http404
    return redirect("admin:index")


urlpatterns = [
    path("admin/login/", staff_login),
    path("admin/password_change/", RedirectView.as_view(pattern_name="password_reset")),  # one password flow
    path("admin/", admin.site.urls),
    path("", views.home, name="home"),
    path("api/health/", views.health, name="health"),
    path("jobs/", include("jobs.urls")),
    path("disciplines/", include("disciplines.urls")),
    path("legal/", include("legal.urls")),
    path("billing/", include("billing.urls")),
    path("pricing/", pricing, name="pricing"),
    path("quiz/", include("quiz.urls")),
    path("for-fun/numerology/", numerology, name="numerology"),
    path("", include("free_tools.urls")),
    path("", include("accounts.urls")),
]
